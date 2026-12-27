"""
Golden State Warriors Live Broadcast Watcher (RTX 4060 / CUDA Optimized).

Supports BOTH:
- Built-in Prefix-DTW Recognizer (default), AND
- Your self-trained PyTorch Neural Model (`--play-model models/warriors_play_net.pt`)!

Key upgrades for real NBA broadcasts on RTX 4060 (8 GB VRAM):
1. CUDA FP16 YOLO11m + ByteTrack (`imgsz=960`) for small basketballs & distant players.
2. Player-Masked Background Homography Tracker (180+ static floor/arena features, masked away
   from all moving players so nobody running across the paint can drag court landmarks!).
3. In-Court Top-5 Warriors Selection (drops fans/bench outside half-court first, then picks
   the top-5 in-bounds Warriors jerseys + referee filter + 's' interactive LAB jersey sampling).
4. Scene-Cut detection + ORB Auto-Relocalization + Auto-Possession Reset + 2D Mini-Court Radar.
5. Real-time playback pacing, end-of-video freeze & terminal summary, and `--save-out result.mp4`.

Usage examples:
    python scripts/live_screen_watcher.py --source warriors_clip.mp4 --jersey blue --save-out result.mp4
    python scripts/live_screen_watcher.py --source warriors_clip.mp4 --jersey blue --play-model models/warriors_play_net.pt
    python scripts/live_screen_watcher.py --source screen --monitor 1 --jersey blue --play-model models/warriors_play_net.pt
    python scripts/live_screen_watcher.py --source screen --monitor 2 --jersey blue --play-model models/warriors_play_net.pt
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import sys
import time
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.broadcast_pipeline import BroadcastFrameDetections, BroadcastPlayPipeline
from src.broadcast_ui import draw_player_floor_rings, render_broadcast_ui
from src.homography import invert_homography
from src.live_vision import (
    AutoCourtDetector,
    JerseyClassifier,
    PlayerMaskedCourtTracker,
    interactive_court_calibration,
    interactive_jersey_sample,
    load_play_diagrams,
    select_incourt_warriors,
)
from src.playbook import get_playbook
from src.shot_detector import ShotNetDetector, ShotScoreEvent


def parse_roi(roi_str: Optional[str]) -> Optional[Tuple[int, int, int, int]]:
    if not roi_str:
        return None
    parts = [int(x.strip()) for x in roi_str.split(",")]
    if len(parts) != 4 or parts[2] <= 0 or parts[3] <= 0:
        raise ValueError("--roi must be 'x,y,w,h' with positive width/height")
    return (parts[0], parts[1], parts[2], parts[3])


def _poll_global_f8() -> bool:
    """Windows global hotkey check for F8 (works even when Chrome/browser is focused!)."""
    if sys.platform != "win32":
        return False
    import ctypes

    # 0x77 = VK_F8; low bit (0x0001) or high bit (0x8000) indicates key press
    state = ctypes.windll.user32.GetAsyncKeyState(0x77)
    return bool(state & 0x8000)


def _wait_for_global_f8(prompt_zh: str) -> None:
    """Wait until user presses global F8 (debounced), without opening any blocking window."""
    print(prompt_zh)
    # Wait for key release first so a previous press doesn't double-trigger
    while _poll_global_f8():
        time.sleep(0.05)
    while not _poll_global_f8():
        time.sleep(0.05)
    while _poll_global_f8():
        time.sleep(0.05)


def interactive_select_screen_roi(sct, mon: dict) -> dict:
    """
    1-monitor friendly screen ROI selection using Windows global hotkey [F8]:
    1. Does NOT open any blocking window — you can freely switch to Chrome / League Pass / YouTube!
    2. Once your stream is visible, press [F8] anywhere -> snapshots the clean screen & opens ROI drag box.
    """
    import cv2
    import numpy as np

    _wait_for_global_f8(
        "\n=== 步驟 1：現在可以直接切換到你的瀏覽器／直播畫面（完全不會被擋住） ===\n"
        "  準備好後，直接在鍵盤按【F8】就會截圖讓你拖曳框選直播播放器！"
    )
    full_frame = cv2.cvtColor(np.array(sct.grab(mon)), cv2.COLOR_BGRA2BGR)

    roi_win = "Drag Box Around NBA Video Player -> Press [Enter]"
    cv2.namedWindow(roi_win, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(roi_win, cv2.WND_PROP_TOPMOST, 1)
    cv2.resizeWindow(roi_win, min(1280, mon["width"]), min(720, mon["height"]))
    print("請拖曳框選「NBA 影片播放區域」，框好後按 Enter / Space！")
    r = cv2.selectROI(roi_win, full_frame, showCrosshair=True)
    cv2.destroyWindow(roi_win)
    if r[2] > 100 and r[3] > 100:
        print(f"[ROI] 已鎖定區域（下次可直接帶參數跳過框選）: --roi {r[0]},{r[1]},{r[2]},{r[3]}")
        return {
            "left": mon["left"] + int(r[0]),
            "top": mon["top"] + int(r[1]),
            "width": int(r[2]),
            "height": int(r[3]),
        }
    return mon


def live_wait_for_calibration_frame(sct, mon: dict, grab_region: dict):
    """
    Wait for user to press global [F8] while watching Chrome/browser so they can freeze
    the exact moment a half-court broadcast angle is visible, without any window covering the stream.
    """
    import cv2
    import numpy as np

    _wait_for_global_f8(
        "\n=== 步驟 2：現在回到你的直播按播放，看到「半場禁區畫面」時直接按【F8】 ===\n"
        "  按【F8】就會立刻定格該畫面，彈出視窗讓你點 4 個禁區角！"
    )
    frame = cv2.cvtColor(np.array(sct.grab(grab_region)), cv2.COLOR_BGRA2BGR)
    return frame, grab_region


def main() -> None:
    parser = argparse.ArgumentParser(description="Golden State Warriors Live Broadcast 3D Play Recognizer (RTX 4060)")
    parser.add_argument("--source", default="screen", help="'screen', video path (.mp4), or camera index")
    parser.add_argument("--monitor", type=int, default=1, help="Monitor index for screen capture (mss)")
    parser.add_argument("--roi", default=None, help="Optional screen capture region 'x,y,w,h' (skips ROI drag)")
    parser.add_argument("--jersey", choices=["auto", "blue", "gold", "white", "black"], default="blue", help="GSW jersey color (auto-adapts if <2 players found)")
    parser.add_argument("--model", default="yolo11m.pt", help="YOLO weights (yolo11m.pt recommended for RTX 4060)")
    parser.add_argument("--play-model", default=None, help="Optional self-trained PyTorch play model (.pt)")
    parser.add_argument("--court-model", default="models/nba_court_pose.pt", help="Auto NBA court keypoint model (.pt)")
    parser.add_argument("--manual-court", action="store_true", help="Force manual 4-point court calibration instead of auto")
    parser.add_argument("--imgsz", type=int, default=960, help="YOLO inference size (960 catches small basketballs)")
    parser.add_argument("--conf", type=float, default=0.28, help="Detection confidence threshold")
    parser.add_argument("--device", default="auto", help="'auto', '0' (CUDA), or 'cpu'")
    parser.add_argument("--recog-hz", type=float, default=10.0, help="Play recognizer update rate in Hz")
    parser.add_argument("--save-out", default=None, help="Optional output video path (e.g. result.mp4)")
    parser.add_argument("--slow", type=float, default=1.0, help="Playback speed multiplier for video files")
    parser.add_argument("--show-floor-arrows", action="store_true", help="Show 3D yellow AR arrows on floor (toggle with 'a')")
    args = parser.parse_args()

    try:
        import cv2
        import numpy as np
        import torch
        from ultralytics import YOLO
    except ImportError as exc:
        print("Missing local CV dependencies. Install them with:")
        print("    pip install -r requirements-live.txt")
        print(f"Import error: {exc}")
        sys.exit(1)

    use_cuda = (args.device == "auto" and torch.cuda.is_available()) or (args.device not in ("auto", "cpu"))
    device = 0 if (args.device == "auto" and use_cuda) else (args.device if args.device != "auto" else "cpu")
    use_half = bool(use_cuda)
    gpu_label = (
        f"{torch.cuda.get_device_name(0).replace('NVIDIA GeForce ', '')} FP16"
        if use_cuda
        else "CPU FP32"
    )

    recognizer = None
    model_tag = "DTW"
    if args.play_model:
        from src.neural_model import NeuralPlayRecognizer

        recognizer = NeuralPlayRecognizer(args.play_model, device="cuda" if use_cuda else "cpu")
        model_tag = f"NN({len(recognizer.class_names)}cls)"
        print(f"[PlayModel] 已載入自訓神經網路: {args.play_model} ({len(recognizer.class_names)} 類戰術)")

    print(f"[Device] {gpu_label} | detector={args.model} | imgsz={args.imgsz} | engine={model_tag}")

    model = YOLO(args.model)
    # KeyActor neural model only needs 3+ active Warriors players (handles missed corner spacers!)
    pipeline = BroadcastPlayPipeline(recognizer=recognizer, min_slots=3 if recognizer is not None else 5)
    playbook_by_id = {p.id: p for p in get_playbook()}
    play_diagrams = load_play_diagrams("train")
    init_jersey = "blue" if args.jersey == "auto" else args.jersey
    jersey_clf = JerseyClassifier(mode=init_jersey)

    use_auto_court = (not args.manual_court) and os.path.exists(args.court_model)
    if use_auto_court:
        court_tracker = AutoCourtDetector(args.court_model, device=device, half=use_half)
        print(f"[Court] 已啟用全自動球場偵測模式（免手動點 4 角）: {args.court_model}")
    else:
        court_tracker = PlayerMaskedCourtTracker()
        print("[Court] 使用手動 4 點校準＋背景光流模式")

    sct = None
    cap = None
    mon = None
    grab_region = None
    video_fps = 30.0
    if args.source == "screen":
        try:
            import mss
        except ImportError:
            print("Missing 'mss' for screen capture. Install with: pip install mss")
            sys.exit(1)
        sct = mss.mss()
        mon = sct.monitors[args.monitor]
        roi = parse_roi(args.roi)
        if roi is None:
            grab_region = interactive_select_screen_roi(sct, mon)
        else:
            grab_region = {
                "left": mon["left"] + roi[0],
                "top": mon["top"] + roi[1],
                "width": roi[2],
                "height": roi[3],
            }
        if use_auto_court:
            first_frame = cv2.cvtColor(np.array(sct.grab(grab_region)), cv2.COLOR_BGRA2BGR)
        else:
            first_frame, grab_region = live_wait_for_calibration_frame(sct, mon, grab_region)
    else:
        src = int(args.source) if args.source.isdigit() else args.source
        cap = cv2.VideoCapture(src)
        ok, first_frame = cap.read()
        if not ok:
            raise RuntimeError(f"Failed to read source: {args.source}")
        fps_prop = cap.get(cv2.CAP_PROP_FPS)
        if fps_prop and 5.0 <= fps_prop <= 120.0:
            video_fps = float(fps_prop)

    writer = None
    if args.save_out:
        fh, fw = first_frame.shape[:2]
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(args.save_out, fourcc, video_fps, (fw, fh))
        print(f"[Export] 辨識結果影片將儲存至: {args.save_out}")

    flip_halfcourt = False
    if not use_auto_court:
        tracked_kp = interactive_court_calibration(first_frame, flip_x=flip_halfcourt)
        if len(tracked_kp) < 4:
            print("Need at least 4 court landmarks to solve Homography.")
            sys.exit(1)

        # Run YOLO once on first_frame so player boxes are masked out of the initial background features
        init_res = model.track(
            first_frame, persist=True, tracker="bytetrack.yaml",
            classes=[0, 32], conf=args.conf, imgsz=args.imgsz,
            device=device, half=use_half, verbose=False,
        )
        init_bboxes = []
        if init_res and init_res[0].boxes is not None:
            for b in init_res[0].boxes:
                if int(b.cls[0]) == 0:
                    init_bboxes.append(tuple(float(v) for v in b.xyxy[0]))
        court_tracker.initialize(first_frame, tracked_kp, player_bboxes=init_bboxes)

    win_name = "GSW Live Broadcast Play Recognition"
    cv2.namedWindow(win_name, cv2.WINDOW_NORMAL)
    if sct is not None:
        cv2.resizeWindow(win_name, 640, 360)
        cv2.setWindowProperty(win_name, cv2.WND_PROP_TOPMOST, 1)
    else:
        cv2.resizeWindow(win_name, 960, 540)

    t_poss_start = time.perf_counter()
    last_recog_t = 0.0
    recog_interval = 1.0 / max(args.recog_hz, 1.0)
    video_frame_idx = 0
    video_poss_start_idx = 0
    video_step_every = max(1, int(round(video_fps / max(args.recog_hz, 1.0))))
    target_frame_dt = (1.0 / max(video_fps * max(args.slow, 0.1), 1.0)) if cap is not None else 0.0
    last_out = None
    last_valid_out = None
    last_valid_step = None
    last_valid_frames: List[Dict] = []
    recorded_plays = []
    last_frame = first_frame.copy()
    tracker_state = "LOCKED"
    low_offense_since: Optional[float] = None
    jersey_miss_streak = 0
    shot_detector = ShotNetDetector(cooldown_sec=3.5)
    active_score_event: Optional[ShotScoreEvent] = None
    feedback_toast: Optional[Tuple[str, float]] = None
    paused = False
    show_floor_arrows = bool(args.show_floor_arrows)
    fps_ema = video_fps
    prev_loop_t = time.perf_counter()
    video_ended_naturally = False

    FEEDBACK_KEYS = {
        ord("1"): ("split_action", "Split Action"),
        ord("2"): ("thumb_out", "Thumb Out"),
        ord("3"): ("slob_wtf", "SLOB WTF"),
        ord("4"): ("blob_rub", "BLOB Rub"),
    }

    def _save_feedback_correction(play_id: str, play_short: str, now_t: float) -> None:
        nonlocal feedback_toast
        cur_frames = getattr(pipeline.recognizer, "frames", [])
        src_frames = list(cur_frames) if len(cur_frames) >= 8 else list(last_valid_frames)
        if len(src_frames) < 8:
            feedback_toast = ("● 尚未累積足夠跑動幀數（至少需約 1 秒）", now_t + 2.5)
            print("[Feedback] 尚無足夠的跑動幀數可存檔（請等球員跑動約 1 秒後再按 1~4）")
            return
        t0_f = float(src_frames[0]["t"])
        norm_frames = [
            {
                "t": round(max(0.0, float(fr["t"]) - t0_f), 3),
                "players": [[round(float(p[0]), 2), round(float(p[1]), 2)] for p in fr["players"]],
                "ball": [round(float(fr["ball"][0]), 2), round(float(fr["ball"][1]), 2)],
                "holder": int(fr.get("holder", 0)),
            }
            for fr in src_frames
        ]
        out_dir = Path("train") / play_id
        out_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = out_dir / f"feedback_{ts}.json"
        payload = {
            "label": play_id,
            "completed": True,
            "is_feedback": True,
            "source_video": os.path.basename(str(args.source)),
            "jersey_mode": jersey_clf.mode,
            "num_frames": len(norm_frames),
            "duration_sec": norm_frames[-1]["t"],
            "frames": norm_frames,
        }
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        feedback_toast = (f"● 已記錄正確答案：{play_short}（已存檔供重訓加權）", now_t + 3.2)
        print(f"[Feedback] 已儲存正確答案 ({len(norm_frames)} 幀, {norm_frames[-1]['t']:.1f}s) -> {out_path}")
        print("           重訓生效指令: python scripts/train_play_model.py --no-synthetic --real-oversample 20 --seq-len 32 --epochs 65 --lr 2e-3")

    def _archive_and_reset_possession(cur_t: float) -> None:
        nonlocal last_valid_step, last_valid_frames, last_out, low_offense_since, t_poss_start, video_poss_start_idx
        cur_f = getattr(pipeline.recognizer, "frames", [])
        if len(cur_f) >= 8:
            last_valid_frames = list(cur_f)
        if pipeline.recognizer.history:
            prev_fin = pipeline.finalize()
            if prev_fin is not None and prev_fin.candidates:
                last_valid_step = prev_fin
                # Record completed/significant possessions (>= 1.5s) for multi-play summary
                if len(pipeline.recognizer.history) >= 12:
                    recorded_plays.append((cur_t, prev_fin))
        if pipeline.recognizer.history or pipeline.slot_to_track:
            pipeline.reset_possession()
            t_poss_start = time.perf_counter()
            video_poss_start_idx = video_frame_idx
            last_out = None
            low_offense_since = None

    def _auto_probe_jersey(frame_bgr, raw_p, H_mat, cur_cnt: int) -> bool:
        """If current jersey mode finds <3 Warriors while >=5 players are on court, switch automatically."""
        if jersey_clf.custom_lab is not None:
            return False  # Never override user's manual [S] sample
        best_m, best_c = jersey_clf.mode, cur_cnt
        for cand_m in ("blue", "gold", "black", "white"):
            if cand_m == jersey_clf.mode:
                continue
            probe = JerseyClassifier(cand_m)
            pl_p = select_incourt_warriors(frame_bgr, raw_p, H_mat, probe)
            cnt = sum(1 for x in pl_p if x.team == "offense")
            if cnt > best_c:
                best_c, best_m = cnt, cand_m
        # Require a clear jump (+2 players and >=3 total) to avoid flipping on brief occlusions
        if best_m != jersey_clf.mode and best_c >= 3 and best_c >= cur_cnt + 2:
            print(f"[Jersey] 畫面球衣不符（目前 {jersey_clf.mode} 僅 {cur_cnt} 人），自動切換為 {best_m}（偵測到 {best_c} 人）")
            jersey_clf.mode = best_m
            return True
        return False

    def _resolve_current_play_for_score() -> Tuple[str, str, str, float]:
        step_src = last_out.step if (last_out is not None and last_out.step is not None) else (
            pipeline.recognizer.history[-1] if pipeline.recognizer.history else None
        )
        if step_src is None:
            return ("unknown", "進攻回合辨識中", "Play Developing", 0.0)
        if step_src.status == "CONFIRMED" and step_src.confirmed_play_id:
            prob = step_src.candidates[0].probability if step_src.candidates else 0.85
            return (
                step_src.confirmed_play_id,
                step_src.confirmed_play_name_zh or step_src.confirmed_play_id,
                step_src.confirmed_play_name_en or step_src.confirmed_play_id,
                float(prob),
            )
        if step_src.candidates:
            c0 = step_src.candidates[0]
            return (c0.play_id, c0.name_zh, c0.name_en, float(c0.probability))
        return ("unknown", "進攻回合辨識中", "Play Developing", 0.0)

    print("Live Warriors Play Recognition running!")
    print("快捷鍵: [1]Split [2]ThumbOut [3]WTF [4]Rub (一鍵糾正存檔) | [r]重置 [s]球衣 [b]進球 [a]箭頭 [p]暫停 [q]離開")

    while True:
        loop_t = time.perf_counter()
        dt = max(loop_t - prev_loop_t, 1e-4)
        fps_ema = 0.85 * fps_ema + 0.15 * (1.0 / dt)
        prev_loop_t = loop_t

        if not paused:
            if sct is not None:
                frame = cv2.cvtColor(np.array(sct.grab(grab_region)), cv2.COLOR_BGRA2BGR)
            else:
                ok, frame = cap.read()
                if not ok:
                    video_ended_naturally = True
                    break
                video_frame_idx += 1
            last_frame = frame.copy()
        else:
            key = cv2.waitKey(30) & 0xFF
            if key == ord("p"):
                paused = False
            elif key == ord("q"):
                break
            elif key in FEEDBACK_KEYS:
                pid_fb, pshort_fb = FEEDBACK_KEYS[key]
                cur_t_p = (video_frame_idx / max(video_fps, 1.0)) if cap is not None else loop_t
                _save_feedback_correction(pid_fb, pshort_fb, cur_t_p)
                paused_view = last_frame.copy()
                render_broadcast_ui(
                    paused_view, last_out or last_valid_out, playbook_by_id, tracker_state, fps_ema, gpu_label, True,
                    model_tag=model_tag, play_diagrams=play_diagrams, show_floor_arrows=show_floor_arrows,
                    score_event=active_score_event, now_clock=cur_t_p, feedback_toast=feedback_toast,
                )
                cv2.imshow(win_name, paused_view)
            continue

        # Step 1: Run YOLOv11m + ByteTrack FIRST so player boxes can be masked from court tracking!
        # Lower conf floor to 0.16 so fast basketballs dropping into the net are caught, while persons stay >= args.conf
        results = model.track(
            frame,
            persist=True,
            tracker="bytetrack.yaml",
            classes=[0, 32],
            conf=min(args.conf, 0.16),
            imgsz=args.imgsz,
            device=device,
            half=use_half,
            verbose=False,
        )
        raw_persons: List[Tuple[int, Tuple[float, float, float, float], float]] = []
        all_bboxes: List[Tuple[float, float, float, float]] = []
        ball_px: Optional[Tuple[float, float]] = None
        best_ball_conf = 0.0

        if results and results[0].boxes is not None:
            for b in results[0].boxes:
                cls_id = int(b.cls[0])
                x1, y1, x2, y2 = [float(v) for v in b.xyxy[0]]
                conf = float(b.conf[0])
                if cls_id == 32:
                    if conf > best_ball_conf:
                        best_ball_conf = conf
                        ball_px = ((x1 + x2) * 0.5, (y1 + y2) * 0.5)
                elif cls_id == 0 and conf >= args.conf:
                    all_bboxes.append((x1, y1, x2, y2))
                    tid = int(b.id[0]) if b.id is not None else -1
                    if tid >= 0:
                        raw_persons.append((tid, (x1, y1, x2, y2), conf))

        # Use synchronized video clock for video files so 60fps videos never drift vs wall-clock!
        cur_clock = (video_frame_idx / max(video_fps, 1.0)) if cap is not None else loop_t

        # Step 2: Update Court Tracker (Auto YOLO-Pose or Player-Masked Optical Flow)
        live_kp, tracker_state = court_tracker.update(frame, cur_clock, player_bboxes=all_bboxes)

        cut_long = (
            court_tracker.scene_cut_started_at is not None
            and (cur_clock - court_tracker.scene_cut_started_at) > 1.2
        )
        cam_jumped = getattr(court_tracker, "camera_jumped", False)
        if cut_long or cam_jumped:
            shot_detector.reset()
            jersey_miss_streak = 0
            _archive_and_reset_possession(cur_clock)

        # Step 3: Filter fans outside court FIRST, then pick top-5 in-court Warriors
        if tracker_state == "LOCKED" and len(live_kp) >= 4:
            H_cur = court_tracker.current_homography_px_to_ft()
            players = select_incourt_warriors(frame, raw_persons, H_cur, jersey_clf)
            active_gsw_now = sum(1 for p in players if p.team == "offense")
            if active_gsw_now < 3 and len(raw_persons) >= 5:
                jersey_miss_streak += 1
                if jersey_miss_streak >= 15:
                    if _auto_probe_jersey(frame, raw_persons, H_cur, active_gsw_now):
                        players = select_incourt_warriors(frame, raw_persons, H_cur, jersey_clf)
                        jersey_miss_streak = 0
            else:
                jersey_miss_streak = 0

            draw_player_floor_rings(frame, players, ball_px=ball_px)

            should_update_recog = (
                (video_frame_idx % video_step_every == 0)
                if cap is not None
                else ((loop_t - last_recog_t) >= recog_interval)
            )
            if should_update_recog:
                last_recog_t = loop_t
                cur_t_sec = (
                    (video_frame_idx - video_poss_start_idx) / max(video_fps, 1.0)
                    if cap is not None
                    else (loop_t - t_poss_start)
                )
                dets = BroadcastFrameDetections(
                    t_sec=cur_t_sec,
                    players=players,
                    court_keypoints=live_kp,
                    ball_pixel=ball_px,
                )
                last_out = pipeline.update(dets)
                if last_out is not None and last_out.step is not None and last_out.step.candidates:
                    last_valid_step = last_out.step
                    last_valid_out = last_out

                active_gsw = sum(1 for p in players if p.team == "offense")
                if active_gsw < 2:
                    if low_offense_since is None:
                        low_offense_since = cur_clock
                    elif (cur_clock - low_offense_since) > 4.0 and pipeline.recognizer.history:
                        _archive_and_reset_possession(cur_clock)
                else:
                    low_offense_since = None

            # Step 4: Detect the exact instant the basketball drops through the net -> pop up play name!
            H_inv_shot = (last_out.homography_ft_to_px if (last_out and last_out.homography_ft_to_px) else None)
            if H_inv_shot is None and H_cur is not None:
                H_inv_shot = invert_homography(H_cur)
            shot_hit = shot_detector.check_made_shot(frame, cur_clock, ball_px, H_inv_shot, all_bboxes)
            if shot_hit is not None:
                rim_px_hit, rim_r_hit, hit_method = shot_hit
                pid, p_zh, p_en, p_prob = _resolve_current_play_for_score()
                if pid != "unknown":
                    active_score_event = ShotScoreEvent(
                        t_sec=cur_clock,
                        rim_px=rim_px_hit,
                        rim_r=rim_r_hit,
                        play_id=pid,
                        play_name_zh=p_zh,
                        play_name_en=p_en,
                        probability=p_prob,
                        method=hit_method,
                    )
                    print(f"[SCORE @ {cur_clock:.1f}s] 進球入網！執行戰術：{p_zh} ({p_prob * 100:.1f}%) [{hit_method}]")

        render_broadcast_ui(
            frame, last_out, playbook_by_id, tracker_state, fps_ema, gpu_label, paused,
            model_tag=model_tag, play_diagrams=play_diagrams, show_floor_arrows=show_floor_arrows,
            score_event=active_score_event, now_clock=cur_clock, feedback_toast=feedback_toast,
        )
        if writer is not None:
            writer.write(frame)
        cv2.imshow(win_name, frame)

        wait_ms = 1
        if target_frame_dt > 0.0:
            elapsed_frame = time.perf_counter() - loop_t
            rem_ms = int((target_frame_dt - elapsed_frame) * 1000.0)
            wait_ms = max(1, rem_ms)

        key = cv2.waitKey(wait_ms) & 0xFF
        if key == ord("q"):
            break
        elif key == ord("p"):
            paused = not paused
        elif key in FEEDBACK_KEYS:
            pid_fb, pshort_fb = FEEDBACK_KEYS[key]
            _save_feedback_correction(pid_fb, pshort_fb, cur_clock)
        elif key == ord("a"):
            show_floor_arrows = not show_floor_arrows
            print(f"[AR] 地板黃色跑動箭頭: {'開啟' if show_floor_arrows else '關閉'}")
        elif key == ord("b"):
            pid, p_zh, p_en, p_prob = _resolve_current_play_for_score()
            if pid != "unknown":
                rim_fallback = shot_detector.rim_px or (frame.shape[1] * 0.5, frame.shape[0] * 0.35)
                active_score_event = ShotScoreEvent(
                    t_sec=cur_clock,
                    rim_px=rim_fallback,
                    rim_r=shot_detector.rim_r,
                    play_id=pid,
                    play_name_zh=p_zh,
                    play_name_en=p_en,
                    probability=p_prob,
                    method="manual",
                )
                print(f"[SCORE @ {cur_clock:.1f}s] 手動觸發進球顯示：{p_zh} ({p_prob * 100:.1f}%)")
        elif key == ord("r"):
            pipeline.reset_possession()
            shot_detector.reset()
            active_score_event = None
            t_poss_start = time.perf_counter()
            video_poss_start_idx = video_frame_idx
            last_out = None
            print("[Possession] 已手動重置新回合")
        elif key == ord("s"):
            interactive_jersey_sample(frame, jersey_clf)
        elif key == ord("f"):
            flip_halfcourt = not flip_halfcourt
            print(f"[Halfcourt] 半場左右方向已切換 (flip_x={flip_halfcourt})，請按 'c' 重新校準 4 點")
        elif key == ord("w") and sct is not None and mon is not None:
            grab_region = interactive_select_screen_roi(sct, mon)
            if not use_auto_court:
                new_first, grab_region = live_wait_for_calibration_frame(sct, mon, grab_region)
                tracked_kp = interactive_court_calibration(new_first, flip_x=flip_halfcourt)
                if len(tracked_kp) >= 4:
                    court_tracker.initialize(new_first, tracked_kp, player_bboxes=[])
            pipeline.reset_possession()
            t_poss_start = time.perf_counter()
            last_out = None
        elif key == ord("c"):
            tracked_kp = interactive_court_calibration(frame, flip_x=flip_halfcourt)
            if len(tracked_kp) >= 4:
                if use_auto_court:
                    court_tracker = PlayerMaskedCourtTracker()
                    use_auto_court = False
                court_tracker.initialize(frame, tracked_kp, player_bboxes=all_bboxes)
                pipeline.reset_possession()
                t_poss_start = time.perf_counter()
                last_out = None

    final_step = pipeline.finalize()
    if final_step is not None and final_step.candidates:
        if len(pipeline.recognizer.history) >= 12:
            recorded_plays.append((cur_clock if "cur_clock" in locals() else 0.0, final_step))
    elif last_valid_step is not None:
        # Video ended on an outro/cut after a valid possession — preserve the last valid result!
        final_step = last_valid_step

    print("\n================ 戰術辨識結果摘要 ================")
    if len(recorded_plays) >= 2:
        print(f"本影片共辨識出 {len(recorded_plays)} 個有效進攻回合：")
        for idx_p, (t_end, p_step) in enumerate(recorded_plays, 1):
            c0 = p_step.candidates[0]
            tag = "CONFIRMED" if p_step.status == "CONFIRMED" else p_step.status
            print(f"  回合 {idx_p:2d} (@{t_end:5.1f}s) [{tag:10s}] {c0.name_zh} — {c0.probability * 100:.1f}%")
        print("--------------------------------------------------")
    if final_step is None:
        print("結果：尚未偵測到足夠的勇士進攻球員（可能球衣顏色未匹配或球場點位偏移）。")
        print("建議：播放時按 [s] 點擊勇士球員球衣取樣顏色，或按 [c] 重新校準球場 4 點。")
    else:
        if final_step.status == "CONFIRMED":
            side_zh = "（左側進攻鏡像）" if final_step.confirmed_mirrored else "（標準方向）"
            print("狀態：戰術已跑出 [CONFIRMED]")
            print(f"鎖定戰術：{final_step.confirmed_play_name_zh} ({final_step.confirmed_play_name_en}) {side_zh}")
        else:
            print(f"狀態：戰術未完整跑出 [{final_step.status}]")
            if final_step.breakdown_note_zh:
                print(f"說明：{final_step.breakdown_note_zh}")
        print("Top-3 候選戰術：")
        for i, c in enumerate(final_step.candidates[:3], start=1):
            print(
                f"  {i}. {c.name_zh} ({c.name_en}) — 機率 {c.probability * 100:.1f}% | 完成度 {c.matched_progress * 100:.0f}%"
            )
    print("==================================================\n")

    if video_ended_naturally:
        disp_out = last_out if last_out is not None else last_valid_out
        if disp_out is not None and final_step is not None:
            disp_out.step = final_step
        final_view = last_frame.copy()
        render_broadcast_ui(final_view, disp_out, playbook_by_id, "LOCKED", fps_ema, gpu_label, paused=True, model_tag=model_tag, play_diagrams=play_diagrams)
        cv2.putText(
            final_view,
            "VIDEO ENDED - Press Enter / Q to close",
            (26, 250),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.58,
            (60, 225, 255),
            2,
            cv2.LINE_AA,
        )
        cv2.imshow(win_name, final_view)
        print("影片已播畢並定格在最終結果畫面，按視窗內 Enter / Q / Esc 即可關閉。")
        while True:
            k = cv2.waitKey(50) & 0xFF
            if k in (ord("q"), 13, 27):
                break

    if writer is not None:
        writer.release()
        print(f"[Export] 影片已儲存完成: {args.save_out}")
    if cap is not None:
        cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
