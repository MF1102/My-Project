"""
Train an Automatic NBA Broadcast Half-Court Keypoint Detector (YOLO11n-Pose) on RTX 4060.

Eliminates manual 4-point clicking!
Detects the 4 canonical NBA paint corners directly on any live TV sideline broadcast frame:
  kp0: bl_paint_left  (17, 0)
  kp1: bl_paint_right (33, 0)
  kp2: elbow_left     (17, 19)
  kp3: elbow_right    (33, 19)

Generates a diverse multi-arena training dataset automatically from our verified 1080p
broadcast clips using PlayerMaskedCourtTracker + arena color/lighting/flip augmentations,
then fine-tunes `yolo11n-pose.pt` on CUDA and exports `models/nba_court_pose.pt`.
"""

from __future__ import annotations

import glob
import os
import random
import shutil
import sys
from pathlib import Path
from typing import List, Tuple

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.live_vision import PlayerMaskedCourtTracker


def _write_yolo_pose_sample(
    img_bgr: np.ndarray,
    kps_xy: List[Tuple[float, float]],
    img_out: Path,
    lbl_out: Path,
) -> bool:
    h, w = img_bgr.shape[:2]
    xs = [p[0] for p in kps_xy]
    ys = [p[1] for p in kps_xy]
    # Ensure at least 3 corners are inside frame and box is valid
    in_frame = sum(1 for x, y in kps_xy if 0 <= x < w and 0 <= y < h)
    if in_frame < 3:
        return False

    x1 = max(0.0, min(xs) - 40.0)
    y1 = max(0.0, min(ys) - 40.0)
    x2 = min(float(w - 1), max(xs) + 40.0)
    y2 = min(float(h - 1), max(ys) + 40.0)
    bw = (x2 - x1) / w
    bh = (y2 - y1) / h
    cx = ((x1 + x2) * 0.5) / w
    cy = ((y1 + y2) * 0.5) / h
    if bw < 0.05 or bh < 0.05:
        return False

    kp_tokens = []
    for x, y in kps_xy:
        if 0 <= x < w and 0 <= y < h:
            kp_tokens.append(f"{x / w:.6f} {y / h:.6f} 2")
        else:
            kp_tokens.append(f"{max(0.0, min(1.0, x / w)):.6f} {max(0.0, min(1.0, y / h)):.6f} 1")

    cv2.imwrite(str(img_out), img_bgr, [cv2.IMWRITE_JPEG_QUALITY, 90])
    lbl_out.write_text(f"0 {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f} " + " ".join(kp_tokens) + "\n", encoding="utf-8")
    return True


def _augment_arena_color(img_bgr: np.ndarray, rng: random.Random) -> np.ndarray:
    """Shift hue/saturation/brightness and optionally add a simulated browser/YouTube bottom bar."""
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV).astype(np.int16)
    hsv[:, :, 0] = (hsv[:, :, 0] + rng.randint(-50, 50)) % 180
    hsv[:, :, 1] = np.clip(hsv[:, :, 1] * rng.uniform(0.7, 1.3), 0, 255)
    hsv[:, :, 2] = np.clip(hsv[:, :, 2] * rng.uniform(0.8, 1.2), 0, 255)
    out = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
    if rng.random() < 0.45:
        # Simulate YouTube / League Pass dark bottom playback bar so court model ignores it
        h, w = out.shape[:2]
        bar_h = int(h * rng.uniform(0.06, 0.11))
        out[h - bar_h :, :] = (out[h - bar_h :, :] * 0.25).astype(np.uint8)
        cv2.line(out, (10, h - bar_h + 4), (w - 10, h - bar_h + 4), (60, 60, 230), 2)
    return out


def main() -> None:
    from ultralytics import YOLO

    v_sp_list = sorted(glob.glob("train/split_action/WDqTtNw2MXQ*.mp4"))
    if not v_sp_list:
        raise RuntimeError("Missing 1080p source video WDqTtNw2MXQ in train/split_action")
    v_sp = v_sp_list[0]

    # Verified multi-arena, both LEFT-basket and RIGHT-basket segments (+ YouTube screen recording)
    segments = [
        ("heat_R1", v_sp, 9, 21, (1265, 455, 1440, 585, 865, 485, 990, 635)),
        ("lakers_R1", v_sp, 33, 40, (1360, 485, 1555, 625, 840, 515, 965, 680)),
        ("lakers_L1", v_sp, 48, 54, (435, 620, 590, 480, 965, 675, 1085, 520)),
        ("heat_R2", v_sp, 61, 69, (1370, 455, 1560, 590, 965, 490, 1090, 645)),
        ("heat_R3", v_sp, 80, 88, (1340, 455, 1535, 595, 935, 490, 1065, 645)),
        ("lakers_ontario_L2", v_sp, 130, 139, (350, 680, 580, 535, 840, 745, 985, 585)),
    ]
    if os.path.exists("warriors_clip.mp4"):
        segments.append(("wclip_R1", "warriors_clip.mp4", 2.0, 7.8, (930, 405, 1072, 502, 532, 428, 615, 535)))

    ds_root = Path("models/_court_pose_ds")
    if ds_root.exists():
        shutil.rmtree(ds_root)
    for split in ("train", "val"):
        (ds_root / "images" / split).mkdir(parents=True, exist_ok=True)
        (ds_root / "labels" / split).mkdir(parents=True, exist_ok=True)

    det_model = YOLO("yolo11m.pt")
    rng = random.Random(42)
    sample_id = 0
    order = ["bl_paint_left", "bl_paint_right", "elbow_left", "elbow_right"]

    print("[Dataset] Auto-labeling multi-arena NBA court keypoints from 1080p broadcast segments...")
    for seg_name, vid, s0, s1, c in segments:
        cap = cv2.VideoCapture(vid)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(s0 * fps))
        ok, first = cap.read()
        if not ok:
            cap.release()
            continue

        kp0 = {
            "bl_paint_left": (float(c[0]), float(c[1])),
            "bl_paint_right": (float(c[2]), float(c[3])),
            "elbow_left": (float(c[4]), float(c[5])),
            "elbow_right": (float(c[6]), float(c[7])),
        }
        init_res = det_model.predict(first, classes=[0], conf=0.3, imgsz=640, device=0, half=True, verbose=False)
        init_bb = [tuple(float(v) for v in b.xyxy[0]) for b in init_res[0].boxes] if init_res and init_res[0].boxes is not None else []
        tracker = PlayerMaskedCourtTracker()
        tracker.initialize(first, kp0, player_bboxes=init_bb)

        # Sample ~22 frames per segment
        total_f = int((s1 - s0) * fps)
        save_every = max(1, total_f // 22)
        saved_seg = 0

        for fi in range(1, total_f):
            ok, fr = cap.read()
            if not ok:
                break
            res = det_model.predict(fr, classes=[0], conf=0.3, imgsz=640, device=0, half=True, verbose=False)
            all_bb = [tuple(float(v) for v in b.xyxy[0]) for b in res[0].boxes] if res and res[0].boxes is not None else []
            lkp, state = tracker.update(fr, fi / fps, player_bboxes=all_bb)
            if state != "LOCKED" or len(lkp) < 4:
                continue
            if fi % save_every != 0:
                continue

            # Resize to 960x540 for fast YOLO11n-pose training
            fh, fw = fr.shape[:2]
            tw, th = 960, 540
            sx, sy = tw / fw, th / fh
            fr_small = cv2.resize(fr, (tw, th))
            kps = [(lkp[k][0] * sx, lkp[k][1] * sy) for k in order]

            split = "val" if (seg_name == "lakers_ontario_L2" or saved_seg % 8 == 7) else "train"
            sample_id += 1
            if _write_yolo_pose_sample(
                fr_small, kps,
                ds_root / "images" / split / f"{seg_name}_{sample_id:04d}.jpg",
                ds_root / "labels" / split / f"{seg_name}_{sample_id:04d}.txt",
            ):
                saved_seg += 1

            # For training split, add 1 arena-color-jittered + horizontally-flipped copy
            # Horizontal flip flips LEFT-basket <-> RIGHT-basket and swaps bl_L<->bl_R, el_L<->el_R!
            if split == "train":
                aug_img = _augment_arena_color(cv2.flip(fr_small, 1), rng)
                flip_kps = [
                    (tw - kps[1][0], kps[1][1]),  # new bl_L = flipped bl_R
                    (tw - kps[0][0], kps[0][1]),  # new bl_R = flipped bl_L
                    (tw - kps[3][0], kps[3][1]),  # new el_L = flipped el_R
                    (tw - kps[2][0], kps[2][1]),  # new el_R = flipped el_L
                ]
                sample_id += 1
                _write_yolo_pose_sample(
                    aug_img, flip_kps,
                    ds_root / "images" / "train" / f"{seg_name}_{sample_id:04d}_flip.jpg",
                    ds_root / "labels" / "train" / f"{seg_name}_{sample_id:04d}_flip.txt",
                )
        cap.release()
        print(f"  {seg_name}: {saved_seg} base frames (+ flipped color-aug)")

    yaml_path = ds_root / "court_pose.yaml"
    yaml_path.write_text(
        f"path: {ds_root.resolve().as_posix()}\n"
        f"train: images/train\n"
        f"val: images/val\n"
        f"kpt_shape: [4, 3]\n"
        f"flip_idx: [1, 0, 3, 2]\n"
        f"names:\n"
        f"  0: nba_paint\n",
        encoding="utf-8",
    )

    print("\n[Train] Fine-tuning yolo11n-pose.pt on RTX 4060 CUDA...")
    pose_model = YOLO("yolo11n-pose.pt")
    pose_model.train(
        data=str(yaml_path),
        epochs=40,
        imgsz=640,
        batch=16,
        device=0,
        project="models/_court_pose_runs",
        name="nba_paint",
        exist_ok=True,
        verbose=False,
        workers=0,
        mosaic=0.0,   # Keep intact full broadcast perspective!
        degrees=3.0,
        translate=0.08,
        scale=0.25,
        fliplr=0.5,
    )

    best_pt = Path("models/_court_pose_runs/nba_paint/weights/best.pt")
    target_pt = Path("models/nba_court_pose.pt")
    shutil.copy2(best_pt, target_pt)
    # Clean up temporary dataset & run folder to keep workspace tidy
    shutil.rmtree(ds_root, ignore_errors=True)
    shutil.rmtree(Path("models/_court_pose_runs"), ignore_errors=True)
    print(f"\n[Done] 自動球場關鍵點模型訓練完成 -> {target_pt}")


if __name__ == "__main__":
    main()
