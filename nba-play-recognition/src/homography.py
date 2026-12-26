"""
3D Broadcast Camera Projection & Dynamic Per-Frame Homography Solver.

Implements:
1. True 3D Pinhole Broadcast Camera model (pan/tilt/zoom sideline TV cam, baseline cam, All-22 cam)
   projecting 3D NBA court points (X, Y, Z) in feet into 2D broadcast pixels (u, v).
2. Canonical NBA Half-Court Landmark Registry (14 court keypoints on Z=0 plane).
3. Pure-Python Normalized DLT (Direct Linear Transform) + RANSAC 3x3 Homography solver
   for mapping broadcast floor pixels (u, v) -> canonical 2D court coordinates (X, Y) ft,
   plus inverse projection H^-1 for AR broadcast tactical overlays.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Dict, List, Optional, Tuple

from .playbook import COURT_LENGTH, COURT_WIDTH

# 14 standard NBA half-court floor keypoints (Z = 0 ft) used for broadcast camera calibration
COURT_LANDMARKS_FT: Dict[str, Tuple[float, float]] = {
    "bl_left_corner": (0.0, 0.0),
    "bl_right_corner": (50.0, 0.0),
    "bl_3pt_left": (3.0, 0.0),
    "bl_3pt_right": (47.0, 0.0),
    "bl_paint_left": (17.0, 0.0),
    "bl_paint_right": (33.0, 0.0),
    "elbow_left": (17.0, 19.0),
    "elbow_right": (33.0, 19.0),
    "ft_center": (25.0, 19.0),
    "three_corner_break_left": (3.0, 14.0),
    "three_corner_break_right": (47.0, 14.0),
    "top_of_key_3pt": (25.0, 29.0),
    "halfcourt_left": (0.0, 47.0),
    "halfcourt_right": (50.0, 47.0),
}


@dataclass
class BroadcastCamera:
    """3D pinhole broadcast camera positioned in NBA half-court world coordinates (ft)."""
    cam_pos: Tuple[float, float, float]       # (Cx, Cy, Cz) in feet
    look_at: Tuple[float, float, float]       # (Lx, Ly, Lz) in feet
    fov_deg: float = 42.0                     # vertical field of view in degrees
    width: int = 1280
    height: int = 720

    def _basis(self) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]]:
        cx, cy, cz = self.cam_pos
        lx, ly, lz = self.look_at
        fx, fy, fz = lx - cx, ly - cy, lz - cz
        fn = math.sqrt(fx * fx + fy * fy + fz * fz) or 1.0
        fwd = (fx / fn, fy / fn, fz / fn)

        # World up = (0, 0, 1)
        ux, uy, uz = 0.0, 0.0, 1.0
        # right = normalize(fwd x up)
        rx = fwd[1] * uz - fwd[2] * uy
        ry = fwd[2] * ux - fwd[0] * uz
        rz = fwd[0] * uy - fwd[1] * ux
        rn = math.sqrt(rx * rx + ry * ry + rz * rz) or 1.0
        right = (rx / rn, ry / rn, rz / rn)

        # true_up = right x fwd
        tx = right[1] * fwd[2] - right[2] * fwd[1]
        ty = right[2] * fwd[0] - right[0] * fwd[2]
        tz = right[0] * fwd[1] - right[1] * fwd[0]
        true_up = (tx, ty, tz)
        return right, true_up, fwd

    def project(self, x: float, y: float, z: float = 0.0) -> Optional[Tuple[float, float, float]]:
        """
        Project 3D world point (x, y, z) ft into image pixel (u, v, depth).
        Returns None if behind camera.
        """
        right, up, fwd = self._basis()
        dx = x - self.cam_pos[0]
        dy = y - self.cam_pos[1]
        dz = z - self.cam_pos[2]

        xc = dx * right[0] + dy * right[1] + dz * right[2]
        yc = dx * up[0] + dy * up[1] + dz * up[2]
        zc = dx * fwd[0] + dy * fwd[1] + dz * fwd[2]
        if zc <= 1.0:
            return None

        f = (self.height * 0.5) / math.tan(math.radians(self.fov_deg * 0.5))
        u = self.width * 0.5 + (xc / zc) * f
        v = self.height * 0.5 - (yc / zc) * f
        return (u, v, zc)

    def project_player_bbox(
        self,
        x: float,
        y: float,
        height_ft: float = 6.6,
        width_ft: float = 2.1,
    ) -> Optional[Tuple[float, float, float, float, float, float]]:
        """
        Project a 3D standing player at floor (x, y) into a 2D broadcast bounding box
        (x1, y1, x2, y2) and their ground-contact foot pixel (foot_u, foot_v).
        """
        foot = self.project(x, y, 0.0)
        head = self.project(x, y, height_ft)
        if foot is None or head is None:
            return None
        fu, fv, depth = foot
        hu, hv, _ = head
        box_h = max(14.0, abs(fv - hv))
        box_w = box_h * (width_ft / height_ft)
        x1 = fu - box_w * 0.5
        x2 = fu + box_w * 0.5
        y1 = min(hv, fv) - box_h * 0.04
        y2 = max(hv, fv)
        return (x1, y1, x2, y2, fu, fv)


def make_broadcast_camera(
    preset: str = "tv_sideline",
    ball_xy: Tuple[float, float] = (25.0, 22.0),
    zoom_factor: float = 1.0,
    width: int = 1280,
    height: int = 720,
) -> BroadcastCamera:
    """
    Create realistic NBA broadcast camera presets that dynamically pan & zoom with the ball.
    - tv_sideline: Classic elevated sideline TV broadcast camera (Chase Center main cam)
    - baseline_low: Low oblique baseline camera behind hoop
    - all22_high: High tactical coach/broadcast angle
    """
    bx, by = ball_xy
    if preset == "baseline_low":
        return BroadcastCamera(
            cam_pos=(25.0 + (bx - 25.0) * 0.12, -16.0, 14.5),
            look_at=(25.0 + (bx - 25.0) * 0.35, 22.0 + (by - 22.0) * 0.25, 2.5),
            fov_deg=50.0 / zoom_factor,
            width=width,
            height=height,
        )
    if preset == "all22_high":
        return BroadcastCamera(
            cam_pos=(25.0, 68.0, 48.0),
            look_at=(25.0 + (bx - 25.0) * 0.2, 18.0 + (by - 18.0) * 0.15, 0.0),
            fov_deg=44.0 / zoom_factor,
            width=width,
            height=height,
        )
    # Default: NBA TV Sideline Broadcast Camera (positioned off-sideline near midcourt, elevated ~34ft)
    # Note: In our coordinate system (x in [0,50] sideline-to-sideline, y in [0,47] baseline-to-halfcourt),
    # sideline camera sits outside x = -48 ft or x = 98 ft near y = 46 ft (halfcourt), panning smoothly!
    pan_y = 18.0 + (by - 20.0) * 0.42
    pan_x = 25.0 + (bx - 25.0) * 0.30
    return BroadcastCamera(
        cam_pos=(-44.0, 45.0, 34.0),
        look_at=(pan_x, pan_y, 1.5),
        fov_deg=36.0 / zoom_factor,
        width=width,
        height=height,
    )


def _solve_linear_system(A: List[List[float]], b: List[float]) -> Optional[List[float]]:
    """Gaussian elimination with partial pivoting for small dense systems (e.g. 8x8)."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[pivot][col]) < 1e-12:
            return None
        if pivot != col:
            M[col], M[pivot] = M[pivot], M[col]
        piv_val = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= piv_val
        for r in range(n):
            if r == col:
                continue
            factor = M[r][col]
            if abs(factor) > 1e-15:
                for j in range(col, n + 1):
                    M[r][j] -= factor * M[col][j]
    return [M[i][n] for i in range(n)]


def _normalize_points(pts: List[Tuple[float, float]]) -> Tuple[List[Tuple[float, float]], List[List[float]]]:
    """Hartley point normalization for numerically stable DLT homography estimation."""
    n = len(pts)
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    mean_d = sum(math.hypot(p[0] - mx, p[1] - my) for p in pts) / n
    s = math.sqrt(2.0) / max(mean_d, 1e-9)
    norm_pts = [((p[0] - mx) * s, (p[1] - my) * s) for p in pts]
    T = [
        [s, 0.0, -s * mx],
        [0.0, s, -s * my],
        [0.0, 0.0, 1.0],
    ]
    return norm_pts, T


def _mat3_mul(A: List[List[float]], B: List[List[float]]) -> List[List[float]]:
    return [
        [sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)]
        for i in range(3)
    ]


def invert_homography(H: List[List[float]]) -> Optional[List[List[float]]]:
    """Analytical 3x3 matrix inverse."""
    a, b, c = H[0]
    d, e, f = H[1]
    g, h, i = H[2]
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    if abs(det) < 1e-12:
        return None
    inv = [
        [(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det],
        [(f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det],
        [(d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det],
    ]
    return inv


def apply_homography(H: List[List[float]], x: float, y: float) -> Tuple[float, float]:
    """Apply 3x3 homography H to 2D point (x, y)."""
    w = H[2][0] * x + H[2][1] * y + H[2][2]
    if abs(w) < 1e-9:
        return (0.0, 0.0)
    ox = (H[0][0] * x + H[0][1] * y + H[0][2]) / w
    oy = (H[1][0] * x + H[1][1] * y + H[1][2]) / w
    return (ox, oy)


def compute_homography_dlt(
    src_pts: List[Tuple[float, float]],
    dst_pts: List[Tuple[float, float]],
) -> Optional[List[List[float]]]:
    """
    Compute 3x3 homography mapping src_pts -> dst_pts using Normalized DLT + Normal Equations.
    Requires at least 4 non-collinear point correspondences.
    """
    n = len(src_pts)
    if n < 4 or n != len(dst_pts):
        return None

    s_norm, Ts = _normalize_points(src_pts)
    d_norm, Td = _normalize_points(dst_pts)

    # Build A*h = b (fixing h33 = 1 in normalized coordinates) and solve via A^T A h = A^T b
    AtA = [[0.0] * 8 for _ in range(8)]
    Atb = [0.0] * 8

    for (x, y), (u, v) in zip(s_norm, d_norm):
        rows = [
            ([x, y, 1.0, 0.0, 0.0, 0.0, -u * x, -u * y], u),
            ([0.0, 0.0, 0.0, x, y, 1.0, -v * x, -v * y], v),
        ]
        for r_vec, rhs in rows:
            for i in range(8):
                ri = r_vec[i]
                if ri == 0.0:
                    continue
                Atb[i] += ri * rhs
                for j in range(i, 8):
                    AtA[i][j] += ri * r_vec[j]

    for i in range(8):
        for j in range(i):
            AtA[i][j] = AtA[j][i]
        AtA[i][i] += 1e-10  # tiny ridge for numerical stability

    h_vec = _solve_linear_system(AtA, Atb)
    if h_vec is None:
        return None

    Hn = [
        [h_vec[0], h_vec[1], h_vec[2]],
        [h_vec[3], h_vec[4], h_vec[5]],
        [h_vec[6], h_vec[7], 1.0],
    ]
    Td_inv = invert_homography(Td)
    if Td_inv is None:
        return None
    H = _mat3_mul(_mat3_mul(Td_inv, Hn), Ts)
    scale = H[2][2] if abs(H[2][2]) > 1e-9 else 1.0
    return [[H[r][c] / scale for c in range(3)] for r in range(3)]


def solve_homography_ransac(
    src_pts: List[Tuple[float, float]],
    dst_pts: List[Tuple[float, float]],
    reproj_thresh_ft: float = 1.2,
    max_iters: int = 80,
    seed: int = 7,
) -> Optional[List[List[float]]]:
    """
    Robust RANSAC Homography solver to reject false court keypoint detections
    (e.g. occluded baseline corner or noisy broadcast graphics).
    """
    n = len(src_pts)
    if n < 4:
        return None
    if n == 4:
        return compute_homography_dlt(src_pts, dst_pts)

    rng = random.Random(seed)
    best_inliers: List[int] = []
    best_H: Optional[List[List[float]]] = None
    indices = list(range(n))

    for _ in range(max_iters):
        sample = rng.sample(indices, 4)
        H_try = compute_homography_dlt(
            [src_pts[i] for i in sample],
            [dst_pts[i] for i in sample],
        )
        if H_try is None:
            continue
        inliers = []
        for i in range(n):
            px, py = apply_homography(H_try, src_pts[i][0], src_pts[i][1])
            if math.hypot(px - dst_pts[i][0], py - dst_pts[i][1]) <= reproj_thresh_ft:
                inliers.append(i)
        if len(inliers) > len(best_inliers):
            best_inliers = inliers
            best_H = H_try
            if len(best_inliers) == n:
                break

    if len(best_inliers) >= 4:
        refined = compute_homography_dlt(
            [src_pts[i] for i in best_inliers],
            [dst_pts[i] for i in best_inliers],
        )
        return refined or best_H
    return compute_homography_dlt(src_pts, dst_pts)
