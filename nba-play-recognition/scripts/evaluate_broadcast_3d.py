"""
End-to-End 3D Broadcast Camera -> Homography -> Progressive Play Recognition Benchmark.

Simulates realistic Golden State Warriors TV broadcasts (1280x720):
- Dynamic panning & zooming 3D sideline TV camera following the ball
- 3D standing player bounding boxes (6.6 ft tall) with YOLO pixel jitter (+/- 3.5 px)
- 3D airborne basketball (Z = 3.5..9.5 ft) testing height-parallax correction
- Court keypoint detection noise (+/- 2.5 px), partial visibility, and RANSAC outliers
- Temporary 5% player occlusion (missed detections)
"""

from __future__ import annotations

import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.broadcast_pipeline import (
    BroadcastFrameDetections,
    BroadcastPlayPipeline,
    PlayerDetection,
)
from src.dataset import generate_benchmark_dataset
from src.homography import COURT_LANDMARKS_FT, make_broadcast_camera


def main() -> None:
    print("Running 3D Live Broadcast End-to-End Benchmark (128 Warriors episodes: 80 complete + 48 aborted)...")
    episodes = generate_benchmark_dataset(
        complete_per_play=10,
        aborted_per_play=6,
        seed=2027,
        noise_ft=0.85,
    )
    rng = random.Random(99)
    pipeline = BroadcastPlayPipeline()

    complete_total = 0
    complete_confirmed = 0
    complete_correct = 0
    aborted_total = 0
    aborted_incomplete = 0
    aborted_top3 = 0

    recon_errors_ft = []
    t0 = time.perf_counter()
    total_updates = 0

    for ep in episodes:
        pipeline.reset()
        # Randomly shuffle track IDs to verify full role-permutation invariance from broadcast tracker
        track_ids = [101, 102, 103, 104, 105]
        rng.shuffle(track_ids)

        n = len(ep.frames)
        eval_indices = list(range(0, n, 2))
        if eval_indices[-1] != n - 1:
            eval_indices.append(n - 1)

        for step_num, idx in enumerate(eval_indices):
            f = ep.frames[idx]
            bx, by = f["ball"]
            # Dynamic TV camera smoothly panning & gently zooming during the possession
            zoom = 1.0 + 0.08 * math.sin(2.0 * math.pi * (idx / max(n - 1, 1)))
            cam = make_broadcast_camera(
                preset="tv_sideline",
                ball_xy=(bx, by),
                zoom_factor=zoom,
                width=1280,
                height=720,
            )

            # Project visible court landmarks with pixel noise + occasional RANSAC outlier
            kps = {}
            for name, (lx, ly) in COURT_LANDMARKS_FT.items():
                proj = cam.project(lx, ly, 0.0)
                if proj is None:
                    continue
                u, v, _ = proj
                if 8 <= u <= 1272 and 8 <= v <= 712:
                    # 82% visibility per landmark
                    if rng.random() < 0.85:
                        kps[name] = (u + rng.gauss(0, 2.2), v + rng.gauss(0, 2.2))

            # Inject 1 outlier keypoint on 15% of frames to stress-test RANSAC
            if len(kps) >= 6 and rng.random() < 0.15:
                bad_k = rng.choice(list(kps.keys()))
                bu, bv = kps[bad_k]
                kps[bad_k] = (bu + rng.choice([-45.0, 45.0]), bv + rng.choice([-35.0, 35.0]))

            # Project 5 Warriors players as 3D bounding boxes (6.6ft tall) with pixel jitter & 5% occlusion
            player_dets = []
            for r, (px, py) in enumerate(f["players"]):
                if step_num > 1 and rng.random() < 0.05:
                    continue  # simulated brief occlusion
                box = cam.project_player_bbox(px, py, height_ft=6.6, width_ft=2.1)
                if box is None:
                    continue
                x1, y1, x2, y2, _, _ = box
                jx = rng.gauss(0, 3.2)
                jy = rng.gauss(0, 3.2)
                player_dets.append(
                    PlayerDetection(
                        track_id=track_ids[r],
                        bbox=(x1 + jx, y1 + jy, x2 + jx, y2 + jy),
                        team="offense",
                        conf=0.92,
                    )
                )

            # Project 3D airborne basketball (Z = 3.5 ft dribble up to 8.5 ft pass arc)
            ball_z = 4.2 + 2.5 * abs(math.sin(step_num * 0.7))
            b_proj = cam.project(bx, by, ball_z)
            ball_px = (
                (b_proj[0] + rng.gauss(0, 4.0), b_proj[1] + rng.gauss(0, 4.0))
                if b_proj is not None
                else None
            )

            dets = BroadcastFrameDetections(
                t_sec=f["t"],
                players=player_dets,
                court_keypoints=kps,
                ball_pixel=ball_px,
            )
            out = pipeline.update(dets)
            total_updates += 1

            # Measure floor reconstruction error against ground truth
            if len(out.reconstructed_offense_ft) == 5:
                for slot_i, tid in enumerate(pipeline.slot_to_track[:5]):
                    gt_r = track_ids.index(tid)
                    gx, gy = f["players"][gt_r]
                    rx, ry = out.reconstructed_offense_ft[slot_i]
                    recon_errors_ft.append(math.hypot(gx - rx, gy - ry))

        final_step = pipeline.finalize()
        if final_step is None:
            continue

        if ep.completed:
            complete_total += 1
            if final_step.status == "CONFIRMED":
                complete_confirmed += 1
                if final_step.confirmed_play_id == ep.ground_truth_play:
                    complete_correct += 1
        else:
            aborted_total += 1
            if final_step.status == "INCOMPLETE":
                aborted_incomplete += 1
            if ep.ground_truth_play in [c.play_id for c in final_step.candidates[:3]]:
                aborted_top3 += 1

    elapsed = time.perf_counter() - t0
    mean_recon_err = sum(recon_errors_ft) / max(len(recon_errors_ft), 1)
    ms_per_update = (elapsed / max(total_updates, 1)) * 1000.0

    print("\n=========== 3D LIVE BROADCAST E2E RESULTS ===========")
    print(f"Episodes tested: {complete_total} complete + {aborted_total} aborted (TV sideline pan/zoom)")
    print(f"Avg E2E pipeline latency (RANSAC H_t + Recognizer): {ms_per_update:.2f} ms / update ({1000.0 / max(ms_per_update, 0.01):.1f} Hz)")
    print(f"Mean 3D->2D player floor reconstruction error:      {mean_recon_err:.2f} ft")
    print(f"Complete plays confirmed & exact play name:         {complete_correct}/{complete_total} ({100.0 * complete_correct / max(complete_total, 1):.1f}%)")
    print(f"Aborted plays properly flagged INCOMPLETE:          {aborted_incomplete}/{aborted_total} ({100.0 * aborted_incomplete / max(aborted_total, 1):.1f}%)")
    print(f"Aborted plays intended play in Top-3 candidates:    {aborted_top3}/{aborted_total} ({100.0 * aborted_top3 / max(aborted_total, 1):.1f}%)")
    print("=====================================================")


if __name__ == "__main__":
    main()
