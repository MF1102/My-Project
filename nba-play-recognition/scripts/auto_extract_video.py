"""
Zero-Click Automatic Possession Segmenter & 2D Trajectory Extractor.

Uses `models/nba_court_pose.pt` (AutoCourtDetector) + `yolo11m.pt` (FP16) on RTX 4060
to automatically find clean continuous half-court possessions in any broadcast compilation
video and save them as `train/<label>/<prefix>_01.json`, `_02.json`, ...
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional, Tuple

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.broadcast_pipeline import BroadcastFrameDetections, BroadcastPlayPipeline
from src.live_vision import AutoCourtDetector, JerseyClassifier, select_incourt_warriors


class _NoOpRecognizer:
    """Fast no-op recognizer for trajectory extraction (no DTW overhead, supports 3..5 players)."""
    def __init__(self) -> None:
        self.history = []

    def reset(self) -> None:
        self.history = []

    def update(self, frame_dict):
        return None


def auto_extract_video(
    vid_path: str,
    label: str,
    out_prefix: str,
    det,
    court: AutoCourtDetector,
    max_clips: int = 6,
    out_root: str = "train",
    jersey_mode: Optional[str] = "blue",
) -> int:
    cap = cv2.VideoCapture(vid_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 60.0
    step_every = max(1, int(round(fps / 10.0)))
    total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    print(f"\n[Scan] {os.path.basename(vid_path)} ({total_f / fps:.1f}s @ {fps:.1f}fps) -> {label}")

    scan_step = max(1, int(round(fps / 5.0)))
    segments: List[Tuple[int, int]] = []
    seg_start: Optional[int] = None
    lost_streak = 0
    prev_hist = None
    court.smoothed_kp = None

    # Fast sequential grab() scan (8x faster than H.264 seek) + direct scene-cut & basket-flip splitting
    fi = 0
    while True:
        if fi % scan_step != 0:
            if not cap.grab():
                break
            fi += 1
            continue
        ok, fr = cap.read()
        if not ok:
            break

        gray = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        hist = cv2.calcHist([gray], [0], None, [32], [0, 256])
        cv2.normalize(hist, hist)
        hist_cut = (prev_hist is not None and float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL)) < 0.72)
        prev_hist = hist

        _, st = court.update(fr, fi / fps)
        cam_cut = getattr(court, "camera_jumped", False)

        if (hist_cut or cam_cut) and seg_start is not None:
            dur = (fi - seg_start) / fps
            if dur >= 3.0:
                segments.append((seg_start, min(fi, seg_start + int(10.0 * fps))))
            seg_start = fi if st == "LOCKED" else None
            lost_streak = 0
            fi += 1
            continue

        if st == "LOCKED":
            if seg_start is None:
                seg_start = fi
            lost_streak = 0
        else:
            lost_streak += 1
            if seg_start is not None and lost_streak >= 3:
                dur = (fi - seg_start) / fps
                if dur >= 3.0:
                    segments.append((seg_start, min(fi, seg_start + int(10.0 * fps))))
                seg_start = None
        fi += 1
    if seg_start is not None and (fi - seg_start) / fps >= 3.0:
        segments.append((seg_start, min(fi, seg_start + int(10.0 * fps))))

    print(f"  Found {len(segments)} candidate half-court segments", flush=True)
    saved = 0
    out_dir = Path(out_root) / label
    out_dir.mkdir(parents=True, exist_ok=True)

    for f0, f1 in segments:
        if saved >= max_clips:
            break
        cap.set(cv2.CAP_PROP_POS_FRAMES, (f0 + f1) // 2)
        ok, mid_fr = cap.read()
        if not ok:
            continue
        court.smoothed_kp = None
        _, st_m = court.update(mid_fr, 0.0)
        if st_m != "LOCKED":
            continue
        H_m = court.current_homography_px_to_ft()
        res_m = det.predict(mid_fr, classes=[0], conf=0.28, imgsz=960, device=0, half=True, verbose=False)
        raw_m = (
            [(i, tuple(float(v) for v in b.xyxy[0]), float(b.conf[0])) for i, b in enumerate(res_m[0].boxes)]
            if res_m and res_m[0].boxes is not None
            else []
        )
        if jersey_mode == "gsw":
            # Prefer Warriors blue/gold first so white opponent defenders are never stolen
            best_mode, best_cnt = "blue", -1
            for mode in ("blue", "gold"):
                jc = JerseyClassifier(mode)
                pl = select_incourt_warriors(mid_fr, raw_m, H_m, jc)
                cnt = sum(1 for p in pl if p.team == "offense")
                if cnt > best_cnt:
                    best_cnt, best_mode = cnt, mode
        elif jersey_mode:
            best_mode = jersey_mode
            jc_check = JerseyClassifier(best_mode)
            pl_check = select_incourt_warriors(mid_fr, raw_m, H_m, jc_check)
            best_cnt = sum(1 for p in pl_check if p.team == "offense")
        else:
            best_mode, best_cnt = "blue", -1
            for mode in ("blue", "gold", "white"):
                jc = JerseyClassifier(mode)
                pl = select_incourt_warriors(mid_fr, raw_m, H_m, jc)
                cnt = sum(1 for p in pl if p.team == "offense")
                if cnt > best_cnt:
                    best_cnt, best_mode = cnt, mode
        if best_cnt < 3:
            continue

        cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
        pipe = BroadcastPlayPipeline(recognizer=_NoOpRecognizer(), min_slots=3)
        jc = JerseyClassifier(best_mode)
        court.smoothed_kp = None
        frames_rec = []
        t_first: Optional[float] = None
        for fi in range(f0, f1):
            ok, fr = cap.read()
            if not ok:
                break
            if (fi - f0) % step_every != 0:
                continue
            t_vid = (fi - f0) / fps
            lkp, st = court.update(fr, t_vid)
            if st != "LOCKED":
                continue
            res = det.track(
                fr,
                persist=(fi != f0),
                tracker="bytetrack.yaml",
                classes=[0, 32],
                conf=0.28,
                imgsz=960,
                device=0,
                half=True,
                verbose=False,
            )
            raw_p = []
            ball_px = None
            bconf = 0.0
            if res and res[0].boxes is not None:
                for b in res[0].boxes:
                    cid = int(b.cls[0])
                    x1, y1, x2, y2 = [float(v) for v in b.xyxy[0]]
                    cf = float(b.conf[0])
                    if cid == 32 and cf > bconf:
                        bconf = cf
                        ball_px = ((x1 + x2) * 0.5, (y1 + y2) * 0.5)
                    elif cid == 0:
                        tid = int(b.id[0]) if b.id is not None else -1
                        if tid >= 0:
                            raw_p.append((tid, (x1, y1, x2, y2), cf))
            H = court.current_homography_px_to_ft()
            pl = select_incourt_warriors(fr, raw_p, H, jc)
            out = pipe.update(BroadcastFrameDetections(t_vid, pl, lkp, ball_px))
            if len(out.reconstructed_offense_ft) >= 3:
                if t_first is None:
                    t_first = t_vid
                frames_rec.append(
                    {
                        "t": round(t_vid - t_first, 3),
                        "players": [[round(p[0], 2), round(p[1], 2)] for p in out.reconstructed_offense_ft],
                        "ball": [round(out.reconstructed_ball_ft[0], 2), round(out.reconstructed_ball_ft[1], 2)],
                        "holder": int(out.reconstructed_holder),
                    }
                )
        if len(frames_rec) >= 16:
            saved += 1
            out_path = out_dir / f"{out_prefix}_{saved:02d}.json"
            dur_s = frames_rec[-1]["t"]
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "label": label,
                        "completed": True,
                        "source_video": os.path.basename(vid_path),
                        "jersey_mode": best_mode,
                        "num_frames": len(frames_rec),
                        "duration_sec": dur_s,
                        "frames": frames_rec,
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
            print(f"  [Saved] {out_path} ({len(frames_rec)} frames, {dur_s:.1f}s, jersey={best_mode})")
    cap.release()
    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-extract half-court play clips using AutoCourtDetector")
    parser.add_argument("--source", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--max-clips", type=int, default=6)
    parser.add_argument("--jersey", default="blue", help="GSW jersey mode ('blue', 'gold', 'white', or 'auto')")
    args = parser.parse_args()

    from ultralytics import YOLO

    det = YOLO("yolo11m.pt")
    court = AutoCourtDetector("models/nba_court_pose.pt", device=0, half=True, conf=0.25)
    j_mode = None if args.jersey == "auto" else args.jersey
    n = auto_extract_video(args.source, args.label, args.prefix, det, court, max_clips=args.max_clips, jersey_mode=j_mode)
    print(f"[Done] Extracted {n} clip(s) for {args.label}")


if __name__ == "__main__":
    main()
