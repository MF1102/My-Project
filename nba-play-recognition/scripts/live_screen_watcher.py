"""
Golden State Warriors Live Broadcast Watcher (Local Desktop Tool).

Run this script on your local PC/Mac (with GPU recommended) while watching a live
NBA Warriors stream (League Pass / ELTA / Twitch / YouTube) or analyzing an MP4 clip.

Workflow:
1. Captures your live stream window region (`--source screen`) or reads a broadcast video (`--source clip.mp4`).
2. One-click 4-point Court Calibration (or plug in a Court Keypoint CNN) + Lucas-Kanade Optical Flow
   to dynamically track court landmarks across live TV camera pans & zooms.
3. Runs YOLOv11 + ByteTrack to detect & track players and the basketball, classifies Golden State Warriors
   jerseys (Royal Blue / Gold / White HSV heuristics), and projects player feet onto the 50x47 ft half-court.
4. Feeds tracks into ProgressivePlayRecognizer and displays a live Broadcast AR + HUD overlay window:
   - Developing: Live progressive probabilities for Warriors sets
   - Confirmed: Play name + projected 3D floor arrows + mini 2D tactical diagram
   - Incomplete: Top-3 possible Warriors plays

Install local dependencies first:
    pip install -r requirements-live.txt

Usage examples:
    python scripts/live_screen_watcher.py --source warriors_clip.mp4
    python scripts/live_screen_watcher.py --source screen --monitor 1
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.broadcast_pipeline import (
    BroadcastFrameDetections,
    BroadcastPlayPipeline,
    PlayerDetection,
)
from src.homography import COURT_LANDMARKS_FT, apply_homography
from src.playbook import get_playbook, sample_waypoints, COURT_WIDTH


CALIBRATION_ORDER = [
    ("bl_paint_left", "1. 點擊「左側禁區底線角」(17, 0)"),
    ("bl_paint_right", "2. 點擊「右側禁區底線角」(33, 0)"),
    ("elbow_left", "3. 點擊「左側罰球線肘區」(17, 19)"),
    ("elbow_right", "4. 點擊「右側罰球線肘區」(33, 19)"),
    ("top_of_key_3pt", "5. 點擊「弧頂三分線頂點」(25, 29) [可按 Enter 跳過]"),
]


def classify_warriors_jersey(frame_bgr, bbox, jersey_mode: str = "blue") -> str:
    """
    Lightweight HSV jersey classifier separating Golden State Warriors from opponent.
    jersey_mode: "blue" (Icon Royal Blue), "gold" (Statement Gold), or "white" (Association White).
    """
    import cv2
    import numpy as np

    h_img, w_img = frame_bgr.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in bbox]
    # Sample upper-torso region (20%..55% height, 25%..75% width)
    tx1 = max(0, x1 + int((x2 - x1) * 0.25))
    tx2 = min(w_img, x1 + int((x2 - x1) * 0.75))
    ty1 = max(0, y1 + int((y2 - y1) * 0.20))
    ty2 = min(h_img, y1 + int((y2 - y1) * 0.55))
    crop = frame_bgr[ty1:ty2, tx1:tx2]
    if crop.size == 0:
        return "defense"

    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    if jersey_mode == "blue":
        # GSW Royal Blue (H ~ 100..130, high saturation)
        mask = cv2.inRange(hsv, np.array([98, 70, 45]), np.array([132, 255, 255]))
    elif jersey_mode == "gold":
        # GSW Gold / Yellow (H ~ 18..35)
        mask = cv2.inRange(hsv, np.array([16, 85, 90]), np.array([36, 255, 255]))
    else:
        # GSW White (low saturation, high value)
        mask = cv2.inRange(hsv, np.array([0, 0, 175]), np.array([180, 50, 255]))

    ratio = float(np.count_nonzero(mask)) / max(mask.size, 1)
    return "offense" if ratio > 0.24 else "defense"


def interactive_court_calibration(frame_bgr) -> Dict[str, Tuple[float, float]]:
    """Let user click 4-5 court landmarks on the first frame to initialize dynamic tracking."""
    import cv2

    pts: Dict[str, Tuple[float, float]] = {}
    idx = 0
    display = frame_bgr.copy()

    def on_mouse(event, x, y, flags, param):
        nonlocal idx, display
        if event == cv2.EVENT_LBUTTONDOWN and idx < len(CALIBRATION_ORDER):
            name, _ = CALIBRATION_ORDER[idx]
            pts[name] = (float(x), float(y))
            idx += 1

    win = "GSW Live Calibration (Click 4-5 Court Landmarks)"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.setMouseCallback(win, on_mouse)

    while idx < len(CALIBRATION_ORDER):
        display = frame_bgr.copy()
        _, prompt = CALIBRATION_ORDER[idx]
        cv2.rectangle(display, (12, 12), (760, 56), (15, 20, 30), -1)
        cv2.putText(display, prompt, (22, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (255, 210, 60), 2)
        for name, (px, py) in pts.items():
            cv2.circle(display, (int(px), int(py)), 6, (0, 230, 120), -1)
            cv2.putText(display, name, (int(px) + 8, int(py) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        cv2.imshow(win, display)
        key = cv2.waitKey(20) & 0xFF
        if key == 13 and len(pts) >= 4:  # Enter
            break
        if key == 27:  # Esc
            break

    cv2.destroyWindow(win)
    return pts


def draw_ar_hud(frame_bgr, out, playbook_by_id) -> None:
    """Draw live Broadcast AR floor arrows (via H^-1) and top-left HUD."""
    import cv2
    import numpy as np

    step = out.step
    H_inv = out.homography_ft_to_px

    # 1. Draw AR tactical floor arrows when play is CONFIRMED
    if step and step.status == "CONFIRMED" and step.confirmed_play_id and H_inv is not None:
        play = playbook_by_id[step.confirmed_play_id]
        for r in range(5):
            pts_px = []
            for k in range(21):
                x, y = sample_waypoints(play.waypoints[r], k / 20.0)
                if step.confirmed_mirrored:
                    x = COURT_WIDTH - x
                u, v = apply_homography(H_inv, x, y)
                pts_px.append((int(u), int(v)))
            for i in range(len(pts_px) - 1):
                cv2.line(frame_bgr, pts_px[i], pts_px[i + 1], (44, 199, 255), 3, cv2.LINE_AA)

    # 2. Translucent broadcast HUD box
    overlay = frame_bgr.copy()
    cv2.rectangle(overlay, (16, 16), (430, 198), (15, 20, 28), -1)
    cv2.addWeighted(overlay, 0.78, frame_bgr, 0.22, 0, frame_bgr)

    if step is None:
        cv2.putText(frame_bgr, "GSW Play AI: Waiting for 5 offensive players...", (28, 48),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.58, (220, 225, 235), 2)
        return

    status_color = (70, 220, 120) if step.status == "CONFIRMED" else (44, 199, 255) if step.status == "INCOMPLETE" else (245, 165, 65)
    title = (
        f"CONFIRMED: {step.confirmed_play_name_en}"
        if step.status == "CONFIRMED"
        else "INCOMPLETE PLAY - Top Candidates"
        if step.status == "INCOMPLETE"
        else f"TRACKING: {step.candidates[0].name_en}"
    )
    cv2.putText(frame_bgr, title, (28, 46), cv2.FONT_HERSHEY_SIMPLEX, 0.62, status_color, 2, cv2.LINE_AA)

    for i, c in enumerate(step.candidates[:3]):
        y = 82 + i * 36
        pct = int(c.probability * 100)
        prog = int(c.matched_progress * 100)
        cv2.putText(frame_bgr, f"{i + 1}. {c.name_en} ({pct}% | prog {prog}%)", (28, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.52, (235, 240, 248), 1, cv2.LINE_AA)
        bar_w = int(360 * c.probability)
        cv2.rectangle(frame_bgr, (28, y + 6), (388, y + 14), (45, 55, 70), -1)
        cv2.rectangle(frame_bgr, (28, y + 6), (28 + bar_w, y + 14), status_color if i == 0 else (140, 155, 175), -1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Golden State Warriors Live Broadcast 3D Play Recognizer")
    parser.add_argument("--source", default="screen", help="'screen', video path (.mp4), or camera index")
    parser.add_argument("--monitor", type=int, default=1, help="Monitor index for screen capture (mss)")
    parser.add_argument("--jersey", choices=["blue", "gold", "white"], default="blue", help="GSW jersey color")
    parser.add_argument("--model", default="yolo11n.pt", help="Ultralytics YOLO model weights")
    args = parser.parse_args()

    try:
        import cv2
        import numpy as np
        from ultralytics import YOLO
    except ImportError as exc:
        print("Missing local CV dependencies. Install them on your PC with:")
        print("    pip install -r requirements-live.txt")
        print(f"Import error: {exc}")
        sys.exit(1)

    model = YOLO(args.model)
    pipeline = BroadcastPlayPipeline()
    playbook_by_id = {p.id: p for p in get_playbook()}

    sct = None
    cap = None
    mon = None
    if args.source == "screen":
        import mss
        sct = mss.mss()
        mon = sct.monitors[args.monitor]
        first_frame = cv2.cvtColor(np.array(sct.grab(mon)), cv2.COLOR_BGRA2BGR)
    else:
        src = int(args.source) if args.source.isdigit() else args.source
        cap = cv2.VideoCapture(src)
        ok, first_frame = cap.read()
        if not ok:
            raise RuntimeError(f"Failed to read source: {args.source}")

    # Step 1: Initialize court landmarks on current camera view
    tracked_kp = interactive_court_calibration(first_frame)
    if len(tracked_kp) < 4:
        print("Need at least 4 court landmarks to solve Homography.")
        sys.exit(1)

    kp_names = list(tracked_kp.keys())
    kp_pts = np.array([tracked_kp[k] for k in kp_names], dtype=np.float32).reshape(-1, 1, 2)
    prev_gray = cv2.cvtColor(first_frame, cv2.COLOR_BGR2GRAY)

    t_start = time.perf_counter()
    print("Live Warriors Play Recognition running! Press 'r' to reset possession, 'c' to recalibrate, 'q' to quit.")

    while True:
        if sct is not None:
            frame = cv2.cvtColor(np.array(sct.grab(mon)), cv2.COLOR_BGRA2BGR)
        else:
            ok, frame = cap.read()
            if not ok:
                break

        # Step 2: Dynamically track court landmarks across live camera pan/zoom via Optical Flow
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        next_pts, status, _ = cv2.calcOpticalFlowPyrLK(prev_gray, gray, kp_pts, None)
        live_kp: Dict[str, Tuple[float, float]] = {}
        if next_pts is not None and status is not None:
            for i, ok_pt in enumerate(status.flatten()):
                if ok_pt == 1:
                    live_kp[kp_names[i]] = (float(next_pts[i][0][0]), float(next_pts[i][0][1]))
            kp_pts = next_pts
        prev_gray = gray

        # Step 3: YOLOv11 + ByteTrack player (class 0) & sports ball (class 32) tracking
        results = model.track(frame, persist=True, classes=[0, 32], conf=0.35, verbose=False)
        players: List[PlayerDetection] = []
        ball_px: Optional[Tuple[float, float]] = None

        if results and results[0].boxes is not None:
            boxes = results[0].boxes
            for b in boxes:
                cls_id = int(b.cls[0])
                x1, y1, x2, y2 = [float(v) for v in b.xyxy[0]]
                conf = float(b.conf[0])
                if cls_id == 32:
                    ball_px = ((x1 + x2) * 0.5, (y1 + y2) * 0.5)
                elif cls_id == 0:
                    tid = int(b.id[0]) if b.id is not None else -1
                    if tid < 0:
                        continue
                    team = classify_warriors_jersey(frame, (x1, y1, x2, y2), jersey_mode=args.jersey)
                    players.append(PlayerDetection(tid, (x1, y1, x2, y2), team, conf))

        dets = BroadcastFrameDetections(
            t_sec=time.perf_counter() - t_start,
            players=players,
            court_keypoints=live_kp,
            ball_pixel=ball_px,
        )
        out = pipeline.update(dets)
        draw_ar_hud(frame, out, playbook_by_id)

        cv2.imshow("GSW Live Broadcast Play Recognition", frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("r"):
            pipeline.reset()
            t_start = time.perf_counter()
        if key == ord("c"):
            tracked_kp = interactive_court_calibration(frame)
            kp_names = list(tracked_kp.keys())
            kp_pts = np.array([tracked_kp[k] for k in kp_names], dtype=np.float32).reshape(-1, 1, 2)

    if cap is not None:
        cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
