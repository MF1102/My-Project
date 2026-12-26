"""
Benchmark evaluation for Progressive NBA Play Recognition.

Evaluates:
- Progressive Top-1 and Top-3 accuracy at 25%, 50%, 75%, 100% of completed plays
- Completed-play confirmation rate & classification accuracy
- Aborted-play rejection rate (flagged as INCOMPLETE) & Top-3 candidate recall
- Also exports a sample SportVU-compatible JSON dataset to data/sample_dataset.json
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.dataset import export_sportvu_json, generate_benchmark_dataset
from src.recognizer import ProgressivePlayRecognizer


def main() -> None:
    print("Generating synthetic NBA half-court tracking benchmark (160 complete + 80 aborted)...")
    episodes = generate_benchmark_dataset(
        complete_per_play=20,
        aborted_per_play=10,
        seed=2026,
        noise_ft=1.0,
    )

    os.makedirs("data", exist_ok=True)
    export_sportvu_json(episodes[:16], "data/sample_dataset.json")

    recognizer = ProgressivePlayRecognizer(role_invariant=True)

    checkpoints = [0.25, 0.50, 0.75, 1.00]
    top1_hits = {cp: 0 for cp in checkpoints}
    top3_hits = {cp: 0 for cp in checkpoints}

    complete_total = 0
    complete_confirmed = 0
    complete_correct_confirmed = 0
    complete_mirror_correct = 0

    aborted_total = 0
    aborted_correctly_incomplete = 0
    aborted_top1_recall = 0
    aborted_top3_recall = 0

    total_frames_eval = 0
    t0 = time.perf_counter()

    for ep in episodes:
        recognizer.reset()
        n = len(ep.frames)
        # Evaluate every 2nd frame to simulate ~6 Hz live tracker updates
        eval_indices = list(range(0, n, 2))
        if eval_indices[-1] != n - 1:
            eval_indices.append(n - 1)

        cp_results = {}
        for idx in eval_indices:
            step = recognizer.update(ep.frames[idx])
            total_frames_eval += 1
            frac = idx / max(n - 1, 1)
            for cp in checkpoints:
                if cp not in cp_results and frac >= cp - 1e-6:
                    cp_results[cp] = step

        final_step = recognizer.finalize()

        if ep.completed:
            complete_total += 1
            for cp in checkpoints:
                s = cp_results.get(cp, final_step)
                top3_ids = [c.play_id for c in s.candidates[:3]]
                if top3_ids[0] == ep.ground_truth_play:
                    top1_hits[cp] += 1
                if ep.ground_truth_play in top3_ids:
                    top3_hits[cp] += 1

            if final_step.status == "CONFIRMED":
                complete_confirmed += 1
                if final_step.confirmed_play_id == ep.ground_truth_play:
                    complete_correct_confirmed += 1
                    if final_step.confirmed_mirrored == ep.mirrored:
                        complete_mirror_correct += 1
        else:
            aborted_total += 1
            if final_step.status == "INCOMPLETE":
                aborted_correctly_incomplete += 1
            top3_ids = [c.play_id for c in final_step.candidates[:3]]
            if top3_ids[0] == ep.ground_truth_play:
                aborted_top1_recall += 1
            if ep.ground_truth_play in top3_ids:
                aborted_top3_recall += 1

    elapsed = time.perf_counter() - t0
    ms_per_step = (elapsed / max(total_frames_eval, 1)) * 1000.0

    print("\n================ BENCHMARK RESULTS ================")
    print(f"Total episodes: {len(episodes)} ({complete_total} complete, {aborted_total} aborted)")
    print(f"Avg streaming update latency: {ms_per_step:.2f} ms / update ({1000.0 / max(ms_per_step, 0.01):.1f} Hz)")
    print("\n--- Progressive Accuracy on Complete Plays ---")
    for cp in checkpoints:
        t1 = 100.0 * top1_hits[cp] / max(complete_total, 1)
        t3 = 100.0 * top3_hits[cp] / max(complete_total, 1)
        print(f"  At {int(cp * 100):3d}% progress: Top-1 = {t1:5.1f}% | Top-3 = {t3:5.1f}%")

    print("\n--- Play Completion & Lock-in ---")
    print(f"  Confirmed rate (complete plays):      {complete_confirmed}/{complete_total} ({100.0 * complete_confirmed / complete_total:.1f}%)")
    print(f"  Correctly confirmed play name:        {complete_correct_confirmed}/{complete_total} ({100.0 * complete_correct_confirmed / complete_total:.1f}%)")
    print(f"  Mirror orientation accuracy (L/R):    {complete_mirror_correct}/{max(complete_correct_confirmed, 1)} ({100.0 * complete_mirror_correct / max(complete_correct_confirmed, 1):.1f}%)")

    print("\n--- Aborted / Incomplete Play Handling ---")
    print(f"  Properly flagged INCOMPLETE:          {aborted_correctly_incomplete}/{aborted_total} ({100.0 * aborted_correctly_incomplete / aborted_total:.1f}%)")
    print(f"  Intended play in Top-1 candidates:    {aborted_top1_recall}/{aborted_total} ({100.0 * aborted_top1_recall / aborted_total:.1f}%)")
    print(f"  Intended play in Top-3 candidates:    {aborted_top3_recall}/{aborted_total} ({100.0 * aborted_top3_recall / aborted_total:.1f}%)")
    print("===================================================")


if __name__ == "__main__":
    main()
