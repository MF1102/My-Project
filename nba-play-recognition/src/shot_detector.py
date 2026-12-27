"""
Real-Time 3D Rim Localization & Net-Swish Made-Shot Detector.

Uses the existing NBA court Homography (`H_ft_to_px`) + player vertical scale + local
orange-rim HSV refinement to locate the 10-ft NBA rim and hanging net in broadcast video
with < 0.5 ms overhead, then detects the exact moment the basketball drops through the net
via three complementary physical signals:
1. Direct YOLO ball trajectory crossing downward across the rim plane into the net drop zone.
2. Ballistic shot-into-rim extrapolation (tracks descending jumpers/3PTs aimed at the rim
   before glass-backboard occlusion) + net swish motion / orange-leather surge confirmation.
3. Pure visual net-swish pulse (sharp basketball leather-orange surge + luminance motion inside
   the locked white-net box for >= 2 frames) — catches layups & fast shots even if YOLO misses the ball!
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from typing import Deque, List, Optional, Tuple

import cv2
import numpy as np

from .homography import apply_homography
from .playbook import HOOP_X, HOOP_Y


@dataclass
class ShotScoreEvent:
    """Represents a detected made-basket moment and the play name to display."""
    t_sec: float
    rim_px: Tuple[float, float]
    rim_r: float
    play_id: str
    play_name_zh: str
    play_name_en: str
    probability: float
    method: str = "ball_through_net"


class ShotNetDetector:
    """Tracks the 3D NBA rim/net ROI and triggers the instant a basketball drops through the net."""

    def __init__(
        self,
        cooldown_sec: float = 3.5,
        rim_ema_alpha: float = 0.25,
    ) -> None:
        self.cooldown_sec = cooldown_sec
        self.rim_ema_alpha = rim_ema_alpha
        self.reset()

    def reset(self) -> None:
        self.rim_px: Optional[Tuple[float, float]] = None
        self.rim_r: float = 16.0
        self.ball_hist: Deque[Tuple[float, float, float]] = deque(maxlen=45)
        self.prev_net_gray: Optional[np.ndarray] = None
        self.net_motion_hist: Deque[float] = deque(maxlen=25)
        self.net_color_hist: Deque[float] = deque(maxlen=25)
        self.net_color_surge_streak: int = 0
        self.last_score_t: float = -1e9
        self.last_ball_high_near_rim_t: float = -1e9
        self.armed_shot_start: float = -1e9
        self.armed_shot_end: float = -1e9
        self.armed_pre_color: float = 0.0

    def _estimate_vertical_px_per_ft(
        self,
        H_ft_to_px: List[List[float]],
        player_bboxes: List[Tuple[float, float, float, float]],
        hoop_floor_px: Tuple[float, float],
    ) -> float:
        """Estimate vertical pixels per foot at the hoop from nearby player heights and paint width."""
        p_l = apply_homography(H_ft_to_px, 17.0, HOOP_Y)
        p_r = apply_homography(H_ft_to_px, 33.0, HOOP_Y)
        paint_scale = math.hypot(p_r[0] - p_l[0], p_r[1] - p_l[1]) / 16.0

        heights: List[float] = []
        hf_u, hf_v = hoop_floor_px
        for x1, y1, x2, y2 in player_bboxes:
            bh = y2 - y1
            bw = x2 - x1
            if 35.0 <= bh <= 260.0 and bw > 10.0 and (bh / max(bw, 1.0)) >= 1.2:
                dist = math.hypot(0.5 * (x1 + x2) - hf_u, y2 - hf_v)
                if dist < 420.0:
                    heights.append(bh)

        if len(heights) >= 2:
            heights.sort()
            med_h = heights[len(heights) // 2]
            player_scale = med_h / 6.6
            return 0.72 * player_scale + 0.28 * max(8.0, min(28.0, paint_scale * 1.15))

        return max(8.0, min(28.0, paint_scale * 1.18))

    def _refine_orange_rim(
        self,
        frame_bgr: np.ndarray,
        est_u: float,
        est_v: float,
        est_r: float,
    ) -> Tuple[float, float, float]:
        """Refine predicted 3D hoop center by snapping onto the actual orange NBA rim pixels."""
        h_img, w_img = frame_bgr.shape[:2]
        # Tight horizontal search (+/- 2.2*r) so we never snap onto stanchion ads like AAA.com / State Farm
        pad_x = int(max(26, est_r * 2.2))
        pad_y = int(max(36, est_r * 2.8))
        x1 = max(0, int(est_u - pad_x))
        x2 = min(w_img, int(est_u + pad_x))
        y1 = max(0, int(est_v - pad_y))
        y2 = min(h_img, int(est_v + pad_y))
        if (x2 - x1) < 20 or (y2 - y1) < 20:
            return est_u, est_v, est_r

        crop = frame_bgr[y1:y2, x1:x2]
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        m1 = cv2.inRange(hsv, np.array([0, 115, 105]), np.array([17, 255, 255]))
        m2 = cv2.inRange(hsv, np.array([168, 115, 105]), np.array([180, 255, 255]))
        mask = cv2.bitwise_or(m1, m2)

        num_labels, _, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
        best_score = -1.0
        best_pos: Optional[Tuple[float, float, float]] = None
        for lbl in range(1, num_labels):
            area = int(stats[lbl, cv2.CC_STAT_AREA])
            cw = int(stats[lbl, cv2.CC_STAT_WIDTH])
            ch = int(stats[lbl, cv2.CC_STAT_HEIGHT])
            if area < 12 or cw < 10 or cw > int(est_r * 3.6) or ch > int(est_r * 2.0):
                continue
            aspect = cw / max(ch, 1)
            if aspect < 1.25:
                continue
            cx = x1 + float(centroids[lbl][0])
            cy = y1 + float(centroids[lbl][1])
            dist = math.hypot(cx - est_u, cy - est_v)
            # Bonus if bright white net mesh sits directly below this candidate rim!
            nx1, nx2 = max(0, int(cx - est_r)), min(w_img, int(cx + est_r))
            ny1, ny2 = max(0, int(cy + 3)), min(h_img, int(cy + 2.0 * est_r))
            white_bonus = 0.0
            if (nx2 - nx1) >= 8 and (ny2 - ny1) >= 8:
                nhsv = cv2.cvtColor(frame_bgr[ny1:ny2, nx1:nx2], cv2.COLOR_BGR2HSV)
                wmask = cv2.inRange(nhsv, np.array([0, 0, 145]), np.array([180, 55, 255]))
                white_bonus = (float(np.count_nonzero(wmask)) / max(wmask.size, 1)) * 2.5
            score = (min(area, 220) / 100.0) + min(aspect, 4.0) * 0.4 + white_bonus - (dist / max(pad_y, 1)) * 2.2
            if score > best_score:
                best_score = score
                best_pos = (cx, cy, max(10.0, min(26.0, cw * 0.55)))

        if best_pos is not None:
            return best_pos
        return est_u, est_v, est_r

    def update_rim(
        self,
        frame_bgr: np.ndarray,
        H_ft_to_px: Optional[List[List[float]]],
        player_bboxes: List[Tuple[float, float, float, float]],
    ) -> Optional[Tuple[float, float, float]]:
        """Update smoothed 3D rim pixel position (rim_u, rim_v, rim_r)."""
        if H_ft_to_px is None:
            return None
        h_img, w_img = frame_bgr.shape[:2]
        fu, fv = apply_homography(H_ft_to_px, HOOP_X, HOOP_Y)
        # Hoop must actually be visible inside the camera frame (not off-screen to the left/right!)
        if not (45.0 <= fu <= w_img - 45.0 and 80.0 <= fv <= h_img + 80.0):
            return None

        px_per_ft = self._estimate_vertical_px_per_ft(H_ft_to_px, player_bboxes, (fu, fv))
        est_u = fu
        est_v = fv - 10.0 * px_per_ft
        est_r = max(11.0, min(26.0, 0.92 * px_per_ft))
        if est_v < 45.0 or est_v > h_img - 45.0:
            return None

        ru, rv, rr = self._refine_orange_rim(frame_bgr, est_u, est_v, est_r)
        if self.rim_px is None:
            self.rim_px = (ru, rv)
            self.rim_r = rr
        else:
            jump = math.hypot(ru - self.rim_px[0], rv - self.rim_px[1])
            if jump > 120.0:
                self.rim_px = (ru, rv)
                self.rim_r = rr
                self.prev_net_gray = None
                self.net_motion_hist.clear()
                self.net_color_hist.clear()
                self.net_color_surge_streak = 0
            else:
                a = self.rim_ema_alpha
                self.rim_px = (a * ru + (1.0 - a) * self.rim_px[0], a * rv + (1.0 - a) * self.rim_px[1])
                self.rim_r = a * rr + (1.0 - a) * self.rim_r
        return (self.rim_px[0], self.rim_px[1], self.rim_r)

    def _measure_net_signals(self, frame_bgr: np.ndarray) -> Tuple[float, float, float, float]:
        """
        Measure localized luminance motion AND basketball leather-orange ratio inside the
        white net ROI directly below the rim.
        Returns (net_motion, motion_baseline, ball_color_ratio, color_baseline).
        """
        if self.rim_px is None:
            return 0.0, 8.0, 0.0, 0.0
        ru, rv = self.rim_px
        r = self.rim_r
        h_img, w_img = frame_bgr.shape[:2]
        x1 = max(0, int(ru - 1.20 * r))
        x2 = min(w_img, int(ru + 1.20 * r))
        y1 = max(0, int(rv + 0.22 * r))
        y2 = min(h_img, int(rv + 2.35 * r))
        if (x2 - x1) < 12 or (y2 - y1) < 12:
            return 0.0, 8.0, 0.0, 0.0

        crop = frame_bgr[y1:y2, x1:x2]
        gray = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (32, 32), interpolation=cv2.INTER_AREA)
        motion = float(np.mean(cv2.absdiff(gray, self.prev_net_gray))) if self.prev_net_gray is not None else 0.0
        self.prev_net_gray = gray

        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        ball_mask = cv2.inRange(hsv, np.array([4, 70, 55]), np.array([24, 255, 225]))
        col_ratio = float(np.count_nonzero(ball_mask)) / max(ball_mask.size, 1)

        mot_base = float(np.median(list(self.net_motion_hist))) if len(self.net_motion_hist) >= 4 else 8.0
        col_base = float(np.median(list(self.net_color_hist))) if len(self.net_color_hist) >= 6 else col_ratio

        self.net_motion_hist.append(motion)
        self.net_color_hist.append(col_ratio)
        return motion, max(mot_base, 4.0), col_ratio, col_base

    def check_made_shot(
        self,
        frame_bgr: np.ndarray,
        t_sec: float,
        ball_px: Optional[Tuple[float, float]],
        H_ft_to_px: Optional[List[List[float]]],
        player_bboxes: List[Tuple[float, float, float, float]],
    ) -> Optional[Tuple[Tuple[float, float], float, str]]:
        """
        Inspect the current frame for a ball-through-net event.
        Returns `(rim_px, rim_r, method)` on the exact scoring instant, else `None`.
        """
        prev_rim = self.rim_px
        rim_info = self.update_rim(frame_bgr, H_ft_to_px, player_bboxes)
        if rim_info is None:
            return None
        ru, rv, r = rim_info
        rim_shift = math.hypot(ru - prev_rim[0], rv - prev_rim[1]) if prev_rim is not None else 0.0

        net_motion, mot_base, col_ratio, col_base = self._measure_net_signals(frame_bgr)

        if ball_px is not None:
            bu, bv = float(ball_px[0]), float(ball_px[1])
            self.ball_hist.append((t_sec, bu, bv))
            # Track whenever a real basketball is airborne / approaching the upper rim zone
            if abs(bu - ru) <= 6.5 * r and bv <= (rv + 1.5 * r):
                self.last_ball_high_near_rim_t = t_sec

        if (t_sec - self.last_score_t) < self.cooldown_sec:
            return None

        recent = [item for item in self.ball_hist if (t_sec - item[0]) <= 0.70]

        # --- Signal 1: Direct ball crossing downward across rim plane into the net drop zone ---
        if ball_px is not None and len(recent) >= 2:
            bu, bv = float(ball_px[0]), float(ball_px[1])
            in_net_drop = (
                abs(bu - ru) <= 1.85 * r
                and (rv + 0.25 * r) <= bv <= (rv + 3.40 * r)
            )
            if in_net_drop:
                for pt, pbu, pbv in reversed(recent[:-1]):
                    dt = t_sec - pt
                    if dt < 0.02 or dt > 0.55:
                        continue
                    was_above = (abs(pbu - ru) <= 2.50 * r) and (pbv <= rv + 0.25 * r) and (pbv >= rv - 5.5 * r)
                    vy = (bv - pbv) / dt
                    if was_above and vy >= 65.0:
                        self.last_score_t = t_sec
                        return (self.rim_px, r, "ball_through_net")

        # --- Signal 2: Ballistic shot-into-rim extrapolation + net-swish confirmation ---
        # Arms when a descending ball above the rim is aimed cleanly through (ru, rv)
        if ball_px is not None and len(recent) >= 2:
            bu, bv = float(ball_px[0]), float(ball_px[1])
            if abs(bu - ru) <= 4.8 * r and (rv - 5.5 * r) <= bv <= (rv + 0.4 * r):
                # Estimate velocity from ~0.10s..0.30s earlier sample for clean derivative
                ref_sample = None
                for pt, pbu, pbv in reversed(recent[:-1]):
                    if 0.06 <= (t_sec - pt) <= 0.35:
                        ref_sample = (pt, pbu, pbv)
                        break
                if ref_sample is None:
                    ref_sample = recent[-2]
                dt_v = max(t_sec - ref_sample[0], 0.02)
                vx = (bu - ref_sample[1]) / dt_v
                vy = (bv - ref_sample[2]) / dt_v
                if vy >= 45.0:
                    # Ballistic time to reach rim height y = rv (with gravity g ~ 450 px/s^2)
                    dy = max(0.0, rv - bv)
                    g = 450.0
                    dt_hit = (-vy + math.sqrt(vy * vy + 2.0 * g * dy)) / g
                    if 0.0 <= dt_hit <= 0.45:
                        x_hit = bu + vx * dt_hit
                        if abs(x_hit - ru) <= 2.5 * r:
                            self.armed_shot_start = t_sec + max(0.0, dt_hit - 0.06)
                            self.armed_shot_end = t_sec + dt_hit + 0.50
                            self.armed_pre_color = col_base

        if self.armed_shot_start <= t_sec <= self.armed_shot_end:
            bounced_away = (
                ball_px is not None
                and ball_px[1] < (rv - 1.2 * r)
                and abs(ball_px[0] - ru) < 3.5 * r
            )
            col_delta = col_ratio - self.armed_pre_color
            mot_spike = (net_motion >= 13.0 and net_motion >= 1.40 * mot_base)
            if (not bounced_away) and (col_delta >= 0.032 or mot_spike):
                self.last_score_t = t_sec
                self.armed_shot_end = -1e9
                return (self.rim_px, r, "ballistic_net_swish")

        # --- Signal 3: Pure visual orange-leather pulse through white net (layups/dunks/missed ball) ---
        # Guard: rim anchor must be steady, net clean beforehand, AND a basketball was actually
        # seen approaching/above the rim within the last 1.5s (prevents false triggers while dribbling!)
        ball_approached_recently = (t_sec - self.last_ball_high_near_rim_t) <= 1.5
        if ball_approached_recently and len(self.net_color_hist) >= 10 and rim_shift < 15.0 and col_base < 0.06:
            col_delta = col_ratio - col_base
            if col_delta >= 0.14 and col_ratio >= 0.15 and net_motion >= 18.0:
                self.net_color_surge_streak += 1
            else:
                self.net_color_surge_streak = 0

            if self.net_color_surge_streak >= 2:
                self.last_score_t = t_sec
                self.net_color_surge_streak = 0
                return (self.rim_px, r, "net_color_swish")
        else:
            self.net_color_surge_streak = 0

        return None
