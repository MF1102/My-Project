"""
Automatic Half-Court Offense Video Trimmer (RTX 4060 / CUDA Accelerated).

Scans every `.mp4` video in `train/` using:
1. `models/nba_court_pose.pt` (AutoCourtDetector): detects broadcast half-court view
   (eliminates intros, coach/player closeups, bench huddles, replays, and outros).
2. `yolo11m.pt`: confirms >= 5 players are actually inside the half-court offense zone
   (eliminates empty-court walk-ups, backcourt transition jogging, and dead-ball frames).

Writes clean trimmed `.mp4` videos keeping ONLY continuous half-court offense segments
(>= 2.8s each) at full original resolution & FPS.

Usage:
    python scripts/trim_halfcourt_videos.py --dir train
"""

from __future__ import annotations

import argparse
import glob
import os
from pathlib import Path
import sys
from typing import List, Tuple

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.homography import apply_homography
from src.live_vision import AutoCourtDetector
from src.playbook import COURT_LENGTH, COURT_WIDTH


def find_halfcourt_offense_ranges(
    vid_path: Path,
    court: AutoCourtDetector,
    det,
    min_seg_sec: float = 2.8,
    min_incourt_players: int = 5,
    bridge_gap_sec: float = 0.65,
) -> Tuple[List[Tuple[int, int]], float, int, Tuple[int, int]]:
    """
    Scan a video sequentially at ~5 Hz to detect genuine half-court offense segments.
    Returns (list of (start_frame, end_frame), fps, total_frames, (width, height)).
    """
    cap = cv2.VideoCapture(str(vid_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {vid_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    scan_step = max(1, int(round(fps / 5.0)))

    court.smoothed_kp = None
    flags: List[Tuple[int, bool]] = []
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

        _, st = court.update(fr, fi / fps)
        is_halfcourt = False
        if st == "LOCKED":
            H = court.current_homography_px_to_ft()
            if H is not None:
                res = det.predict(fr, classes=[0], conf=0.28, imgsz=640, device=0, half=True, verbose=False)
                incourt = 0
                if res and res[0].boxes is not None:
                    for b in res[0].boxes:
                        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0]]
                        fx, fy = apply_homography(H, 0.5 * (x1 + x2), y2)
                        if -4.5 <= fx <= COURT_WIDTH + 4.5 and -4.5 <= fy <= COURT_LENGTH + 6.0:
                            incourt += 1
                if incourt >= min_incourt_players:
                    is_halfcourt = True
        flags.append((fi, is_halfcourt))
        fi += 1

    total_frames = fi
    cap.release()

    if not flags:
        return [], fps, total_frames, (w, h)

    # Bridge brief single/double-sample detection flickers (<= bridge_gap_sec)
    max_gap_samples = max(1, int(round(bridge_gap_sec * 5.0)))
    vals = [ok for _, ok in flags]
    n = len(vals)
    i = 0
    while i < n:
        if not vals[i]:
            j = i
            while j < n and not vals[j]:
                j += 1
            if i > 0 and j < n and (j - i) <= max_gap_samples:
                for k in range(i, j):
                    vals[k] = True
            i = j
        else:
            i += 1

    # Extract contiguous True intervals lasting >= min_seg_sec
    ranges: List[Tuple[int, int]] = []
    start_idx = None
    for idx, v in enumerate(vals):
        if v and start_idx is None:
            start_idx = idx
        elif (not v) and start_idx is not None:
            f0 = flags[start_idx][0]
            f1 = min(total_frames, flags[idx - 1][0] + scan_step)
            if (f1 - f0) / fps >= min_seg_sec:
                ranges.append((f0, f1))
            start_idx = None
    if start_idx is not None:
        f0 = flags[start_idx][0]
        f1 = total_frames
        if (f1 - f0) / fps >= min_seg_sec:
            ranges.append((f0, f1))

    # Merge any overlapping/adjacent ranges within 0.3s
    merged: List[Tuple[int, int]] = []
    pad_f = int(round(0.25 * fps))
    for f0, f1 in ranges:
        f0_p = max(0, f0 - pad_f)
        f1_p = min(total_frames, f1 + pad_f)
        if merged and f0_p <= merged[-1][1] + int(0.3 * fps):
            merged[-1] = (merged[-1][0], max(merged[-1][1], f1_p))
        else:
            merged.append((f0_p, f1_p))

    return merged, fps, total_frames, (w, h)


def write_trimmed_video(
    src_path: Path,
    dst_path: Path,
    ranges: List[Tuple[int, int]],
    fps: float,
    size_wh: Tuple[int, int],
) -> int:
    """Sequentially copy only frames inside `ranges` to `dst_path` at full resolution & FPS."""
    cap = cv2.VideoCapture(str(src_path))
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(dst_path), fourcc, fps, size_wh)
    if not writer.isOpened():
        cap.release()
        raise RuntimeError(f"Failed to open VideoWriter for {dst_path}")

    written = 0
    r_idx = 0
    fi = 0
    while r_idx < len(ranges):
        f0, f1 = ranges[r_idx]
        if fi < f0:
            if not cap.grab():
                break
            fi += 1
            continue
        if fi >= f1:
            r_idx += 1
            continue
        ok, frame = cap.read()
        if not ok:
            break
        writer.write(frame)
        written += 1
        fi += 1

    writer.release()
    cap.release()
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Trim all training videos to keep ONLY half-court offense")
    parser.add_argument("--dir", default="train", help="Root directory containing play subfolders")
    parser.add_argument("--min-seg-sec", type=float, default=2.8, help="Minimum half-court segment duration (sec)")
    parser.add_argument("--min-players", type=int, default=5, help="Minimum in-court players to count as offense")
    parser.add_argument("--dry-run", action="store_true", help="Only report detected ranges without overwriting")
    args = parser.parse_args()

    from ultralytics import YOLO

    court = AutoCourtDetector("models/nba_court_pose.pt", device=0, half=True, conf=0.25)
    det = YOLO("yolo11m.pt")

    videos = sorted(glob.glob(os.path.join(args.dir, "*", "*.mp4")))
    print(f"Found {len(videos)} videos under '{args.dir}/'\n", flush=True)

    total_orig_sec = 0.0
    total_new_sec = 0.0

    for i, vp in enumerate(videos, 1):
        p = Path(vp)
        ranges, fps, total_f, (w, h) = find_halfcourt_offense_ranges(
            p,
            court=court,
            det=det,
            min_seg_sec=args.min_seg_sec,
            min_incourt_players=args.min_players,
        )
        orig_sec = total_f / max(fps, 1.0)
        kept_f = sum(f1 - f0 for f0, f1 in ranges)
        kept_sec = kept_f / max(fps, 1.0)
        total_orig_sec += orig_sec

        if not ranges or kept_sec < 2.5:
            print(f"[{i:2d}] [KEEP_ORIG] {p.parent.name}/{p.name} ({orig_sec:.1f}s) -> no clean sub-ranges found, untouched", flush=True)
            total_new_sec += orig_sec
            continue

        # If already >= 94% pure half-court offense (like warriors_clip.mp4 8.0s), skip re-encoding!
        if kept_sec / max(orig_sec, 0.1) >= 0.94:
            print(f"[{i:2d}] [ALREADY_CLEAN] {p.parent.name}/{p.name} | {orig_sec:.1f}s (already {kept_sec*100/orig_sec:.0f}% pure half-court)", flush=True)
            total_new_sec += orig_sec
            continue

        total_new_sec += kept_sec
        seg_str = ", ".join(f"{a/fps:.1f}-{b/fps:.1f}s" for a, b in ranges[:5])
        if len(ranges) > 5:
            seg_str += f", ... (+{len(ranges)-5} more)"

        if args.dry_run:
            print(f"[{i:2d}] [DRY] {p.parent.name}/{p.name} | {orig_sec:5.1f}s -> {kept_sec:5.1f}s ({len(ranges)} segs: {seg_str})", flush=True)
            continue

        tmp_path = p.with_suffix(".trimmed.mp4")
        written = write_trimmed_video(p, tmp_path, ranges, fps, (w, h))

        # Verify output video is 100% readable before replacing original
        vcheck = cv2.VideoCapture(str(tmp_path))
        ok_read, _ = vcheck.read()
        v_frames = int(vcheck.get(cv2.CAP_PROP_FRAME_COUNT))
        vcheck.release()

        if ok_read and written >= int(2.0 * fps) and v_frames > 0:
            os.replace(str(tmp_path), str(p))
            print(f"[{i:2d}] [TRIMMED] {p.parent.name:12s} | {p.name[:34]:34s} | {orig_sec:5.1f}s -> {kept_sec:5.1f}s ({len(ranges):2d} segs) | {w}x{h}", flush=True)
        else:
            if tmp_path.exists():
                tmp_path.unlink()
            print(f"[{i:2d}] [ERR_KEPT_ORIG] {p.parent.name}/{p.name} (verify failed)", flush=True)

    print(f"\n=== TRIM SUMMARY: {total_orig_sec:.1f}s -> {total_new_sec:.1f}s (removed {total_orig_sec - total_new_sec:.1f}s of non-half-court footage) ===", flush=True)


if __name__ == "__main__":
    main()
