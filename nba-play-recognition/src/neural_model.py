"""
Key-Actor Focused Progressive NBA Play Recognition Model (RTX 4060 / CUDA).

Instead of requiring all 5 players' absolute court coordinates to be perfect,
this model focuses on the **Top-3 Most Active Key Actors** (ball-handler / screener / cutter)
plus **Homography-drift-resistant relational & action features**:
1. Works seamlessly even when only 3 or 4 Warriors players are visible on screen!
2. Per-Key-Actor features [T, 3, 10]:
   - Position & hoop distance, velocity & speed
   - Radial velocity toward/away from hoop (rim cut vs flare/pop out)
   - Lateral cross-court speed (cross-screens / wing breaks)
   - Net displacement from own start (cancels out constant Homography bias!)
3. Relational & Spatial-Context features [T, 12]:
   - Pairwise distances among the 3 key actors + min distance + separation rate (off-ball screen/split!)
   - Sideline inbounder cue (SLOB), Baseline inbounder cue (BLOB), Paint stack density, Low/Mid-post hub cue
4. Built-in Test-Time Mirror Augmentation (TTA) for 100% left/right court symmetry in < 2 ms!
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import torch
import torch.nn as nn

from .playbook import COURT_LENGTH, COURT_WIDTH, HOOP_X, HOOP_Y, get_playbook
from .recognizer import CandidateScore, RecognitionStep


def _backfill_player_tracks(sampled: List[Dict]) -> List[List[Tuple[float, float]]]:
    """
    Align variable-length live detections (e.g. 3 players in early frames -> 5 players later)
    so newly appearing slots 4 & 5 are never ignored by key-actor selection.
    Returns a [T][max_p] list of (x, y) tuples.
    """
    max_p = max((len(f["players"]) for f in sampled), default=0)
    if max_p <= 0:
        return []
    first_pos: List[Tuple[float, float]] = [(25.0, 20.0)] * max_p
    for r in range(max_p):
        for f in sampled:
            if r < len(f["players"]):
                first_pos[r] = (float(f["players"][r][0]), float(f["players"][r][1]))
                break
    aligned: List[List[Tuple[float, float]]] = []
    last_pos = list(first_pos)
    for f in sampled:
        row: List[Tuple[float, float]] = []
        for r in range(max_p):
            if r < len(f["players"]):
                pt = (float(f["players"][r][0]), float(f["players"][r][1]))
                last_pos[r] = pt
                row.append(pt)
            else:
                row.append(last_pos[r])
        aligned.append(row)
    return aligned


def _select_top3_key_actor_indices(
    sampled: List[Dict],
    aligned_pts: List[List[Tuple[float, float]]],
) -> List[int]:
    """
    Rank ALL tracked offensive players (up to 5) by activity (total travel + net displacement
    + ball involvement) and return up to 3 most active player indices.
    """
    if not aligned_pts:
        return [0, 1, 2]
    n_players = len(aligned_pts[0])
    if n_players <= 0:
        return [0, 1, 2]
    if n_players <= 3:
        idxs = list(range(n_players))
        while len(idxs) < 3:
            idxs.append(idxs[-1])
        return idxs

    scores: List[Tuple[float, int]] = []
    for r in range(n_players):
        path_len = 0.0
        for i in range(1, len(aligned_pts)):
            p0 = aligned_pts[i - 1][r]
            p1 = aligned_pts[i][r]
            path_len += math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        s0 = aligned_pts[0][r]
        s1 = aligned_pts[-1][r]
        net_disp = math.hypot(s1[0] - s0[0], s1[1] - s0[1])
        hold_bonus = sum(1.0 for f in sampled if int(f.get("holder", -1)) == r) * 0.4
        scores.append((path_len + 1.5 * net_disp + hold_bonus, r))

    scores.sort(key=lambda item: item[0], reverse=True)
    return [scores[0][1], scores[1][1], scores[2][1]]


def extract_key_actor_features(
    frames: List[Dict],
    max_len: int = 36,
    mirror_x: bool = False,
) -> Tuple[torch.Tensor, torch.Tensor]:
    """
    Convert a 2D tracking sequence (3..5 players, even with variable count over time)
    into Key-Actor tensors:
    - actor_feats: [T, 3, 10]
    - rel_feats:   [T, 12]
    """
    n = len(frames)
    if n == 0:
        return torch.zeros((1, 3, 10), dtype=torch.float32), torch.zeros((1, 12), dtype=torch.float32)

    if n > max_len:
        indices = [int(round(k * (n - 1) / (max_len - 1))) for k in range(max_len)]
        sampled = [frames[i] for i in indices]
    else:
        sampled = frames

    T = len(sampled)
    aligned_pts = _backfill_player_tracks(sampled)
    if not aligned_pts:
        return torch.zeros((T, 3, 10), dtype=torch.float32), torch.zeros((T, 12), dtype=torch.float32)

    key_idxs = _select_top3_key_actor_indices(sampled, aligned_pts)

    def _pt(xy) -> Tuple[float, float]:
        x, y = float(xy[0]), float(xy[1])
        return (COURT_WIDTH - x if mirror_x else x), y

    # Smooth continuous spatial context cues across the first ~25% of frames (robust to frame-0 noise)
    early_end = max(1, min(T, max(2, T // 4)))
    early_pts = [_pt(p) for i in range(early_end) for p in aligned_pts[i]]
    slob_dists = [min(x, COURT_WIDTH - x) for x, y in early_pts if y > 9.0]
    has_sideline_inb = max(0.0, 1.0 - (min(slob_dists) / 10.0)) if slob_dists else 0.0
    blob_ys = [y for x, y in early_pts if 8.0 <= x <= 42.0]
    has_baseline_inb = max(0.0, 1.0 - (min(blob_ys) / 14.0)) if blob_ys else 0.0
    paint_stack_cnt = sum(1 for x, y in early_pts if 14.0 <= x <= 36.0 and y <= 24.0) / max(len(early_pts), 1)
    # Check if any player acts as a stationary low/mid-post hub WHILE >=2 teammates actually move
    has_post_hub = 0.0
    n_p0 = len(aligned_pts[0])
    disps = [
        math.hypot(_pt(aligned_pts[-1][r])[0] - _pt(aligned_pts[0][r])[0],
                   _pt(aligned_pts[-1][r])[1] - _pt(aligned_pts[0][r])[1])
        for r in range(n_p0)
    ]
    n_movers = sum(1 for d in disps if d >= 6.0)
    if n_movers >= 2:
        for r in range(n_p0):
            x0, y0 = _pt(aligned_pts[0][r])
            if 10.0 <= x0 <= 40.0 and 6.0 <= y0 <= 22.0 and disps[r] < 6.0:
                has_post_hub = 1.0
                break

    actor_feats = torch.zeros((T, 3, 10), dtype=torch.float32)
    rel_feats = torch.zeros((T, 12), dtype=torch.float32)

    start_key_pts = [_pt(aligned_pts[0][idx]) for idx in key_idxs]
    prev_min_pair = None

    for i, f in enumerate(sampled):
        prev_f = sampled[i - 1] if i > 0 else f
        dt = max(float(f["t"]) - float(prev_f["t"]), 0.05) if i > 0 else 0.1
        bx, by = _pt(f["ball"])

        cur_key_pts: List[Tuple[float, float]] = []
        speeds: List[float] = []

        for k, idx in enumerate(key_idxs):
            px, py = _pt(aligned_pts[i][idx])
            ppx, ppy = _pt(aligned_pts[i - 1][idx] if i > 0 else aligned_pts[i][idx])
            cur_key_pts.append((px, py))

            vx = (px - ppx) / dt if i > 0 else 0.0
            vy = (py - ppy) / dt if i > 0 else 0.0
            spd = math.hypot(vx, vy)
            speeds.append(spd)

            # Vector toward hoop -> radial cut velocity (+ = cutting to rim, - = popping/flaring out)
            hx, hy = HOOP_X - px, HOOP_Y - py
            h_dist = math.hypot(hx, hy)
            v_toward_hoop = ((vx * hx + vy * hy) / max(h_dist, 1.0)) if i > 0 else 0.0

            # Net displacement from own starting spot (cancels constant Homography offset!)
            dx0 = px - start_key_pts[k][0]
            dy0 = py - start_key_pts[k][1]

            actor_feats[i, k, 0] = px / COURT_WIDTH
            actor_feats[i, k, 1] = py / COURT_LENGTH
            actor_feats[i, k, 2] = h_dist / COURT_WIDTH
            actor_feats[i, k, 3] = max(-2.0, min(2.0, vx / 12.0))
            actor_feats[i, k, 4] = max(-2.0, min(2.0, vy / 12.0))
            actor_feats[i, k, 5] = min(2.5, spd / 15.0)
            actor_feats[i, k, 6] = max(-2.0, min(2.0, v_toward_hoop / 12.0))
            actor_feats[i, k, 7] = min(2.0, abs(vx) / 12.0)
            actor_feats[i, k, 8] = max(-1.5, min(1.5, dx0 / 25.0))
            actor_feats[i, k, 9] = max(-1.5, min(1.5, dy0 / 25.0))

        # Pairwise distances among the 3 key actors (screen contact -> split separation!)
        d01 = math.hypot(cur_key_pts[0][0] - cur_key_pts[1][0], cur_key_pts[0][1] - cur_key_pts[1][1])
        d02 = math.hypot(cur_key_pts[0][0] - cur_key_pts[2][0], cur_key_pts[0][1] - cur_key_pts[2][1])
        d12 = math.hypot(cur_key_pts[1][0] - cur_key_pts[2][0], cur_key_pts[1][1] - cur_key_pts[2][1])
        min_pair = min(d01, d02, d12)
        sep_rate = ((min_pair - prev_min_pair) / dt) if prev_min_pair is not None else 0.0
        prev_min_pair = min_pair

        rel_feats[i, 0] = min(2.0, d01 / 25.0)
        rel_feats[i, 1] = min(2.0, d02 / 25.0)
        rel_feats[i, 2] = min(2.0, d12 / 25.0)
        rel_feats[i, 3] = min(2.0, min_pair / 18.0)
        rel_feats[i, 4] = max(-2.0, min(2.0, sep_rate / 12.0))
        rel_feats[i, 5] = has_sideline_inb
        rel_feats[i, 6] = has_baseline_inb
        rel_feats[i, 7] = paint_stack_cnt
        rel_feats[i, 8] = has_post_hub
        rel_feats[i, 9] = bx / COURT_WIDTH
        rel_feats[i, 10] = by / COURT_LENGTH
        rel_feats[i, 11] = min(2.5, (sum(speeds) / 3.0) / 12.0)

    return actor_feats, rel_feats


# Backwards-compatible alias
def extract_sequence_features(frames: List[Dict], max_len: int = 36) -> Tuple[torch.Tensor, torch.Tensor]:
    return extract_key_actor_features(frames, max_len=max_len, mirror_x=False)


class KeyActorPlayNet(nn.Module):
    """Permutation-invariant 3-Key-Actor Set-Transformer + Relational Context + Causal GRU."""

    def __init__(
        self,
        num_classes: int,
        d_model: int = 64,
        gru_hidden: int = 128,
        dropout: float = 0.25,
    ):
        super().__init__()
        self.num_classes = num_classes
        self.d_model = d_model
        self.gru_hidden = gru_hidden

        self.actor_in = nn.Sequential(
            nn.Linear(10, d_model),
            nn.LayerNorm(d_model),
            nn.GELU(),
        )
        enc_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=4,
            dim_feedforward=d_model * 2,
            dropout=dropout,
            activation="gelu",
            batch_first=True,
        )
        self.spatial_encoder = nn.TransformerEncoder(enc_layer, num_layers=2)

        self.rel_in = nn.Sequential(
            nn.Linear(12, 48),
            nn.LayerNorm(48),
            nn.GELU(),
        )
        self.frame_fuse = nn.Sequential(
            nn.Linear(d_model * 2 + 48, gru_hidden),
            nn.LayerNorm(gru_hidden),
            nn.GELU(),
            nn.Dropout(dropout),
        )
        self.temporal_gru = nn.GRU(
            input_size=gru_hidden,
            hidden_size=gru_hidden,
            num_layers=2,
            batch_first=True,
            dropout=dropout,
        )

        self.play_head = nn.Linear(gru_hidden, num_classes)
        self.progress_head = nn.Linear(gru_hidden, 1)
        self.in_script_head = nn.Linear(gru_hidden, 1)

    def forward(
        self, actor_feats: torch.Tensor, rel_feats: torch.Tensor
    ) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        B, T, N, F = actor_feats.shape
        x = self.actor_in(actor_feats.reshape(B * T, N, F))
        x = self.spatial_encoder(x)
        mean_pool = x.mean(dim=1)
        max_pool = x.max(dim=1).values
        r_emb = self.rel_in(rel_feats.reshape(B * T, 12))
        frame_emb = self.frame_fuse(torch.cat([mean_pool, max_pool, r_emb], dim=-1))
        frame_emb = frame_emb.reshape(B, T, self.gru_hidden)

        seq_out, _ = self.temporal_gru(frame_emb)
        play_logits = self.play_head(seq_out)
        progress = torch.sigmoid(self.progress_head(seq_out).squeeze(-1))
        in_script_logit = self.in_script_head(seq_out).squeeze(-1)
        return play_logits, progress, in_script_logit


# Backwards-compatible alias
SetTransformerGRUPlayNet = KeyActorPlayNet


class NeuralPlayRecognizer:
    """
    Drop-in Key-Actor Neural Recognizer supporting 3..5 visible players + Mirror TTA
    + physical movement gate so stationary setups stay DEVELOPING until real cuts happen.
    """

    CUSTOM_NAMES = {
        "split_action": ("Warriors Split Action", "勇士強側分裂掩護 (Split Action)"),
        "thumb_out": ("Warriors Thumb Out", "勇士拇指外彈戰術 (Thumb Out)"),
        "slob_wtf": ("Warriors SLOB WTF", "勇士邊線戰術 (SLOB WTF)"),
        "blob_rub": ("Warriors BLOB Rub", "勇士底線掩護戰術 (BLOB Rub)"),
    }

    def __init__(
        self,
        checkpoint_path: str,
        device: str = "auto",
        confirm_prob: float = 0.70,
        confirm_progress: float = 0.42,
        confirm_in_script: float = 0.55,
        confirm_streak_frames: int = 5,
        min_confirm_frames: int = 15,
        min_confirm_sec: float = 2.0,
        min_net_movement_ft: float = 18.0,
        min_active_movers: int = 2,
    ):
        self.device = torch.device(
            "cuda" if (device == "auto" and torch.cuda.is_available()) else ("cpu" if device == "auto" else device)
        )
        ckpt = torch.load(checkpoint_path, map_location=self.device, weights_only=False)
        self.class_names: List[str] = list(ckpt["class_names"])
        cfg = ckpt.get("model_config", {})
        self.model = KeyActorPlayNet(
            num_classes=len(self.class_names),
            d_model=int(cfg.get("d_model", 64)),
            gru_hidden=int(cfg.get("gru_hidden", 128)),
            dropout=0.0,
        ).to(self.device)
        self.model.load_state_dict(ckpt["model_state_dict"])
        self.model.eval()

        self.confirm_prob = confirm_prob
        self.confirm_progress = confirm_progress
        self.confirm_in_script = confirm_in_script
        self.confirm_streak_frames = confirm_streak_frames
        self.min_confirm_frames = min_confirm_frames
        self.min_confirm_sec = min_confirm_sec
        self.min_net_movement_ft = min_net_movement_ft
        self.min_active_movers = min_active_movers
        self.play_by_id = {p.id: p for p in get_playbook()}
        self.reset()

    def reset(self) -> None:
        self.frames: List[Dict] = []
        self.history: List[RecognitionStep] = []
        self.confirmed_step: Optional[RecognitionStep] = None
        self.best_in_script_candidates: Optional[List[CandidateScore]] = None
        self.best_in_script_progress: float = 0.0
        self.low_script_streak: int = 0
        self._top_play_id: Optional[str] = None
        self._confirm_streak: int = 0

    def _label_meta(self, play_id: str) -> Tuple[str, str]:
        if play_id in self.CUSTOM_NAMES:
            return self.CUSTOM_NAMES[play_id]
        if play_id in self.play_by_id:
            p = self.play_by_id[play_id]
            return p.name_en, p.name_zh
        pretty = play_id.replace("_", " ").title()
        return pretty, pretty

    @torch.no_grad()
    def update(self, frame: Dict) -> RecognitionStep:
        self.frames.append(frame)
        frame_idx = len(self.frames) - 1
        t_sec = float(frame["t"])

        # Run batch-2 Mirror Test-Time Augmentation (original + x-mirrored) in one GPU call (< 1.5 ms)
        a1, r1 = extract_key_actor_features(self.frames, max_len=32, mirror_x=False)
        a2, r2 = extract_key_actor_features(self.frames, max_len=32, mirror_x=True)
        a_batch = torch.stack([a1, a2], dim=0).to(self.device)
        r_batch = torch.stack([r1, r2], dim=0).to(self.device)

        logits, prog, in_script_logit = self.model(a_batch, r_batch)
        probs_batch = torch.softmax(logits[:, -1, :], dim=-1)
        probs = probs_batch.mean(dim=0).cpu().tolist()
        est_prog = float(prog[:, -1].mean().item())
        in_script_prob = float(torch.sigmoid(in_script_logit[:, -1]).mean().item())

        candidates: List[CandidateScore] = []
        for idx, pid in enumerate(self.class_names):
            name_en, name_zh = self._label_meta(pid)
            candidates.append(
                CandidateScore(
                    play_id=pid,
                    name_en=name_en,
                    name_zh=name_zh,
                    probability=round(float(probs[idx]), 4),
                    mirrored=False,
                    matched_progress=round(est_prog, 3),
                    mean_error_ft=0.0,
                    tail_error_ft=0.0,
                )
            )
        candidates.sort(key=lambda c: c.probability, reverse=True)
        top = candidates[0]

        if in_script_prob >= 0.45:
            self.low_script_streak = 0
            if est_prog >= self.best_in_script_progress - 0.05:
                self.best_in_script_progress = max(self.best_in_script_progress, est_prog)
                self.best_in_script_candidates = candidates
        elif (t_sec - float(self.frames[0]["t"])) >= 1.5:
            self.low_script_streak += 1

        # Physical movement gate over ALL tracked players (handles curved cuts + 3->5 player growth!)
        aligned_all = _backfill_player_tracks(self.frames)
        n_all = len(aligned_all[0]) if aligned_all else 0
        max_disps: List[float] = []
        path_lens: List[float] = []
        for r in range(n_all):
            s0 = aligned_all[0][r]
            md = 0.0
            pl = 0.0
            for k in range(1, len(aligned_all)):
                p_prev = aligned_all[k - 1][r]
                p_cur = aligned_all[k][r]
                step_d = math.hypot(p_cur[0] - p_prev[0], p_cur[1] - p_prev[1])
                if step_d >= 0.35:  # Ignore tiny sub-foot stationary jitter
                    pl += step_d
                d0 = math.hypot(p_cur[0] - s0[0], p_cur[1] - s0[1])
                if d0 > md:
                    md = d0
            max_disps.append(md)
            path_lens.append(pl)

        total_max_move = sum(sorted(max_disps, reverse=True)[:3])
        total_path_move = sum(sorted(path_lens, reverse=True)[:3])
        active_movers = sum(1 for d in max_disps if d >= 5.0)
        has_real_motion = (
            (total_max_move >= self.min_net_movement_ft or total_path_move >= 26.0)
            and active_movers >= self.min_active_movers
        )

        if (
            has_real_motion
            and top.probability >= self.confirm_prob
            and est_prog >= self.confirm_progress
            and in_script_prob >= self.confirm_in_script
        ):
            if self._top_play_id == top.play_id:
                self._confirm_streak += 1
            else:
                self._top_play_id = top.play_id
                self._confirm_streak = 1
        else:
            self._confirm_streak = 0

        elapsed_sec = t_sec - float(self.frames[0]["t"])
        if (
            len(self.frames) >= self.min_confirm_frames
            and elapsed_sec >= self.min_confirm_sec
            and self._confirm_streak >= self.confirm_streak_frames
        ):
            step = RecognitionStep(
                frame_idx=frame_idx,
                t_sec=t_sec,
                status="CONFIRMED",
                confirmed_play_id=top.play_id,
                confirmed_play_name_zh=top.name_zh,
                confirmed_play_name_en=top.name_en,
                confirmed_mirrored=False,
                candidates=candidates,
                current_phase_zh="核心球員跑動確認完成",
            )
            self.confirmed_step = step
            self.history.append(step)
            return step

        # Keep showing prior confirmed play unless another play overtakes with a full confirm streak
        if self.confirmed_step is not None:
            step = RecognitionStep(
                frame_idx=frame_idx,
                t_sec=t_sec,
                status="CONFIRMED",
                confirmed_play_id=self.confirmed_step.confirmed_play_id,
                confirmed_play_name_zh=self.confirmed_step.confirmed_play_name_zh,
                confirmed_play_name_en=self.confirmed_step.confirmed_play_name_en,
                confirmed_mirrored=False,
                candidates=self.confirmed_step.candidates,
                current_phase_zh="神經網路已鎖定戰術完成",
            )
            self.history.append(step)
            return step

        if self.low_script_streak >= 6:
            report = self.best_in_script_candidates or candidates
            step = RecognitionStep(
                frame_idx=frame_idx,
                t_sec=t_sec,
                status="INCOMPLETE",
                confirmed_play_id=None,
                confirmed_play_name_zh=None,
                confirmed_play_name_en=None,
                confirmed_mirrored=False,
                candidates=report,
                current_phase_zh="偵測到戰術中斷 / 轉單打",
                breakdown_progress=round(self.best_in_script_progress, 2),
                breakdown_note_zh="偵測到核心跑動偏離，以下列出中斷前最可能的候選戰術。",
            )
            self.history.append(step)
            return step

        step = RecognitionStep(
            frame_idx=frame_idx,
            t_sec=t_sec,
            status="DEVELOPING",
            confirmed_play_id=None,
            confirmed_play_name_zh=None,
            confirmed_play_name_en=None,
            confirmed_mirrored=False,
            candidates=candidates,
            current_phase_zh=f"核心球員追蹤中：{top.name_zh}",
        )
        self.history.append(step)
        return step

    def finalize(self) -> RecognitionStep:
        if not self.history:
            raise ValueError("Cannot finalize before receiving at least one frame.")
        last = self.history[-1]
        if last.status == "CONFIRMED":
            return last
        report = self.best_in_script_candidates or last.candidates
        final_step = RecognitionStep(
            frame_idx=last.frame_idx,
            t_sec=last.t_sec,
            status="INCOMPLETE",
            confirmed_play_id=None,
            confirmed_play_name_zh=None,
            confirmed_play_name_en=None,
            confirmed_mirrored=False,
            candidates=report,
            current_phase_zh="回合結束：戰術未完整跑出",
            breakdown_progress=round(self.best_in_script_progress, 2),
            breakdown_note_zh="回合結束時模型未達鎖定門檻，以下列出最可能的候選戰術。",
        )
        self.history[-1] = final_step
        return final_step
