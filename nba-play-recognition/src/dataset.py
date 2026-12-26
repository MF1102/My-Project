"""
Synthetic NBA 2D Tracking Dataset Generator & SportVU-Compatible Adapter.

Generates realistic possession episodes with:
- Spatial execution jitter (correlated smooth drift + per-frame tracking noise)
- Temporal speed warping (fast/slow play execution)
- Left/Right court mirroring (NBA plays run symmetrically on both sides)
- Realistic Aborted / Broken Plays (stalling, defensive blitz/reset, or ISO bailout at 30-58% progress)
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .playbook import (
    COURT_LENGTH,
    COURT_WIDTH,
    PlayTemplate,
    get_playbook,
    sample_play_frame,
)


@dataclass
class PossessionEpisode:
    episode_id: str
    ground_truth_play: str
    completed: bool
    abort_progress: Optional[float]  # None if completed, else [0.3, 0.6]
    abort_reason_zh: Optional[str]
    mirrored: bool
    fps: float
    frames: List[Dict]  # Each frame: {"t", "players": [(x,y)*5], "ball": (bx,by), "holder": int}


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def generate_episode(
    play: PlayTemplate,
    episode_id: str,
    rng: random.Random,
    completed: bool = True,
    mirrored: Optional[bool] = None,
    noise_ft: float = 0.85,
    speed_scale: Optional[float] = None,
    fps: float = 12.0,
    abort_at: Optional[float] = None,
) -> PossessionEpisode:
    """Synthesize a single realistic 2D possession episode."""
    if mirrored is None:
        mirrored = rng.random() < 0.5
    if speed_scale is None:
        speed_scale = rng.uniform(0.85, 1.18)

    duration = play.duration_sec * speed_scale
    num_frames = max(24, int(round(duration * fps)))

    # Smooth per-player spatial bias (players never stand on the exact inch)
    player_bias = [
        (rng.gauss(0.0, noise_ft * 0.75), rng.gauss(0.0, noise_ft * 0.75))
        for _ in range(5)
    ]
    # Smooth low-frequency drift frequencies
    drift_phase = [rng.uniform(0, 2 * math.pi) for _ in range(5)]

    abort_progress: Optional[float] = None
    abort_reason_zh: Optional[str] = None
    if not completed:
        abort_progress = abort_at if abort_at is not None else rng.uniform(0.32, 0.56)
        abort_reason_zh = (
            rng.choice(play.abort_reasons_zh)
            if play.abort_reasons_zh
            else "防守破壞跑動路線，戰術中斷轉為單打"
        )

    # ISO / reset targets if play breaks down
    bailout_targets: List[Tuple[float, float]] = []
    frames: List[Dict] = []

    for i in range(num_frames):
        raw_u = i / max(num_frames - 1, 1)
        # Slight nonlinear time warp (slow start or fast finish)
        t_norm = _clamp(raw_u + 0.04 * math.sin(math.pi * raw_u), 0.0, 1.0)

        if completed or t_norm <= abort_progress:
            base_players, base_ball, holder = sample_play_frame(
                play, t_norm, mirrored=mirrored
            )
            players = []
            for r in range(5):
                bx_off, by_off = player_bias[r]
                drift_x = 0.45 * noise_ft * math.sin(2.0 * math.pi * t_norm + drift_phase[r])
                drift_y = 0.45 * noise_ft * math.cos(2.0 * math.pi * t_norm + drift_phase[r])
                px = _clamp(
                    base_players[r][0] + bx_off + drift_x + rng.gauss(0.0, noise_ft * 0.18),
                    1.0,
                    COURT_WIDTH - 1.0,
                )
                py = _clamp(
                    base_players[r][1] + by_off + drift_y + rng.gauss(0.0, noise_ft * 0.18),
                    1.0,
                    COURT_LENGTH - 1.0,
                )
                players.append((round(px, 3), round(py, 3)))

            ball_x = _clamp(base_ball[0] + rng.gauss(0.0, 0.25), 0.5, COURT_WIDTH - 0.5)
            ball_y = _clamp(base_ball[1] + rng.gauss(0.0, 0.25), 0.5, COURT_LENGTH - 0.5)
            frames.append(
                {
                    "frame": i,
                    "t": round(i / fps, 3),
                    "players": players,
                    "ball": (round(ball_x, 3), round(ball_y, 3)),
                    "holder": holder,
                }
            )
        else:
            # Play broke down! Transition from last valid frame to freelance ISO / perimeter reset
            if not bailout_targets:
                last_p = frames[-1]["players"]
                last_holder = frames[-1]["holder"]
                # Ball-handler retreats to top/wing ISO; teammates drift out to perimeter spacing
                for r in range(5):
                    lx, ly = last_p[r]
                    if r == last_holder:
                        # Retreat slightly toward half-court then probe opposite wing
                        tx = _clamp(lx + rng.choice([-8.0, 8.0]), 7.0, 43.0)
                        ty = _clamp(max(ly, 26.0) + rng.uniform(2.0, 6.0), 25.0, 38.0)
                    else:
                        # Drift away from action into static spacing
                        tx = _clamp(lx + rng.uniform(-7.0, 7.0), 3.0, 47.0)
                        ty = _clamp(ly + rng.uniform(-5.0, 6.0), 5.0, 34.0)
                    bailout_targets.append((tx, ty))
                freeze_players = list(last_p)
                freeze_holder = last_holder
                abort_start_u = t_norm

            alpha = (t_norm - abort_start_u) / max(1.0 - abort_start_u, 1e-6)
            alpha_s = alpha * alpha * (3.0 - 2.0 * alpha)
            players = []
            for r in range(5):
                sx, sy = freeze_players[r]
                tx, ty = bailout_targets[r]
                px = _clamp(
                    sx + (tx - sx) * alpha_s + rng.gauss(0.0, noise_ft * 0.2),
                    1.0,
                    COURT_WIDTH - 1.0,
                )
                py = _clamp(
                    sy + (ty - sy) * alpha_s + rng.gauss(0.0, noise_ft * 0.2),
                    1.0,
                    COURT_LENGTH - 1.0,
                )
                players.append((round(px, 3), round(py, 3)))

            hx, hy = players[freeze_holder]
            frames.append(
                {
                    "frame": i,
                    "t": round(i / fps, 3),
                    "players": players,
                    "ball": (round(hx, 3), round(hy, 3)),
                    "holder": freeze_holder,
                }
            )

    return PossessionEpisode(
        episode_id=episode_id,
        ground_truth_play=play.id,
        completed=completed,
        abort_progress=round(abort_progress, 3) if abort_progress is not None else None,
        abort_reason_zh=abort_reason_zh,
        mirrored=mirrored,
        fps=fps,
        frames=frames,
    )


def generate_benchmark_dataset(
    complete_per_play: int = 30,
    aborted_per_play: int = 10,
    seed: int = 42,
    noise_ft: float = 1.0,
) -> List[PossessionEpisode]:
    """Generate a balanced benchmark dataset of complete and aborted NBA plays."""
    rng = random.Random(seed)
    playbook = get_playbook()
    episodes: List[PossessionEpisode] = []

    for play in playbook:
        for k in range(complete_per_play):
            episodes.append(
                generate_episode(
                    play,
                    episode_id=f"{play.id}_complete_{k:03d}",
                    rng=rng,
                    completed=True,
                    noise_ft=noise_ft,
                )
            )
        for k in range(aborted_per_play):
            episodes.append(
                generate_episode(
                    play,
                    episode_id=f"{play.id}_aborted_{k:03d}",
                    rng=rng,
                    completed=False,
                    noise_ft=noise_ft,
                )
            )
    rng.shuffle(episodes)
    return episodes


def export_sportvu_json(episodes: List[PossessionEpisode], output_path: str) -> None:
    """
    Export episodes in a clean SportVU-compatible JSON schema so the same pipeline
    can later ingest real NBA SportVU / Second Spectrum or YOLO+Homography tracks.
    """
    payload = {
        "schema": "nba_halfcourt_tracking_v1",
        "court": {"width_ft": COURT_WIDTH, "length_ft": COURT_LENGTH},
        "episodes": [
            {
                "episode_id": ep.episode_id,
                "ground_truth_play": ep.ground_truth_play,
                "completed": ep.completed,
                "abort_progress": ep.abort_progress,
                "abort_reason_zh": ep.abort_reason_zh,
                "mirrored": ep.mirrored,
                "fps": ep.fps,
                "frames": ep.frames,
            }
            for ep in episodes
        ],
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
