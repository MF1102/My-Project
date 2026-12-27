"""
Live 3D Broadcast -> 2D Court Reconstruction -> Progressive Play Recognition Pipeline.

Bridges any 2D broadcast CV front-end (YOLO + ByteTrack + Court Keypoint Detector,
or our 3D Broadcast Simulator) into the Phase 1 ProgressivePlayRecognizer:
1. Solves per-frame Homography H_t (broadcast pixels -> 50x47 ft half-court) via RANSAC.
2. Falls back to H_{t-1} on temporary keypoint occlusion and smooths floor tracks per player ID.
3. Uses bottom-center bounding box foot pixels to eliminate 3D player-height parallax.
4. Corrects 3D airborne basketball parallax by associating near-torso ball boxes to ball-handler.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Dict, List, Optional, Tuple

from .homography import (
    COURT_LANDMARKS_FT,
    apply_homography,
    invert_homography,
    solve_homography_ransac,
)
from .playbook import COURT_LENGTH, COURT_WIDTH
from .recognizer import ProgressivePlayRecognizer, RecognitionStep


@dataclass
class PlayerDetection:
    track_id: int
    bbox: Tuple[float, float, float, float]  # (x1, y1, x2, y2) in broadcast pixels
    team: str = "offense"  # "offense" (GSW) | "defense"
    conf: float = 0.95

    @property
    def foot_pixel(self) -> Tuple[float, float]:
        x1, _, x2, y2 = self.bbox
        return ((x1 + x2) * 0.5, y2)


@dataclass
class BroadcastFrameDetections:
    t_sec: float
    players: List[PlayerDetection]
    court_keypoints: Dict[str, Tuple[float, float]]  # landmark_name -> (u, v) px
    ball_pixel: Optional[Tuple[float, float]] = None
    ball_bbox: Optional[Tuple[float, float, float, float]] = None


@dataclass
class BroadcastRecognitionOutput:
    step: Optional[RecognitionStep]
    homography_px_to_ft: Optional[List[List[float]]]
    homography_ft_to_px: Optional[List[List[float]]]
    reconstructed_offense_ft: List[Tuple[float, float]]
    reconstructed_ball_ft: Tuple[float, float]
    reconstructed_holder: int
    num_keypoints_used: int
    reproj_error_ft: float


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


class BroadcastPlayPipeline:
    """
    Stateful streaming pipeline converting 3D broadcast camera detections into
    real-time progressive Warriors play predictions + AR overlay projections.
    """

    def __init__(
        self,
        recognizer: Optional[ProgressivePlayRecognizer] = None,
        ema_alpha: float = 0.65,
        court_margin_ft: float = 4.5,
        stale_track_sec: float = 1.8,
        min_slots: int = 5,
    ):
        self.recognizer = recognizer if recognizer is not None else ProgressivePlayRecognizer(role_invariant=True)
        self.ema_alpha = ema_alpha
        self.court_margin_ft = court_margin_ft
        self.stale_track_sec = stale_track_sec
        self.min_slots = min_slots
        self.reset()

    def reset(self) -> None:
        self.recognizer.reset()
        self.last_H: Optional[List[List[float]]] = None
        self.last_H_inv: Optional[List[List[float]]] = None
        self.track_positions: Dict[int, Tuple[float, float]] = {}
        self.track_last_seen: Dict[int, float] = {}
        self.slot_to_track: List[int] = []
        self.last_ball_ft: Tuple[float, float] = (25.0, 28.0)
        self.last_holder: int = 0

    def reset_possession(self) -> None:
        """Reset play recognition & player slots for a new possession while keeping Homography warm."""
        self.recognizer.reset()
        self.track_positions.clear()
        self.track_last_seen.clear()
        self.slot_to_track.clear()
        self.last_ball_ft = (25.0, 28.0)
        self.last_holder = 0

    def _is_in_halfcourt(self, fx: float, fy: float) -> bool:
        m = self.court_margin_ft
        return (-m <= fx <= COURT_WIDTH + m) and (-m <= fy <= COURT_LENGTH + 14.0)

    def _update_homography(
        self, keypoints: Dict[str, Tuple[float, float]]
    ) -> Tuple[Optional[List[List[float]]], int, float]:
        src_px: List[Tuple[float, float]] = []
        dst_ft: List[Tuple[float, float]] = []
        for name, uv in keypoints.items():
            if name in COURT_LANDMARKS_FT:
                src_px.append(uv)
                dst_ft.append(COURT_LANDMARKS_FT[name])

        if len(src_px) >= 4:
            H = solve_homography_ransac(src_px, dst_ft, reproj_thresh_ft=1.6)
            if H is not None:
                errs = [
                    math.hypot(
                        apply_homography(H, u, v)[0] - fx,
                        apply_homography(H, u, v)[1] - fy,
                    )
                    for (u, v), (fx, fy) in zip(src_px, dst_ft)
                ]
                errs.sort()
                median_err = errs[len(errs) // 2]
                if median_err < 2.8:
                    self.last_H = H
                    self.last_H_inv = invert_homography(H)
                    return self.last_H, len(src_px), round(median_err, 3)

        return self.last_H, len(src_px), -1.0

    def _resolve_holder_and_ball(
        self,
        offense_dets: List[PlayerDetection],
        offense_ft: List[Tuple[float, float]],
        ball_pixel: Optional[Tuple[float, float]],
        H: List[List[float]],
    ) -> Tuple[Tuple[float, float], int]:
        """
        Resolve basketball floor position & holder while correcting 3D airborne height parallax.
        In a 3D broadcast view, a held/dribbled ball sits 3-6 ft above the floor so projecting
        the ball pixel directly via floor homography shifts it away from the player's feet.
        Instead, check 2D image-space proximity to each player's torso/hands bbox first!
        """
        if not offense_dets:
            return self.last_ball_ft, self.last_holder

        if ball_pixel is None:
            idx = min(self.last_holder, len(offense_ft) - 1)
            return offense_ft[idx], idx

        bu, bv = ball_pixel
        best_idx = -1
        best_norm_dist = float("inf")

        for i, det in enumerate(offense_dets):
            x1, y1, x2, y2 = det.bbox
            box_h = max(y2 - y1, 20.0)
            cx = (x1 + x2) * 0.5
            cy = y1 + box_h * 0.45  # chest/hands region
            dist_norm = math.hypot(bu - cx, bv - cy) / box_h
            if dist_norm < best_norm_dist:
                best_norm_dist = dist_norm
                best_idx = i

        # Ball is held or being dribbled by player best_idx
        if best_idx >= 0 and best_norm_dist < 0.72:
            self.last_holder = best_idx
            self.last_ball_ft = offense_ft[best_idx]
            return self.last_ball_ft, best_idx

        # Ball is mid-pass in the air: project floor estimate and softly clamp/blend toward nearby players
        bx, by = apply_homography(H, bu, bv)
        bx = _clamp(bx, 0.5, COURT_WIDTH - 0.5)
        by = _clamp(by, 0.5, COURT_LENGTH - 0.5)
        # Blend slightly with previous ball location to reduce airborne Z-parallax jump
        bx = 0.65 * bx + 0.35 * self.last_ball_ft[0]
        by = 0.65 * by + 0.35 * self.last_ball_ft[1]
        nearest = min(
            range(len(offense_ft)),
            key=lambda i: math.hypot(offense_ft[i][0] - bx, offense_ft[i][1] - by),
        )
        self.last_holder = nearest
        self.last_ball_ft = (bx, by)
        return (bx, by), nearest

    def update(self, dets: BroadcastFrameDetections) -> BroadcastRecognitionOutput:
        """Process one broadcast frame's detections and update progressive play recognition."""
        H, n_kp, reproj_err = self._update_homography(dets.court_keypoints)
        if H is None:
            return BroadcastRecognitionOutput(
                step=None,
                homography_px_to_ft=None,
                homography_ft_to_px=None,
                reconstructed_offense_ft=[],
                reconstructed_ball_ft=self.last_ball_ft,
                reconstructed_holder=self.last_holder,
                num_keypoints_used=n_kp,
                reproj_error_ft=reproj_err,
            )

        offense_dets = [d for d in dets.players if d.team == "offense"]
        active_inbounds: List[Tuple[PlayerDetection, Tuple[float, float]]] = []

        # Project feet, filter out fans/bench outside half-court, and smooth active tracks
        for d in offense_dets:
            fu, fv = d.foot_pixel
            raw_fx, raw_fy = apply_homography(H, fu, fv)
            if not self._is_in_halfcourt(raw_fx, raw_fy):
                continue
            fx = _clamp(raw_fx, 0.8, COURT_WIDTH - 0.8)
            fy = _clamp(raw_fy, 0.8, COURT_LENGTH - 0.8)
            if d.track_id in self.track_positions:
                px, py = self.track_positions[d.track_id]
                fx = self.ema_alpha * fx + (1.0 - self.ema_alpha) * px
                fy = self.ema_alpha * fy + (1.0 - self.ema_alpha) * py
            self.track_positions[d.track_id] = (fx, fy)
            self.track_last_seen[d.track_id] = dets.t_sec
            active_inbounds.append((d, (fx, fy)))

        # Sort by confidence so higher-confidence detections claim open slots first
        active_inbounds.sort(key=lambda item: item[0].conf, reverse=True)

        # Maintain 5-slot ordering with stale-track eviction & spatial ID-switch re-association
        for d, (fx, fy) in active_inbounds:
            tid = d.track_id
            if tid in self.slot_to_track:
                continue
            if len(self.slot_to_track) < 5:
                self.slot_to_track.append(tid)
                continue

            # All 5 slots full: check if any existing slot is stale and can be replaced
            stale_slots = [
                (slot_idx, old_tid)
                for slot_idx, old_tid in enumerate(self.slot_to_track)
                if (dets.t_sec - self.track_last_seen.get(old_tid, -1e9)) > self.stale_track_sec
            ]
            if stale_slots:
                # Prefer the stale slot closest to the new detection (handles ByteTrack ID switches)
                best_slot_idx, _ = min(
                    stale_slots,
                    key=lambda item: math.hypot(
                        self.track_positions[item[1]][0] - fx,
                        self.track_positions[item[1]][1] - fy,
                    ),
                )
                self.slot_to_track[best_slot_idx] = tid

        if len(self.slot_to_track) < self.min_slots or len(active_inbounds) < min(3, self.min_slots):
            return BroadcastRecognitionOutput(
                step=self.recognizer.history[-1] if self.recognizer.history else None,
                homography_px_to_ft=H,
                homography_ft_to_px=self.last_H_inv,
                reconstructed_offense_ft=[self.track_positions[tid] for tid in self.slot_to_track],
                reconstructed_ball_ft=self.last_ball_ft,
                reconstructed_holder=self.last_holder,
                num_keypoints_used=n_kp,
                reproj_error_ft=reproj_err,
            )

        # Build canonical array of tracked players (3..5 players for KeyActor, or 5 for legacy DTW)
        offense_ft = [self.track_positions[tid] for tid in self.slot_to_track[:5]]
        det_by_tid = {d.track_id: d for d, _ in active_inbounds}
        ordered_dets: List[PlayerDetection] = []
        for idx, tid in enumerate(self.slot_to_track[:5]):
            if tid in det_by_tid:
                ordered_dets.append(det_by_tid[tid])
            else:
                # Synthesize placeholder bbox from last known floor pos if temporarily occluded
                if self.last_H_inv is not None:
                    u, v = apply_homography(self.last_H_inv, offense_ft[idx][0], offense_ft[idx][1])
                else:
                    u, v = (0.0, 0.0)
                ordered_dets.append(PlayerDetection(tid, (u - 15, v - 60, u + 15, v), "offense", 0.5))

        ball_ft, holder = self._resolve_holder_and_ball(
            ordered_dets, offense_ft, dets.ball_pixel, H
        )

        frame_dict = {
            "t": dets.t_sec,
            "players": offense_ft,
            "ball": ball_ft,
            "holder": holder,
        }
        step = self.recognizer.update(frame_dict)
        return BroadcastRecognitionOutput(
            step=step,
            homography_px_to_ft=H,
            homography_ft_to_px=self.last_H_inv,
            reconstructed_offense_ft=offense_ft,
            reconstructed_ball_ft=ball_ft,
            reconstructed_holder=holder,
            num_keypoints_used=n_kp,
            reproj_error_ft=reproj_err,
        )

    def finalize(self) -> Optional[RecognitionStep]:
        if not self.recognizer.history:
            return None
        return self.recognizer.finalize()
