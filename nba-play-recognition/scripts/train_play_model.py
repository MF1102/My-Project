"""
Train Your Own Warriors Progressive Play Recognition Model on RTX 4060 (PyTorch CUDA).

Combines:
1. Your real extracted broadcast clips in `train/<play_label>/*.json`
   (created via `scripts/extract_clip_tracks.py`), oversampled with domain augmentation.
2. Optional synthetic Warriors pretraining episodes from `src/dataset.py` (enabled by default
   so you can start training immediately even with just 1-5 real clips, and expand play by play).

Usage:
    # Train with synthetic baseline + all your real clips in train/
    python scripts/train_play_model.py --epochs 45

    # Pure real-clip training once you have collected clips for 2+ plays
    python scripts/train_play_model.py --no-synthetic --epochs 60

Output:
    models/warriors_play_net.pt  (load into live_screen_watcher.py via --play-model models/warriors_play_net.pt)
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.dataset import generate_benchmark_dataset
from src.neural_model import SetTransformerGRUPlayNet, extract_sequence_features
from src.playbook import COURT_LENGTH, COURT_WIDTH, get_playbook


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def augment_frames(
    frames: List[Dict],
    rng: random.Random,
    mirror_prob: float = 0.5,
    jitter_ft: float = 0.65,
    drift_ft: float = 3.0,
) -> List[Dict]:
    """
    Basketball-valid augmentations for Key-Actor training:
    - Left/right mirror, player shuffle, generous Homography drift (+/- 3 ft), jitter, speed warp
    - Randomly drops 1-2 players 35% of the time so the model handles 3, 4, or 5 visible players!
    """
    if not frames:
        return frames

    # Moderate prefix/window crop (55%..100%) so early setup noise never blurs classes together
    if len(frames) >= 24:
        r_crop = rng.random()
        if r_crop < 0.40:
            end_k = rng.randint(max(20, int(len(frames) * 0.55)), len(frames))
            crop_s = rng.randint(0, max(0, int((end_k - 20) * 0.15))) if rng.random() < 0.35 else 0
            t_shift = float(frames[crop_s]["t"])
            frames = [
                {"t": max(0.0, float(f["t"]) - t_shift), "players": f["players"], "ball": f["ball"], "holder": f.get("holder", 0)}
                for f in frames[crop_s:end_k]
            ]
        elif r_crop < 0.60:
            crop_s = rng.randint(0, max(1, int(len(frames) * 0.14)))
            t_shift = float(frames[crop_s]["t"])
            frames = [
                {"t": max(0.0, float(f["t"]) - t_shift), "players": f["players"], "ball": f["ball"], "holder": f.get("holder", 0)}
                for f in frames[crop_s:]
            ]

    # Backfill variable-length live tracks (3->5 players) so slots 4 & 5 are never discarded
    max_p = max(len(f["players"]) for f in frames)
    if max_p <= 0:
        return frames
    first_pos = [(25.0, 20.0)] * max_p
    for r in range(max_p):
        for f in frames:
            if r < len(f["players"]):
                first_pos[r] = (float(f["players"][r][0]), float(f["players"][r][1]))
                break
    aligned_rows = []
    last_pos = list(first_pos)
    for f in frames:
        row = []
        for r in range(max_p):
            if r < len(f["players"]):
                pt = (float(f["players"][r][0]), float(f["players"][r][1]))
                last_pos[r] = pt
                row.append(pt)
            else:
                row.append(last_pos[r])
        aligned_rows.append(row)

    do_mirror = rng.random() < mirror_prob
    n_p = max_p
    perm = list(range(n_p))
    rng.shuffle(perm)
    # Simulate 1-2 corner players missing/occluded in live broadcast
    keep_n = n_p
    if n_p >= 5 and rng.random() < 0.35:
        keep_n = rng.choice([3, 4])
    kept_perm = perm[:keep_n]
    old_to_new = {old_i: new_i for new_i, old_i in enumerate(kept_perm)}

    drift_x = rng.uniform(-drift_ft, drift_ft)
    drift_y = rng.uniform(-drift_ft, drift_ft)
    speed = rng.uniform(0.80, 1.25)

    out: List[Dict] = []
    for f, old_p in zip(frames, aligned_rows):
        new_p = []
        for old_i in kept_perm:
            px, py = float(old_p[old_i][0]), float(old_p[old_i][1])
            if do_mirror:
                px = COURT_WIDTH - px
            px = _clamp(px + drift_x + rng.gauss(0, jitter_ft), 0.5, COURT_WIDTH - 0.5)
            py = _clamp(py + drift_y + rng.gauss(0, jitter_ft), 0.5, COURT_LENGTH - 0.5)
            new_p.append((px, py))

        bx, by = float(f["ball"][0]), float(f["ball"][1])
        if do_mirror:
            bx = COURT_WIDTH - bx
        bx = _clamp(bx + drift_x + rng.gauss(0, jitter_ft), 0.5, COURT_WIDTH - 0.5)
        by = _clamp(by + drift_y + rng.gauss(0, jitter_ft), 0.5, COURT_LENGTH - 0.5)

        old_h = int(f.get("holder", 0))
        new_h = old_to_new.get(old_h, 0)
        out.append(
            {
                "t": float(f["t"]) * speed,
                "players": new_p,
                "ball": (bx, by),
                "holder": new_h,
            }
        )
    return out


def resample_fixed_length(frames: List[Dict], seq_len: int) -> List[Dict]:
    n = len(frames)
    if n == seq_len:
        return frames
    if n == 0:
        return []
    indices = [int(round(k * (n - 1) / max(seq_len - 1, 1))) for k in range(seq_len)]
    return [frames[i] for i in indices]


class PlayTrajectoryDataset(Dataset):
    """Dataset of fixed-length 2D half-court play trajectories with progressive per-step labels."""

    def __init__(
        self,
        samples: List[Dict],
        class_to_idx: Dict[str, int],
        seq_len: int = 28,
        augment: bool = True,
        seed: int = 42,
    ):
        self.samples = samples
        self.class_to_idx = class_to_idx
        self.seq_len = seq_len
        self.augment = augment
        self.rng = random.Random(seed)

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int):
        item = self.samples[idx]
        frames = item["frames"]
        if self.augment:
            frames = augment_frames(frames, self.rng)
        frames = resample_fixed_length(frames, self.seq_len)

        p_feats, b_feats = extract_sequence_features(frames, max_len=self.seq_len)
        label = self.class_to_idx[item["label"]]
        completed = bool(item.get("completed", True))
        abort_at = float(item.get("abort_at", 1.0)) if not completed else 1.0

        T = p_feats.shape[0]
        prog_target = torch.linspace(0.0, 1.0 if completed else min(0.85, abort_at), T)
        in_script_target = torch.ones(T, dtype=torch.float32)
        if not completed:
            cut_idx = max(2, int(T * abort_at))
            in_script_target[cut_idx:] = 0.0

        return p_feats, b_feats, torch.tensor(label, dtype=torch.long), prog_target, in_script_target


LABEL_ALIASES = {
    "split_action": "gsw_split",
    "split action": "gsw_split",
    "aplit action": "gsw_split",
    "split_slip": "gsw_split_slip",
    "elbow_zoom": "gsw_elbow_zoom",
    "elevator": "gsw_elevator",
    "elevator_doors": "gsw_elevator",
    "floppy": "gsw_floppy",
    "floppy_stagger": "gsw_floppy",
    "short_roll": "gsw_short_roll",
    "horns_flare": "gsw_horns_flare",
    "hammer": "gsw_hammer",
}


def load_real_clips(real_dir: Path, normalize_aliases: bool = True) -> List[Dict]:
    samples: List[Dict] = []
    if not real_dir.exists():
        return samples
    for json_path in sorted(real_dir.rglob("*.json")):
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            frames = data.get("frames", [])
            raw_label = str(data.get("label") or json_path.parent.name).strip()
            label = LABEL_ALIASES.get(raw_label.lower(), raw_label) if normalize_aliases else raw_label
            if len(frames) >= 6:
                is_fb = bool(data.get("is_feedback", False)) or json_path.name.startswith("feedback_")
                samples.append(
                    {
                        "label": label,
                        "completed": bool(data.get("completed", True)),
                        "abort_at": 0.55 if not bool(data.get("completed", True)) else 1.0,
                        "frames": frames,
                        "is_real": True,
                        "is_feedback": is_fb,
                        "source": str(json_path),
                    }
                )
        except Exception as exc:
            print(f"[Warn] Skipping invalid clip {json_path}: {exc}")
    return samples


def main() -> None:
    parser = argparse.ArgumentParser(description="Train Warriors Progressive Play Net on RTX 4060")
    parser.add_argument("--real-dir", default="train", help="Root training folder containing <play>/*.json (default: train)")
    parser.add_argument("--no-synthetic", action="store_true", help="Train ONLY on real clips (requires >=2 classes)")
    parser.add_argument("--synthetic-per-play", type=int, default=45, help="Synthetic complete episodes per play")
    parser.add_argument("--real-oversample", type=int, default=14, help="Oversampling factor for real broadcast clips")
    parser.add_argument("--seq-len", type=int, default=28, help="Resampled sequence length per possession")
    parser.add_argument("--epochs", type=int, default=45, help="Training epochs")
    parser.add_argument("--batch-size", type=int, default=64, help="Mini-batch size")
    parser.add_argument("--lr", type=float, default=1.5e-3, help="Peak learning rate")
    parser.add_argument("--out", default="models/warriors_play_net.pt", help="Output model checkpoint path")
    parser.add_argument("--seed", type=int, default=2026, help="Random seed")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    torch.manual_seed(args.seed)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    print(f"[Train] Device: {gpu_name}")

    real_samples = load_real_clips(Path(args.real_dir), normalize_aliases=not args.no_synthetic)
    print(f"[Data] Real broadcast clips loaded from '{args.real_dir}': {len(real_samples)}")

    syn_samples: List[Dict] = []
    if not args.no_synthetic:
        episodes = generate_benchmark_dataset(
            complete_per_play=args.synthetic_per_play,
            aborted_per_play=max(10, args.synthetic_per_play // 3),
            seed=args.seed,
            noise_ft=1.05,
        )
        for ep in episodes:
            syn_samples.append(
                {
                    "label": ep.ground_truth_play,
                    "completed": ep.completed,
                    "abort_at": ep.abort_progress if ep.abort_progress is not None else 1.0,
                    "frames": ep.frames,
                    "is_real": False,
                }
            )
        print(f"[Data] Synthetic Warriors episodes generated: {len(syn_samples)}")

    from src.custom_diagrams import get_custom_diagrams
    from src.dataset import generate_episode

    custom_diags = get_custom_diagrams()
    all_labels = sorted({s["label"] for s in (real_samples + syn_samples)} | set(custom_diags.keys()))
    if len(all_labels) < 2:
        print(f"[Error] 至少需要 2 種以上戰術類別才能訓練分類模型（目前只有 {all_labels}）。")
        print("建議：先不要加 --no-synthetic（讓合成戰術當基礎對照組），或再收集另一種戰術的真實影片。")
        sys.exit(1)

    class_to_idx = {name: i for i, name in enumerate(all_labels)}
    print(f"[Classes] {len(all_labels)} classes: {all_labels}")

    # Split synthetic & real into train/val cleanly
    train_samples: List[Dict] = []
    val_samples: List[Dict] = []

    rng.shuffle(syn_samples)
    if syn_samples:
        n_val_syn = max(16, int(len(syn_samples) * 0.18))
        val_samples.extend(syn_samples[:n_val_syn])
        train_samples.extend(syn_samples[n_val_syn:])

    # Stratified class-balanced split & oversampling across all real clips + official diagrams
    by_label: Dict[str, List[Dict]] = {lbl: [] for lbl in all_labels}
    for s in real_samples:
        by_label[s["label"]].append(s)

    target_per_class = max(140, args.real_oversample * 7)
    for lbl in all_labels:
        items = by_label[lbl]
        # Keep user-corrected [1-4] feedback clips strictly in training with 3x hard-example weight!
        fb_items = [s for s in items if s.get("is_feedback", False)]
        norm_items = [s for s in items if not s.get("is_feedback", False)]
        rng.shuffle(norm_items)
        if len(norm_items) >= 8:
            n_val = max(2, int(round(len(norm_items) * 0.15)))
            val_samples.extend(norm_items[:n_val])
            tr_items = norm_items[n_val:]
        elif len(norm_items) >= 4:
            val_samples.append(norm_items[0])
            tr_items = norm_items[1:]
        elif len(norm_items) >= 1:
            val_samples.append(norm_items[0])
            tr_items = norm_items
        else:
            tr_items = []
        if fb_items:
            tr_items = tr_items + fb_items * 3
            print(f"  [Feedback Boost] {lbl}: {len(fb_items)} user-corrected clip(s) weighted 3x in training")

        diag_items: List[Dict] = []
        if lbl in custom_diags:
            tmpl = custom_diags[lbl]
            n_diag = target_per_class if not tr_items else 35
            for k in range(n_diag):
                ep = generate_episode(tmpl, f"diag_{lbl}_{k}", completed=True, mirrored=(k % 2 == 1), noise_ft=1.35, rng=rng)
                diag_items.append({
                    "label": lbl,
                    "completed": True,
                    "abort_at": 1.0,
                    "frames": ep.frames,
                    "is_real": False,
                })
            if not tr_items:
                val_samples.extend(diag_items[:4])
                diag_items = diag_items[4:]

        if tr_items:
            for i in range(target_per_class):
                train_samples.append(tr_items[i % len(tr_items)])
        train_samples.extend(diag_items)

    print(f"[Split] Train samples: {len(train_samples)} (class-balanced + official diagrams) | Val samples: {len(val_samples)}")

    train_ds = PlayTrajectoryDataset(train_samples, class_to_idx, seq_len=args.seq_len, augment=True, seed=args.seed)
    val_ds = PlayTrajectoryDataset(val_samples, class_to_idx, seq_len=args.seq_len, augment=False, seed=args.seed + 1)

    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, drop_last=False)
    val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False)

    model = SetTransformerGRUPlayNet(
        num_classes=len(all_labels),
        d_model=64,
        gru_hidden=128,
        dropout=0.28,
    ).to(device)
    num_params = sum(p.numel() for p in model.parameters())
    print(f"[Model] SetTransformerGRUPlayNet ({num_params:,} params)")

    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=5e-3)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs)
    ce_loss_fn = nn.CrossEntropyLoss(reduction="none", label_smoothing=0.12)
    prog_loss_fn = nn.SmoothL1Loss()
    bce_loss_fn = nn.BCEWithLogitsLoss()

    # Step weights: emphasize mid-to-late frames while still teaching early progressive recognition
    step_weights = torch.linspace(0.35, 1.4, args.seq_len, device=device)

    best_val_acc = -1.0
    best_loss = float("inf")
    best_state = None
    t0 = time.perf_counter()

    for epoch in range(1, args.epochs + 1):
        model.train()
        total_loss = 0.0
        n_batches = 0

        for p_f, b_f, labels, prog_t, script_t in train_loader:
            p_f = p_f.to(device)
            b_f = b_f.to(device)
            labels = labels.to(device)
            prog_t = prog_t.to(device)
            script_t = script_t.to(device)

            logits, prog_pred, script_logit = model(p_f, b_f)
            B, T, C = logits.shape
            labels_exp = labels.unsqueeze(1).expand(B, T)
            ce_per_step = ce_loss_fn(logits.reshape(B * T, C), labels_exp.reshape(B * T)).reshape(B, T)
            cls_loss = (ce_per_step * step_weights.unsqueeze(0)).mean()
            prog_loss = prog_loss_fn(prog_pred, prog_t)
            script_loss = bce_loss_fn(script_logit, script_t)
            loss = cls_loss + 0.5 * prog_loss + 0.4 * script_loss

            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()

            total_loss += float(loss.item())
            n_batches += 1

        scheduler.step()

        # Validation on final-frame + mid-play (50%) accuracy
        model.eval()
        correct_top1 = 0
        correct_top3 = 0
        correct_mid = 0
        total_val = 0
        with torch.no_grad():
            for p_f, b_f, labels, _, _ in val_loader:
                p_f = p_f.to(device)
                b_f = b_f.to(device)
                labels = labels.to(device)
                logits, _, _ = model(p_f, b_f)
                final_logits = logits[:, -1, :]
                mid_logits = logits[:, logits.shape[1] // 2, :]

                top1 = final_logits.argmax(dim=-1)
                mid_top1 = mid_logits.argmax(dim=-1)
                k = min(3, logits.shape[-1])
                top3 = final_logits.topk(k, dim=-1).indices

                correct_top1 += int((top1 == labels).sum().item())
                correct_mid += int((mid_top1 == labels).sum().item())
                correct_top3 += int((top3 == labels.unsqueeze(1)).any(dim=1).sum().item())
                total_val += int(labels.size(0))

        val_acc = correct_top1 / max(total_val, 1)
        val_top3 = correct_top3 / max(total_val, 1)
        val_mid = correct_mid / max(total_val, 1)
        epoch_loss = total_loss / max(n_batches, 1)

        # When val set is tiny (< 12 clips), avoid saving an underfitted early epoch by random luck
        if total_val >= 12:
            if val_acc >= best_val_acc:
                best_val_acc = val_acc
                best_state = {k: v.detach().cpu() for k, v in model.state_dict().items()}
        else:
            if epoch >= max(10, args.epochs // 2) and epoch_loss <= best_loss:
                best_loss = epoch_loss
                best_val_acc = max(best_val_acc, val_acc)
                best_state = {k: v.detach().cpu() for k, v in model.state_dict().items()}

        if epoch == 1 or epoch % 5 == 0 or epoch == args.epochs:
            print(
                f"Epoch {epoch:02d}/{args.epochs} | loss={total_loss / max(n_batches, 1):.4f} | "
                f"val@50%={val_mid * 100:.1f}% | val@100% Top-1={val_acc * 100:.1f}% | Top-3={val_top3 * 100:.1f}%"
            )

    elapsed = time.perf_counter() - t0
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "class_names": all_labels,
            "model_config": {"d_model": 64, "gru_hidden": 128},
            "model_state_dict": best_state or model.state_dict(),
            "best_val_top1": best_val_acc,
            "num_real_clips": len(real_samples),
        },
        out_path,
    )
    print(f"\n[Done] 訓練完成 ({elapsed:.1f}s)！最佳驗證準確率: {best_val_acc * 100:.1f}%")
    print(f"[Saved] 模型已儲存至: {out_path}")
    print("\n立即在直播／影片上使用你訓練好的模型：")
    print(f"  python scripts/live_screen_watcher.py --source warriors_clip.mp4 --jersey blue --play-model {out_path}")
    print(f"  python scripts/live_screen_watcher.py --source screen --monitor 1 --jersey blue --play-model {out_path}")


if __name__ == "__main__":
    main()
