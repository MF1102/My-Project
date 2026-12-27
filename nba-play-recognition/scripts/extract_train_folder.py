"""
Batch Extractor for the `train/` Folder.

Scans `train/<play_label>/*.mp4` and runs `extract_clip_tracks.py` on any video
that does not yet have a matching `.json` trajectory file.

Usage:
    # Extract all unextracted videos under train/
    python scripts/extract_train_folder.py --jersey blue

    # Extract only a specific play folder (e.g. train/split_action)
    python scripts/extract_train_folder.py --play split_action --jersey blue
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch extract 2D trajectories for videos in train/<play>/")
    parser.add_argument("--train-dir", default="train", help="Root training folder (default: train)")
    parser.add_argument("--play", default=None, help="Optional specific play subfolder (e.g. split_action)")
    parser.add_argument("--jersey", choices=["blue", "gold", "white"], default="blue", help="GSW jersey preset")
    parser.add_argument("--sample-jersey", action="store_true", help="Click jersey color per video")
    parser.add_argument("--overwrite", action="store_true", help="Re-extract even if .json already exists")
    args = parser.parse_args()

    root = Path(args.train_dir)
    if not root.exists():
        print(f"[Error] Folder not found: {root}")
        sys.exit(1)

    target_dirs = [root / args.play] if args.play else sorted([d for d in root.iterdir() if d.is_dir()])
    todo = []
    for play_dir in target_dirs:
        if not play_dir.exists():
            continue
        label = play_dir.name
        for vid in sorted(play_dir.glob("*.mp4")):
            out_json = play_dir / f"{vid.stem}.json"
            if out_json.exists() and not args.overwrite:
                print(f"[Skip] Already extracted: {out_json}")
                continue
            todo.append((label, vid))

    if not todo:
        print("All videos in train/ already have extracted .json trajectories! Ready to run:")
        print("  python scripts/train_play_model.py --epochs 45")
        return

    print(f"Found {len(todo)} video(s) to extract in '{root}/':")
    for idx, (label, vid) in enumerate(todo, start=1):
        print(f"\n--- [{idx}/{len(todo)}] Play: {label} | Video: {vid.name} ---")
        cmd = [
            sys.executable,
            "scripts/extract_clip_tracks.py",
            "--source", str(vid),
            "--label", label,
            "--out-dir", str(root),
            "--jersey", args.jersey,
        ]
        if args.sample_jersey:
            cmd.append("--sample-jersey")
        subprocess.run(cmd, check=False)

    print("\nBatch extraction finished! Now train your model on RTX 4060 with:")
    print("  python scripts/train_play_model.py --epochs 45")


if __name__ == "__main__":
    main()
