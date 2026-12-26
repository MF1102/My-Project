"""
Real-Time Progressive NBA Play Recognition Engine.

Core Capabilities:
1. Frame-by-frame progressive recognition (updates play probabilities as players move).
2. Left/Right court mirror invariance (automatically detects standard vs mirrored execution).
3. Permutation-invariant 5-player role assignment (matches geometry regardless of player slot order).
4. Open-ended Prefix-DTW alignment (handles faster/slower execution speeds and tracks matched play progress).
5. Play Completion & Breakdown State Machine:
   - DEVELOPING: Play is unfolding; shows live probability distribution and triggered phases.
   - CONFIRMED: Play crossed progress & confidence thresholds with clean trajectory fit;
                locks play name & exposes full tactical movement diagram.
   - INCOMPLETE / ABORTED: Play stalled or diverged off-script before completion;
                lists Top-3 candidate plays based on pre-breakdown evidence and missing triggers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import permutations
import math
from typing import Dict, List, Optional, Tuple

from .playbook import (
    PlayTemplate,
    get_playbook,
    sample_play_frame,
)

ALL_PERMS_5: List[Tuple[int, ...]] = list(permutations(range(5)))


@dataclass
class CandidateScore:
    play_id: str
    name_en: str
    name_zh: str
    probability: float
    mirrored: bool
    matched_progress: float  # [0, 1] how much of template was matched
    mean_error_ft: float
    tail_error_ft: float
    triggered_actions: List[str] = field(default_factory=list)
    missing_actions: List[str] = field(default_factory=list)


@dataclass
class RecognitionStep:
    frame_idx: int
    t_sec: float
    status: str  # "DEVELOPING", "CONFIRMED", "INCOMPLETE"
    confirmed_play_id: Optional[str]
    confirmed_play_name_zh: Optional[str]
    confirmed_play_name_en: Optional[str]
    confirmed_mirrored: bool
    candidates: List[CandidateScore]  # sorted descending by probability
    current_phase_zh: str
    breakdown_progress: Optional[float] = None
    breakdown_note_zh: Optional[str] = None


class _CompiledTemplate:
    """Pre-sampled canonical template (standard or mirrored) for fast streaming alignment."""

    def __init__(self, play: PlayTemplate, mirrored: bool, num_steps: int = 26):
        self.play = play
        self.mirrored = mirrored
        self.num_steps = num_steps
        self.t_norms: List[float] = []
        self.players: List[List[Tuple[float, float]]] = []
        self.velocities: List[List[Tuple[float, float]]] = []
        self.balls: List[Tuple[float, float]] = []
        self.holders: List[int] = []

        for i in range(num_steps):
            tn = i / max(num_steps - 1, 1)
            p, b, h = sample_play_frame(play, tn, mirrored=mirrored)
            self.t_norms.append(tn)
            self.players.append(p)
            self.balls.append(b)
            self.holders.append(h)

        # Compute per-step unit-ish displacement vectors for directional sensitivity
        for i in range(num_steps):
            prev_i = max(0, i - 1)
            next_i = min(num_steps - 1, i + 1)
            vels: List[Tuple[float, float]] = []
            for r in range(5):
                vx = self.players[next_i][r][0] - self.players[prev_i][r][0]
                vy = self.players[next_i][r][1] - self.players[prev_i][r][1]
                vels.append((vx, vy))
            self.velocities.append(vels)


class ProgressivePlayRecognizer:
    """
    Stateful streaming recognizer for a single half-court possession.
    Call `reset()` before each new possession, feed frames via `update(frame)`,
    and call `finalize()` when the possession ends (shot / turnover / reset).
    """

    def __init__(
        self,
        playbook: Optional[List[PlayTemplate]] = None,
        template_steps: int = 20,
        temperature: float = 2.15,
        confirm_prob: float = 0.62,
        max_confirm_error_ft: float = 4.6,
        max_tail_error_ft: float = 5.4,
        breakdown_tail_error_ft: float = 6.2,
        role_invariant: bool = True,
    ):
        self.playbook = playbook if playbook is not None else get_playbook()
        self.play_by_id = {p.id: p for p in self.playbook}
        self.templates: List[_CompiledTemplate] = []
        for play in self.playbook:
            self.templates.append(_CompiledTemplate(play, mirrored=False, num_steps=template_steps))
            self.templates.append(_CompiledTemplate(play, mirrored=True, num_steps=template_steps))

        self.temperature = temperature
        self.confirm_prob = confirm_prob
        self.max_confirm_error_ft = max_confirm_error_ft
        self.max_tail_error_ft = max_tail_error_ft
        self.breakdown_tail_error_ft = breakdown_tail_error_ft
        self.role_invariant = role_invariant
        self.reset()

    def reset(self) -> None:
        self.frames: List[Dict] = []
        self.history: List[RecognitionStep] = []
        self.confirmed_step: Optional[RecognitionStep] = None
        # Snapshot of best in-script candidates before any breakdown/ISO divergence
        self.best_in_script_candidates: Optional[List[CandidateScore]] = None
        self.best_in_script_progress: float = 0.0
        self.divergence_streak: int = 0
        self.breakdown_detected_at: Optional[float] = None
        # Cache best role permutation per template once established
        self._perm_cache: Dict[Tuple[str, bool], Tuple[int, ...]] = {}

    @staticmethod
    def _dist(a: Tuple[float, float], b: Tuple[float, float]) -> float:
        dx = a[0] - b[0]
        dy = a[1] - b[1]
        return (dx * dx + dy * dy) ** 0.5

    def _find_best_perm(
        self, obs_players: List[Tuple[float, float]], obs_holder: int, tmpl: _CompiledTemplate
    ) -> Tuple[int, ...]:
        """Find best mapping from template role r -> observed player index perm[r]."""
        if not self.role_invariant:
            return (0, 1, 2, 3, 4)

        tmpl_p0 = tmpl.players[0]
        tmpl_h0 = tmpl.holders[0]
        best_perm = (0, 1, 2, 3, 4)
        best_cost = float("inf")
        for perm in ALL_PERMS_5:
            cost = 0.0
            for r in range(5):
                op = obs_players[perm[r]]
                tp = tmpl_p0[r]
                dx = op[0] - tp[0]
                dy = op[1] - tp[1]
                d = (dx * dx + dy * dy) ** 0.5
                cost += (1.6 * d) if r == tmpl_h0 else d
            if perm[tmpl_h0] != obs_holder:
                cost += 5.5
            if cost < best_cost:
                best_cost = cost
                best_perm = perm
        return best_perm

    def _score_template(
        self, sampled_frames: List[Dict], tmpl: _CompiledTemplate
    ) -> Tuple[float, float, float, float]:
        """
        Compute open-ended monotonic prefix alignment between observed frames and template.
        Returns: (total_score_cost, matched_progress, mean_pos_err_ft, tail_pos_err_ft)
        """
        n_obs = len(sampled_frames)
        n_tmpl = tmpl.num_steps
        key = (tmpl.play.id, tmpl.mirrored)

        if key not in self._perm_cache or n_obs <= 2:
            perm = self._find_best_perm(
                sampled_frames[0]["players"], sampled_frames[0]["holder"], tmpl
            )
            self._perm_cache[key] = perm
        else:
            perm = self._perm_cache[key]

        p0, p1, p2, p3, p4 = perm
        # Precompute observed velocities
        obs_vels: List[List[Tuple[float, float, float]]] = []
        for i in range(n_obs):
            prev_p = sampled_frames[i - 1 if i > 0 else 0]["players"]
            next_p = sampled_frames[i + 1 if i + 1 < n_obs else i]["players"]
            vels = []
            for idx in (p0, p1, p2, p3, p4):
                vx = next_p[idx][0] - prev_p[idx][0]
                vy = next_p[idx][1] - prev_p[idx][1]
                vels.append((vx, vy, (vx * vx + vy * vy) ** 0.5))
            obs_vels.append(vels)

        elapsed_t = sampled_frames[-1]["t"]
        nominal_prog = min(1.0, elapsed_t / max(tmpl.play.duration_sec, 1.0))
        max_j = min(n_tmpl - 1, max(3, int(math.ceil(nominal_prog * 1.55 * (n_tmpl - 1))) + 2))
        j_limit = max_j + 1

        INF = 1e9
        dp = [[INF] * j_limit for _ in range(n_obs)]
        back = [[-1] * j_limit for _ in range(n_obs)]
        pos_only_err = [[0.0] * j_limit for _ in range(n_obs)]

        t_players = tmpl.players
        t_balls = tmpl.balls
        t_holders = tmpl.holders
        t_vels = tmpl.velocities
        use_vel = n_obs >= 3

        for i in range(n_obs):
            sf = sampled_frames[i]
            obs_p = sf["players"]
            obx, oby = sf["ball"]
            obs_h = sf["holder"]
            ov_i = obs_vels[i]
            op_mapped = (obs_p[p0], obs_p[p1], obs_p[p2], obs_p[p3], obs_p[p4])
            dp_i = dp[i]
            back_i = back[i]
            pos_i = pos_only_err[i]
            dp_prev = dp[i - 1] if i > 0 else None

            j_start = 0
            j_end = min(3, j_limit) if i == 0 else j_limit

            for j in range(j_start, j_end):
                tp = t_players[j]
                tbx, tby = t_balls[j]
                th = t_holders[j]
                tv_j = t_vels[j]

                pos_sum = 0.0
                vel_pen = 0.0
                for r in range(5):
                    dx = op_mapped[r][0] - tp[r][0]
                    dy = op_mapped[r][1] - tp[r][1]
                    d = (dx * dx + dy * dy) ** 0.5
                    pos_sum += (1.4 * d) if r == th else d

                    if use_vel:
                        tvx, tvy = tv_j[r]
                        t_mag = (tvx * tvx + tvy * tvy) ** 0.5
                        if t_mag > 0.65:
                            ovx, ovy, o_mag = ov_i[r]
                            if o_mag > 0.25:
                                cos_sim = (ovx * tvx + ovy * tvy) / (o_mag * t_mag)
                                vel_pen += (1.0 - cos_sim) * 1.15
                            else:
                                vel_pen += 1.35

                mean_pos = pos_sum / 5.4
                bdx = obx - tbx
                bdy = oby - tby
                ball_d = (bdx * bdx + bdy * bdy) ** 0.5
                holder_pen = 0.0 if perm[th] == obs_h else 1.8
                cost_ij = mean_pos + 0.28 * ball_d + 0.08 * vel_pen + 0.22 * holder_pen
                pos_i[j] = mean_pos

                if i == 0:
                    dp_i[j] = cost_ij + j * 0.6
                else:
                    best_prev = dp_prev[j] + 0.18
                    best_pj = j
                    if j >= 1:
                        c1 = dp_prev[j - 1]
                        if c1 < best_prev:
                            best_prev = c1
                            best_pj = j - 1
                    if j >= 2:
                        c2 = dp_prev[j - 2] + 0.25
                        if c2 < best_prev:
                            best_prev = c2
                            best_pj = j - 2
                    if j >= 3:
                        c3 = dp_prev[j - 3] + 0.85
                        if c3 < best_prev:
                            best_prev = c3
                            best_pj = j - 3
                    dp_i[j] = best_prev + cost_ij
                    back_i[j] = best_pj

        best_j = 0
        best_dp = INF
        dp_last = dp[n_obs - 1]
        denom = max(n_tmpl - 1, 1)
        for j in range(j_limit):
            prog_j = j / denom
            lag_pen = 0.0
            if nominal_prog > 0.35 and prog_j < nominal_prog * 0.55:
                lag_pen = (nominal_prog * 0.55 - prog_j) * 4.0 * n_obs
            val = dp_last[j] + lag_pen
            if val < best_dp:
                best_dp = val
                best_j = j

        # Backtrack path to compute clean mean position error and tail error (last 30% frames)
        path_j = [0] * n_obs
        cur_j = best_j
        for i in range(n_obs - 1, -1, -1):
            path_j[i] = cur_j
            cur_j = back[i][cur_j] if back[i][cur_j] >= 0 else cur_j

        mean_cost = dp_last[best_j] / max(n_obs, 1)
        mean_pos_err = sum(pos_only_err[i][path_j[i]] for i in range(n_obs)) / max(n_obs, 1)

        tail_start = max(0, int(n_obs * 0.70))
        tail_count = max(1, n_obs - tail_start)
        tail_pos_err = sum(pos_only_err[i][path_j[i]] for i in range(tail_start, n_obs)) / tail_count

        matched_progress = best_j / denom
        return mean_cost, matched_progress, mean_pos_err, tail_pos_err

    def _downsample_prefix(self, max_points: int = 14) -> List[Dict]:
        n = len(self.frames)
        if n <= max_points:
            return self.frames
        indices = [int(round(k * (n - 1) / (max_points - 1))) for k in range(max_points)]
        return [self.frames[idx] for idx in indices]

    def _build_candidates(self, sampled: List[Dict]) -> List[CandidateScore]:
        best_per_play: Dict[str, Tuple[float, bool, float, float, float]] = {}

        for tmpl in self.templates:
            cost, prog, mean_err, tail_err = self._score_template(sampled, tmpl)
            pid = tmpl.play.id
            if pid not in best_per_play or cost < best_per_play[pid][0]:
                best_per_play[pid] = (cost, tmpl.mirrored, prog, mean_err, tail_err)

        # Calibrated softmax over negative costs
        min_cost = min(v[0] for v in best_per_play.values())
        # Progressive sharpness: early frames stay conservative, later frames sharpen naturally
        elapsed = sampled[-1]["t"]
        time_confidence_scale = min(1.0, 0.38 + 0.62 * (elapsed / 2.6))
        eff_temp = self.temperature / max(time_confidence_scale, 0.35)

        exp_scores: Dict[str, float] = {}
        total_exp = 0.0
        for pid, (cost, _, _, _, _) in best_per_play.items():
            w = math.exp(-(cost - min_cost) / max(eff_temp, 0.2))
            exp_scores[pid] = w
            total_exp += w

        candidates: List[CandidateScore] = []
        for pid, (cost, mirrored, prog, mean_err, tail_err) in best_per_play.items():
            play = self.play_by_id[pid]
            prob = exp_scores[pid] / max(total_exp, 1e-9)
            triggered = [a.label_zh for a in play.actions if a.t <= prog + 0.04]
            missing = [a.label_zh for a in play.actions if a.t > prog + 0.04]
            candidates.append(
                CandidateScore(
                    play_id=pid,
                    name_en=play.name_en,
                    name_zh=play.name_zh,
                    probability=round(prob, 4),
                    mirrored=mirrored,
                    matched_progress=round(prog, 3),
                    mean_error_ft=round(mean_err, 2),
                    tail_error_ft=round(tail_err, 2),
                    triggered_actions=triggered,
                    missing_actions=missing,
                )
            )
        candidates.sort(key=lambda c: c.probability, reverse=True)
        return candidates

    def update(self, frame: Dict) -> RecognitionStep:
        """Ingest one new 2D tracking frame and return the live progressive recognition step."""
        self.frames.append(frame)
        frame_idx = len(self.frames) - 1
        t_sec = float(frame["t"])

        # If play already confirmed earlier in this possession, preserve locked confirmation
        # while still updating live probabilities for analytics transparency
        sampled = self._downsample_prefix(max_points=14)
        candidates = self._build_candidates(sampled)
        top = candidates[0]
        top_play = self.play_by_id[top.play_id]

        # Track best in-script evidence before any breakdown
        if top.tail_error_ft <= self.max_tail_error_ft and top.mean_error_ft <= self.max_confirm_error_ft + 0.8:
            self.divergence_streak = 0
            if top.matched_progress >= self.best_in_script_progress - 0.03:
                self.best_in_script_progress = max(self.best_in_script_progress, top.matched_progress)
                self.best_in_script_candidates = candidates
        else:
            if t_sec >= 1.6:
                self.divergence_streak += 1
                if self.divergence_streak >= 4 and self.breakdown_detected_at is None:
                    self.breakdown_detected_at = round(self.best_in_script_progress, 2)

        # Already confirmed?
        if self.confirmed_step is not None:
            step = RecognitionStep(
                frame_idx=frame_idx,
                t_sec=t_sec,
                status="CONFIRMED",
                confirmed_play_id=self.confirmed_step.confirmed_play_id,
                confirmed_play_name_zh=self.confirmed_step.confirmed_play_name_zh,
                confirmed_play_name_en=self.confirmed_step.confirmed_play_name_en,
                confirmed_mirrored=self.confirmed_step.confirmed_mirrored,
                candidates=candidates,
                current_phase_zh="戰術已跑出並確認完成",
            )
            self.history.append(step)
            return step

        # Check completion gate
        is_confirmed = (
            top.matched_progress >= top_play.completion_threshold
            and top.probability >= self.confirm_prob
            and top.mean_error_ft <= self.max_confirm_error_ft
            and top.tail_error_ft <= self.max_tail_error_ft
        )

        if is_confirmed:
            step = RecognitionStep(
                frame_idx=frame_idx,
                t_sec=t_sec,
                status="CONFIRMED",
                confirmed_play_id=top.play_id,
                confirmed_play_name_zh=top.name_zh,
                confirmed_play_name_en=top.name_en,
                confirmed_mirrored=top.mirrored,
                candidates=candidates,
                current_phase_zh="戰術已跑出並確認完成",
            )
            self.confirmed_step = step
            self.history.append(step)
            return step

        # Check live breakdown (diverged far off-script for consecutive frames before completion)
        if self.divergence_streak >= 5 and top.tail_error_ft >= self.breakdown_tail_error_ft:
            report_candidates = self.best_in_script_candidates or candidates
            bp = self.breakdown_detected_at if self.breakdown_detected_at is not None else round(top.matched_progress, 2)
            step = RecognitionStep(
                frame_idx=frame_idx,
                t_sec=t_sec,
                status="INCOMPLETE",
                confirmed_play_id=None,
                confirmed_play_name_zh=None,
                confirmed_play_name_en=None,
                confirmed_mirrored=report_candidates[0].mirrored,
                candidates=report_candidates,
                current_phase_zh="偵測到跑動偏離 / 戰術中斷",
                breakdown_progress=bp,
                breakdown_note_zh=f"戰術約在 {int(bp * 100)}% 進度處受阻或轉為自由單打，以下列出最可能原本要跑的戰術。",
            )
            self.history.append(step)
            return step

        # Otherwise still DEVELOPING
        if top.triggered_actions:
            phase = f"進行中：{top.triggered_actions[-1]}"
        elif t_sec < 1.2:
            phase = "起手陣型判讀中..."
        else:
            phase = "追蹤跑動與掩護路線..."

        step = RecognitionStep(
            frame_idx=frame_idx,
            t_sec=t_sec,
            status="DEVELOPING",
            confirmed_play_id=None,
            confirmed_play_name_zh=None,
            confirmed_play_name_en=None,
            confirmed_mirrored=top.mirrored,
            candidates=candidates,
            current_phase_zh=phase,
        )
        self.history.append(step)
        return step

    def finalize(self) -> RecognitionStep:
        """
        Called when the possession ends. If no play reached CONFIRMED,
        transitions cleanly into INCOMPLETE and returns Top-K candidate plays.
        """
        if not self.history:
            raise ValueError("Cannot finalize before receiving at least one frame.")

        last = self.history[-1]
        if last.status == "CONFIRMED":
            return last

        report_candidates = self.best_in_script_candidates or last.candidates
        bp = (
            self.breakdown_detected_at
            if self.breakdown_detected_at is not None
            else round(report_candidates[0].matched_progress, 2)
        )
        final_step = RecognitionStep(
            frame_idx=last.frame_idx,
            t_sec=last.t_sec,
            status="INCOMPLETE",
            confirmed_play_id=None,
            confirmed_play_name_zh=None,
            confirmed_play_name_en=None,
            confirmed_mirrored=report_candidates[0].mirrored,
            candidates=report_candidates,
            current_phase_zh="回合結束：戰術未完整跑出",
            breakdown_progress=bp,
            breakdown_note_zh=f"回合結束時戰術最高完成度約 {int(bp * 100)}%，未能觸發完整終結動作，以下列出最可能的候選戰術。",
        )
        self.history[-1] = final_step
        return final_step
