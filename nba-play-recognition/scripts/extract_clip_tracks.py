"""
Real NBA Broadcast Clip -> 2D Half-Court Trajectory Extractor (Dataset Builder).

Use this script to turn any real Warriors broadcast clip (.mp4) into a clean 2D
half-court trajectory JSON for training your own neural play recognition model!

Workflow (one play at a time):
1. Run on a clip with its play label:
   python scripts/extract_clip_tracks.py --source warriors_clip.mp4 --label gsw_split --jersey blue
2. Click the 4 court calibration corners once.
3. Watch the live 3D wireframe + 2D radar preview verify the extraction.
4. Saves clean 2D tracks to: train/<label>/<clip_name>.json
5. Repeat for more clips/plays, then run `python scripts/train_play_model.py`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.broadcast_pipeline import BroadcastFrameDetections, BroadcastPlayPipeline
from src.live_vision import (
    JerseyClassifier,
    PlayerMaskedCourtTracker,
    draw_court_wireframe,
    draw_mini_court_radar,
    interactive_court_calibration,
    interactive_jersey_sample,
    select_incourt_warriors,
    select_start_frame,
)
from src.playbook import get_playbook


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract 2D court trajectories from a Warriors broadcast clip")
    parser.add_argument("--source", required=True, help="Path to broadcast video clip (.mp4)")
    parser.add_argument(
        "--label",
        required=True,
        help="Play label (e.g. gsw_split, gsw_split_slip, gsw_elevator, gsw_floppy, gsw_pnr_short_roll, or custom)",
    )
    parser.add_argument("--completed", action="store_true", default=True, help="Whether play completed (default True)")
    parser.add_argument("--aborted", action="store_true", help="Mark this clip as an INCOMPLETE / aborted play")
    parser.add_argument("--jersey", choices=["blue", "gold", "white"], default="blue", help="GSW jersey preset")
    parser.add_argument("--model", default="yolo11m.pt", help="YOLO weights")
    parser.add_argument("--imgsz", type=int, default=960, help="YOLO inference size")
    parser.add_argument("--conf", type=float, default=0.28, help="Detection confidence")
    parser.add_argument("--sample-hz", type=float, default=10.0, help="Target trajectory sampling rate (Hz)")
    parser.add_argument("--out-dir", default="train", help="Root folder to save extracted JSON clips (default: train)")
    parser.add_argument("--sample-jersey", action="store_true", help="Click a Warriors jersey before extraction")
    parser.add_argument("--no-preview", action="store_true", help="Run without live preview window after calibration")
    parser.add_argument("--start-sec", type=float, default=None, help="Optional start time in seconds (headless trim)")
    parser.add_argument("--end-sec", type=float, default=None, help="Optional end time in seconds (headless trim)")
    parser.add_argument("--calib", default=None, help="Optional 4-corner pixels 'x1,y1,x2,y2,x3,y3,x4,y4' (bl_L,bl_R,el_L,el_R)")
    parser.add_argument("--out-name", default=None, help="Optional output JSON filename stem")
    args = parser.parse_args()

    import cv2
    import torch
    from ultralytics import YOLO

    use_cuda = torch.cuda.is_available()
    device = 0 if use_cuda else "cpu"
    use_half = bool(use_cuda)
    print(f"[Extractor] Device: {'CUDA FP16' if use_cuda else 'CPU'} | source={args.source} | label={args.label}")

    cap = cv2.VideoCapture(args.source)
    if not cap.isOpened():
        raise RuntimeError(f"Failed to read video: {args.source}")
    fps_prop = cap.get(cv2.CAP_PROP_FPS)
    video_fps = float(fps_prop) if (fps_prop and 5.0 <= fps_prop <= 120.0) else 30.0

    # Headless start_sec or interactive scrubber
    if args.start_sec is not None:
        start_frame_idx = max(0, int(round(args.start_sec * video_fps)))
        cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame_idx)
        ok, first_frame = cap.read()
        if not ok:
            raise RuntimeError(f"Failed to seek to {args.start_sec}s in {args.source}")
    else:
        first_frame = select_start_frame(cap, video_fps=video_fps)
        if first_frame is None:
            print(f"[Skip] 使用者跳過此影片: {args.source}")
            cap.release()
            sys.exit(0)

    model = YOLO(args.model)
    jersey_clf = JerseyClassifier(mode=args.jersey)
    if args.sample_jersey and args.calib is None:
        interactive_jersey_sample(first_frame, jersey_clf)

    if args.calib is not None:
        nums = [float(v.strip()) for v in args.calib.split(",")]
        if len(nums) != 8:
            raise ValueError("--calib requires 8 numbers: x1,y1,x2,y2,x3,y3,x4,y4")
        tracked_kp = {
            "bl_paint_left": (nums[0], nums[1]),
            "bl_paint_right": (nums[2], nums[3]),
            "elbow_left": (nums[4], nums[5]),
            "elbow_right": (nums[6], nums[7]),
        }
    else:
        tracked_kp = interactive_court_calibration(first_frame)
    if len(tracked_kp) < 4:
        print("Need at least 4 court landmarks to extract trajectories.")
        sys.exit(1)

    # Detect initial players on frame 0 so background mask ignores them from the start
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

    court_tracker = PlayerMaskedCourtTracker()
    court_tracker.initialize(first_frame, tracked_kp, player_bboxes=init_bboxes)
    pipeline = BroadcastPlayPipeline()
    playbook_by_id = {p.id: p for p in get_playbook()}

    recorded_frames: List[Dict] = []
    frame_idx = 0
    step_every = max(1, int(round(video_fps / max(args.sample_hz, 1.0))))
    t_first_recorded: Optional[float] = None

    print(f"[Extractor] 開始擷取 2D 軌跡 (video {video_fps:.1f} FPS, 每 {step_every} 幀取樣 1 點)...")

    max_frames_to_read = None
    if args.start_sec is not None and args.end_sec is not None and args.end_sec > args.start_sec:
        max_frames_to_read = int(round((args.end_sec - args.start_sec) * video_fps))

    while True:
        if max_frames_to_read is not None and frame_idx >= max_frames_to_read:
            break
        ok, frame = cap.read()
        if not ok:
            break
        frame_idx += 1
        t_vid = frame_idx / video_fps

        results = model.track(
            frame,
            persist=True,
            tracker="bytetrack.yaml",
            classes=[0, 32],
            conf=args.conf,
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
                elif cls_id == 0:
                    all_bboxes.append((x1, y1, x2, y2))
                    tid = int(b.id[0]) if b.id is not None else -1
                    if tid >= 0:
                        raw_persons.append((tid, (x1, y1, x2, y2), conf))

        live_kp, state = court_tracker.update(frame, t_vid, player_bboxes=all_bboxes)
        H_cur = court_tracker.current_homography_px_to_ft()
        players = select_incourt_warriors(frame, raw_persons, H_cur, jersey_clf)

        out = None
        if state == "LOCKED" and len(live_kp) >= 4 and (frame_idx % step_every == 0):
            dets = BroadcastFrameDetections(
                t_sec=t_vid,
                players=players,
                court_keypoints=live_kp,
                ball_pixel=ball_px,
            )
            out = pipeline.update(dets)
            if len(out.reconstructed_offense_ft) == 5:
                if t_first_recorded is None:
                    t_first_recorded = t_vid
                recorded_frames.append(
                    {
                        "t": round(t_vid - t_first_recorded, 3),
                        "players": [[round(p[0], 2), round(p[1], 2)] for p in out.reconstructed_offense_ft],
                        "ball": [round(out.reconstructed_ball_ft[0], 2), round(out.reconstructed_ball_ft[1], 2)],
                        "holder": int(out.reconstructed_holder),
                    }
                )

        if not args.no_preview:
            for p in players:
                if p.team == "offense":
                    x1, y1, x2, y2 = [int(v) for v in p.bbox]
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 185, 40), 2)
            if out is not None and out.homography_ft_to_px is not None:
                draw_court_wireframe(frame, out.homography_ft_to_px)
                draw_mini_court_radar(frame, out, playbook_by_id)
            cv2.rectangle(frame, (12, 12), (460, 56), (15, 20, 28), -1)
            cv2.putText(
                frame,
                f"EXTRACT [{args.label}] | {state} | frames: {len(recorded_frames)} | [q]stop",
                (22, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.52,
                (70, 225, 130) if state == "LOCKED" else (60, 190, 255),
                2,
                cv2.LINE_AA,
            )
            cv2.imshow("Extract 2D Play Tracks", frame)
            if (cv2.waitKey(1) & 0xFF) == ord("q"):
                break

    cap.release()
    cv2.destroyAllWindows()

    if len(recorded_frames) < 6:
        print(f"[Error] 只擷取到 {len(recorded_frames)} 幀完整 5 人軌跡（太少），未儲存。請確認球衣顏色或重新點選 4 個球場點。")
        sys.exit(1)

    out_folder = Path(args.out_dir) / args.label
    out_folder.mkdir(parents=True, exist_ok=True)
    stem = args.out_name or Path(args.source).stem
    out_path = out_folder / f"{stem}.json"

    payload = {
        "label": args.label,
        "completed": not args.aborted,
        "source_video": os.path.basename(args.source),
        "num_frames": len(recorded_frames),
        "duration_sec": recorded_frames[-1]["t"],
        "frames": recorded_frames,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"\n[Success] 已成功匯出 {len(recorded_frames)} 幀乾淨 2D 軌跡 ({recorded_frames[-1]['t']:.2f}s) -> {out_path}")
    print("接下來你可以：")
    print("  1. 繼續用更多比賽影片收集其他回合或戰術")
    print("  2. 執行 `python scripts/train_play_model.py` 在 RTX 4060 上訓練你的專屬戰術模型！")


if __name__ == "__main__":
    main()
