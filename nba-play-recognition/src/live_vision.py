"""
Shared Live Broadcast Computer Vision Utilities (RTX 4060 Optimized).

Core improvements over naive 4-point optical flow:
1. PlayerMaskedCourtTracker:
   - Masks out all YOLO player bounding boxes and the bottom broadcast scoreboard bar.
   - Tracks 150-250 static background features (court lines, logos, floor markings) via
     bidirectional Lucas-Kanade optical flow + RANSAC 3x3 frame-to-frame Homography.
   - Chains H_cur_to_ref so players running across the paint NEVER drag court landmarks!
   - Includes scene-cut detection and ORB auto-relocalization.
2. JerseyClassifier + In-Court Top-5 Selection:
   - Scores every in-bounds player on Warriors jersey similarity (LAB/HSV) and filters referees,
     eliminating front-row fans and catching angled/running Warriors players reliably.
"""

from __future__ import annotations

from pathlib import Path
import json
from typing import Dict, List, Optional, Tuple

from .broadcast_pipeline import PlayerDetection
from .homography import COURT_LANDMARKS_FT, apply_homography, compute_homography_dlt
from .playbook import COURT_LENGTH, COURT_WIDTH, get_playbook, sample_waypoints


CALIBRATION_ORDER = [
    ("bl_paint_left", "1/5 Click LEFT Baseline Paint Corner (17, 0)", "1. 點擊「左側禁區底線角」(17, 0)"),
    ("bl_paint_right", "2/5 Click RIGHT Baseline Paint Corner (33, 0)", "2. 點擊「右側禁區底線角」(33, 0)"),
    ("elbow_left", "3/5 Click LEFT Free-Throw Elbow (17, 19)", "3. 點擊「左側罰球線肘區」(17, 19)"),
    ("elbow_right", "4/5 Click RIGHT Free-Throw Elbow (33, 19)", "4. 點擊「右側罰球線肘區」(33, 19)"),
    ("top_of_key_3pt", "5/5 Click TOP OF KEY 3PT Arc (25, 29) [Enter to skip]", "5. 點擊「弧頂三分線頂點」(25, 29) [可按 Enter 跳過]"),
]


class JerseyClassifier:
    """
    Scores how likely a detected person bbox is a Golden State Warriors player.
    Supports HSV presets (blue, gold, white) + interactive LAB sampling (hotkey 's').
    """

    def __init__(self, mode: str = "blue"):
        self.mode = mode
        self.custom_lab: Optional[Tuple[float, float, float]] = None

    def set_custom_sample(self, frame_bgr, x: int, y: int) -> None:
        import cv2
        import numpy as np

        h, w = frame_bgr.shape[:2]
        x1, x2 = max(0, x - 8), min(w, x + 8)
        y1, y2 = max(0, y - 8), min(h, y + 8)
        patch = frame_bgr[y1:y2, x1:x2]
        if patch.size == 0:
            return
        lab = cv2.cvtColor(patch, cv2.COLOR_BGR2LAB).reshape(-1, 3)
        med = np.median(lab, axis=0)
        self.custom_lab = (float(med[0]), float(med[1]), float(med[2]))
        print(f"[Jersey] 已鎖定自訂球衣顏色 LAB={tuple(round(v, 1) for v in self.custom_lab)}")

    def score_and_is_referee(self, frame_bgr, bbox) -> Tuple[float, bool]:
        """Return (warriors_jersey_ratio in [0,1], is_referee)."""
        import cv2
        import numpy as np

        h_img, w_img = frame_bgr.shape[:2]
        x1, y1, x2, y2 = [int(v) for v in bbox]
        bw, bh = x2 - x1, y2 - y1
        if bw < 8 or bh < 18:
            return 0.0, False

        # Upper-torso crop (18%..56% height, 22%..78% width)
        tx1 = max(0, x1 + int(bw * 0.22))
        tx2 = min(w_img, x1 + int(bw * 0.78))
        ty1 = max(0, y1 + int(bh * 0.18))
        ty2 = min(h_img, y1 + int(bh * 0.56))
        crop = frame_bgr[ty1:ty2, tx1:tx2]
        if crop.size == 0:
            return 0.0, False

        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)

        # Referee filter: NBA refs wear medium-gray shirt (low S, mid V)
        if self.mode != "white" and self.custom_lab is None:
            gray_mask = cv2.inRange(hsv, np.array([0, 0, 55]), np.array([180, 36, 158]))
            if float(np.count_nonzero(gray_mask)) / max(gray_mask.size, 1) > 0.55:
                return 0.0, True

        if self.custom_lab is not None:
            lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).astype(np.float32)
            target = np.array(self.custom_lab, dtype=np.float32)
            diff = lab - target
            dist = np.sqrt(0.35 * (diff[:, :, 0] ** 2) + diff[:, :, 1] ** 2 + diff[:, :, 2] ** 2)
            ratio = float(np.count_nonzero(dist < 25.0)) / max(dist.size, 1)
            return ratio, False

        if self.mode == "blue":
            # Covers both GSW Royal Blue and 75th Anniversary / Classic Dark Navy jerseys
            mask = cv2.inRange(hsv, np.array([92, 34, 22]), np.array([142, 255, 255]))
        elif self.mode == "gold":
            mask = cv2.inRange(hsv, np.array([15, 75, 80]), np.array([38, 255, 255]))
        elif self.mode == "black":
            # Covers GSW City Edition / "The Town" dark black jerseys (low V)
            mask = cv2.inRange(hsv, np.array([0, 0, 0]), np.array([180, 120, 62]))
        else:  # white
            mask = cv2.inRange(hsv, np.array([0, 0, 175]), np.array([180, 48, 255]))

        ratio = float(np.count_nonzero(mask)) / max(mask.size, 1)
        return ratio, False


def select_incourt_warriors(
    frame_bgr,
    raw_persons: List[Tuple[int, Tuple[float, float, float, float], float]],
    H_px_to_ft: Optional[List[List[float]]],
    jersey_clf: JerseyClassifier,
    court_margin_ft: float = 4.2,
    min_jersey_ratio: float = 0.08,
) -> List[PlayerDetection]:
    """
    Filter out fans/coaches outside the half-court using H_px_to_ft FIRST,
    then pick the top-5 in-court players matching Warriors jersey color.
    This prevents front-row fans from stealing slots and catches angled running players.
    """
    scored_incourt: List[Tuple[float, int, Tuple[float, float, float, float], float]] = []
    other_dets: List[PlayerDetection] = []

    for tid, bbox, conf in raw_persons:
        x1, y1, x2, y2 = bbox
        if H_px_to_ft is not None:
            fx, fy = apply_homography(H_px_to_ft, (x1 + x2) * 0.5, y2)
            if not (-court_margin_ft <= fx <= COURT_WIDTH + court_margin_ft and -court_margin_ft <= fy <= COURT_LENGTH + 10.0):
                continue  # Fan, bench, or camera operator outside half-court

        j_score, is_ref = jersey_clf.score_and_is_referee(frame_bgr, bbox)
        if is_ref:
            continue
        scored_incourt.append((j_score, tid, bbox, conf))

    # Sort descending by Warriors jersey score; up to 5 players above min_jersey_ratio are offense
    scored_incourt.sort(key=lambda item: item[0], reverse=True)
    result: List[PlayerDetection] = []
    offense_count = 0
    for j_score, tid, bbox, conf in scored_incourt:
        if offense_count < 5 and j_score >= min_jersey_ratio:
            result.append(PlayerDetection(tid, bbox, "offense", conf))
            offense_count += 1
        else:
            other_dets.append(PlayerDetection(tid, bbox, "defense", conf))

    result.extend(other_dets)
    return result


class PlayerMaskedCourtTracker:
    """
    Tracks NBA court perspective across live TV pans/zooms without players dragging keypoints:
    - Masks out all YOLO player boxes + bottom scoreboard bar before extracting/tracking features.
    - Tracks 180+ static court/arena background points via bidirectional LK + RANSAC Homography.
    - Chains H_ref_to_cur to transform the calibrated reference landmarks into every live frame.
    - Detects scene cuts and auto-relocalizes via ORB features when main broadcast view returns.
    """

    def __init__(self) -> None:
        import cv2
        import numpy as np

        self.orb = cv2.ORB_create(nfeatures=1500)
        self.bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=False)
        self.ref_gray = None
        self.ref_kp = None
        self.ref_des = None
        self.ref_hist = None
        self.ref_landmarks: Dict[str, Tuple[float, float]] = {}
        self.H_ref_to_cur = np.eye(3, dtype=np.float64)
        self.H_ref_px_to_ft: Optional[List[List[float]]] = None

        self.prev_gray = None
        self.prev_hist = None
        self.bg_pts = None
        self.state: str = "UNCALIBRATED"  # LOCKED | RELOCATING | SCENE_CUT | UNCALIBRATED
        self.frames_since_reloc: int = 0
        self.scene_cut_started_at: Optional[float] = None

    @staticmethod
    def _gray_hist(gray):
        import cv2

        hist = cv2.calcHist([gray], [0], None, [32], [0, 256])
        cv2.normalize(hist, hist)
        return hist

    @staticmethod
    def _build_static_mask(shape_hw: Tuple[int, int], player_bboxes: List[Tuple[float, float, float, float]]):
        import numpy as np

        h, w = shape_hw
        mask = np.full((h, w), 255, dtype=np.uint8)
        # Mask out top/bottom broadcast HUDs (bottom 15% scoreboard + top 8% overlay/play button)
        mask[int(h * 0.85):, :] = 0
        mask[:int(h * 0.06), :] = 0
        # Mask out all detected players with generous padding so moving legs/shadows are ignored
        for x1, y1, x2, y2 in player_bboxes:
            pad_x = max(10, int((x2 - x1) * 0.25))
            pad_y = max(10, int((y2 - y1) * 0.15))
            ix1 = max(0, int(x1) - pad_x)
            iy1 = max(0, int(y1) - pad_y)
            ix2 = min(w, int(x2) + pad_x)
            iy2 = min(h, int(y2) + pad_y)
            mask[iy1:iy2, ix1:ix2] = 0
        return mask

    def _detect_bg_points(self, gray, player_bboxes: List[Tuple[float, float, float, float]]):
        import cv2

        mask = self._build_static_mask(gray.shape[:2], player_bboxes)
        pts = cv2.goodFeaturesToTrack(
            gray,
            maxCorners=260,
            qualityLevel=0.015,
            minDistance=14,
            mask=mask,
            blockSize=7,
        )
        return pts

    def initialize(
        self,
        frame_bgr,
        landmarks: Dict[str, Tuple[float, float]],
        player_bboxes: Optional[List[Tuple[float, float, float, float]]] = None,
    ) -> None:
        import cv2
        import numpy as np

        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        bboxes = player_bboxes or []
        static_mask = self._build_static_mask(gray.shape[:2], bboxes)

        self.ref_gray = gray.copy()
        self.ref_hist = self._gray_hist(gray)
        self.ref_landmarks = dict(landmarks)
        self.ref_kp, self.ref_des = self.orb.detectAndCompute(self.ref_gray, static_mask)
        self.H_ref_to_cur = np.eye(3, dtype=np.float64)

        src_px = [landmarks[k] for k in landmarks if k in COURT_LANDMARKS_FT]
        dst_ft = [COURT_LANDMARKS_FT[k] for k in landmarks if k in COURT_LANDMARKS_FT]
        self.H_ref_px_to_ft = compute_homography_dlt(src_px, dst_ft)

        self.prev_gray = gray
        self.prev_hist = self.ref_hist
        self.bg_pts = self._detect_bg_points(gray, bboxes)
        self.state = "LOCKED"
        self.frames_since_reloc = 0
        self.scene_cut_started_at = None

    def current_homography_px_to_ft(self) -> Optional[List[List[float]]]:
        """Compute current frame pixel -> court feet homography directly from H_ref_px_to_ft @ inv(H_ref_to_cur)."""
        import numpy as np

        if self.H_ref_px_to_ft is None:
            return None
        try:
            H_cur_to_ref = np.linalg.inv(self.H_ref_to_cur)
        except np.linalg.LinAlgError:
            return None
        H_ref = np.array(self.H_ref_px_to_ft, dtype=np.float64)
        H_cur = H_ref @ H_cur_to_ref
        if abs(H_cur[2, 2]) > 1e-9:
            H_cur = H_cur / H_cur[2, 2]
        return H_cur.tolist()

    def _project_ref_landmarks(self, shape_hw: Tuple[int, int]) -> Dict[str, Tuple[float, float]]:
        import cv2
        import numpy as np

        h, w = shape_hw
        names = list(self.ref_landmarks.keys())
        pts = np.float32([self.ref_landmarks[k] for k in names]).reshape(-1, 1, 2)
        warped = cv2.perspectiveTransform(pts, self.H_ref_to_cur)
        out: Dict[str, Tuple[float, float]] = {}
        for i, name in enumerate(names):
            ux, vy = float(warped[i, 0, 0]), float(warped[i, 0, 1])
            if -0.8 * w <= ux <= 1.8 * w and -0.8 * h <= vy <= 1.8 * h:
                out[name] = (ux, vy)
        return out

    def _try_orb_relocalize(
        self, gray, player_bboxes: List[Tuple[float, float, float, float]]
    ) -> Optional[Dict[str, Tuple[float, float]]]:
        import cv2
        import numpy as np

        if self.ref_des is None or not self.ref_landmarks:
            return None
        static_mask = self._build_static_mask(gray.shape[:2], player_bboxes)
        kp2, des2 = self.orb.detectAndCompute(gray, static_mask)
        if des2 is None or len(kp2) < 20:
            return None

        matches = self.bf.knnMatch(self.ref_des, des2, k=2)
        good = []
        for pair in matches:
            if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance:
                good.append(pair[0])
        if len(good) < 18:
            return None

        src = np.float32([self.ref_kp[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
        dst = np.float32([kp2[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
        H_img, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
        if H_img is None or mask is None or int(mask.sum()) < 16:
            return None

        # Sanity check determinant to prevent degenerate warps
        det = float(np.linalg.det(H_img[:2, :2]))
        if not (0.25 <= det <= 4.0):
            return None

        self.H_ref_to_cur = H_img
        recovered = self._project_ref_landmarks(gray.shape[:2])
        if len(recovered) < 4:
            return None
        return recovered

    def update(
        self,
        frame_bgr,
        now_sec: float,
        player_bboxes: Optional[List[Tuple[float, float, float, float]]] = None,
    ) -> Tuple[Dict[str, Tuple[float, float]], str]:
        import cv2
        import numpy as np

        bboxes = player_bboxes or []
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        hist = self._gray_hist(gray)

        # 1. Scene-cut detection via grayscale histogram correlation
        if self.prev_hist is not None:
            corr = float(cv2.compareHist(self.prev_hist, hist, cv2.HISTCMP_CORREL))
            if corr < 0.70:
                self.state = "SCENE_CUT"
                if self.scene_cut_started_at is None:
                    self.scene_cut_started_at = now_sec

        # 2. If in SCENE_CUT or RELOCATING, try ORB relocalization every 3 frames
        if self.state in ("SCENE_CUT", "RELOCATING"):
            self.frames_since_reloc += 1
            if self.frames_since_reloc % 3 == 0:
                recovered = self._try_orb_relocalize(gray, bboxes)
                if recovered is not None:
                    self.state = "LOCKED"
                    self.scene_cut_started_at = None
                    self.bg_pts = self._detect_bg_points(gray, bboxes)
                    self.prev_gray = gray
                    self.prev_hist = hist
                    return recovered, self.state
            self.prev_gray = gray
            self.prev_hist = hist
            return {}, self.state

        # 3. Track 150-250 static background features (masked away from all players!)
        if self.bg_pts is None or len(self.bg_pts) < 60:
            self.bg_pts = self._detect_bg_points(self.prev_gray, bboxes)

        lk_params = dict(
            winSize=(21, 21),
            maxLevel=3,
            criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03),
        )
        if self.bg_pts is not None and len(self.bg_pts) >= 12:
            next_pts, st_fwd, _ = cv2.calcOpticalFlowPyrLK(self.prev_gray, gray, self.bg_pts, None, **lk_params)
            back_pts, st_bwd, _ = cv2.calcOpticalFlowPyrLK(gray, self.prev_gray, next_pts, None, **lk_params)

            src_good = []
            dst_good = []
            static_mask = self._build_static_mask(gray.shape[:2], bboxes)
            h, w = gray.shape[:2]
            if next_pts is not None and back_pts is not None:
                for i in range(len(self.bg_pts)):
                    if st_fwd[i][0] == 1 and st_bwd[i][0] == 1:
                        fb_err = float(np.linalg.norm(self.bg_pts[i][0] - back_pts[i][0]))
                        nx, ny = float(next_pts[i][0][0]), float(next_pts[i][0][1])
                        if fb_err < 1.8 and 0 <= int(nx) < w and 0 <= int(ny) < h:
                            if static_mask[int(ny), int(nx)] > 0:
                                src_good.append(self.bg_pts[i][0])
                                dst_good.append(next_pts[i][0])

            if len(src_good) >= 12:
                src_arr = np.float32(src_good).reshape(-1, 1, 2)
                dst_arr = np.float32(dst_good).reshape(-1, 1, 2)
                H_step, mask = cv2.findHomography(src_arr, dst_arr, cv2.RANSAC, 2.5)
                inliers = int(mask.sum()) if mask is not None else 0
                if H_step is not None and inliers >= 10:
                    det = float(np.linalg.det(H_step[:2, :2]))
                    if 0.75 <= det <= 1.35:
                        self.H_ref_to_cur = H_step @ self.H_ref_to_cur
                        self.H_ref_to_cur /= self.H_ref_to_cur[2, 2]
                        # Keep inlier points; refresh if count drops below 90
                        if inliers < 90:
                            self.bg_pts = self._detect_bg_points(gray, bboxes)
                        else:
                            inlier_dst = [dst_good[i] for i in range(len(dst_good)) if mask[i][0] == 1]
                            self.bg_pts = np.float32(inlier_dst).reshape(-1, 1, 2)
                        self.prev_gray = gray
                        self.prev_hist = hist
                        self.state = "LOCKED"
                        return self._project_ref_landmarks(gray.shape[:2]), self.state

        # Fallback to ORB relocalization if LK step failed
        self.state = "RELOCATING"
        if self.scene_cut_started_at is None:
            self.scene_cut_started_at = now_sec
        self.prev_gray = gray
        self.prev_hist = hist
        return {}, self.state


def select_start_frame(cap, video_fps: float = 30.0):
    """
    Interactive video scrubber to skip YouTube intros, title cards, or replays
    before jersey sampling and 4-point court calibration.

    Controls:
      Space : Play / Pause
      d     : Forward +1s
      f     : Forward +5s
      a     : Rewind -1s
      Enter : Confirm current frame as start frame
      Esc/q : Skip this video (returns None)
    """
    import cv2

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cur_idx = 0
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    ok, frame = cap.read()
    if not ok:
        return None

    playing = False
    win = "Select Start Frame ([Space]Play [D]+1s [F]+5s [A]-1s [Enter]Confirm [Esc]Skip)"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)

    print("\n=== 選擇戰術起始畫面（可跳過片頭 Logo） ===")
    print("  [Space] 播放/暫停 | [D] +1秒 | [F] +5秒 | [A] -1秒 | [Enter] 鎖定此畫面開始校準 | [Esc] 跳過此片")

    while True:
        display = frame.copy()
        t_sec = cur_idx / max(video_fps, 1.0)
        tot_sec = total_frames / max(video_fps, 1.0) if total_frames > 0 else 0.0
        h_img, w_img = display.shape[:2]
        cv2.rectangle(display, (12, 12), (min(w_img - 12, 760), 62), (15, 20, 28), -1)
        cv2.putText(
            display,
            f"t={t_sec:.1f}s / {tot_sec:.1f}s | [Space]Play [D]+1s [F]+5s [A]-1s [Enter]Start [Esc]Skip",
            (20, 44),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.50,
            (60, 220, 255),
            1,
            cv2.LINE_AA,
        )
        cv2.imshow(win, display)

        wait_ms = max(1, int(1000.0 / max(video_fps, 15.0))) if playing else 25
        key = cv2.waitKey(wait_ms) & 0xFF

        if key == 13:  # Enter -> confirm this frame
            cv2.destroyWindow(win)
            return frame
        if key in (27, ord("q")):  # Esc or q -> skip video
            cv2.destroyWindow(win)
            return None
        if key == ord(" "):
            playing = not playing
        elif key in (ord("d"), ord("f"), ord("a")):
            playing = False
            delta_s = 1.0 if key == ord("d") else (5.0 if key == ord("f") else -1.0)
            target = max(0, cur_idx + int(round(delta_s * video_fps)))
            if total_frames > 0:
                target = min(total_frames - 2, target)
            cap.set(cv2.CAP_PROP_POS_FRAMES, target)
            ok_s, f_s = cap.read()
            if ok_s:
                frame = f_s
                cur_idx = target
        elif playing:
            ok_n, f_n = cap.read()
            if ok_n:
                frame = f_n
                cur_idx += 1
            else:
                playing = False


def interactive_court_calibration(frame_bgr, flip_x: bool = False) -> Dict[str, Tuple[float, float]]:
    """Let user click 4-5 court landmarks on the current broadcast frame."""
    import cv2

    pts: Dict[str, Tuple[float, float]] = {}
    idx = 0

    def on_mouse(event, x, y, flags, param):
        nonlocal idx
        if event == cv2.EVENT_LBUTTONDOWN and idx < len(CALIBRATION_ORDER):
            name, _, _ = CALIBRATION_ORDER[idx]
            pts[name] = (float(x), float(y))
            idx += 1

    win = "GSW Live Calibration (Click 4-5 Court Landmarks)"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(win, cv2.WND_PROP_TOPMOST, 1)
    cv2.setMouseCallback(win, on_mouse)

    print("\n=== 球場校準開始（請在彈出的視窗依序點擊） ===")
    for _, _, zh_prompt in CALIBRATION_ORDER:
        print(f"  {zh_prompt}")

    while idx < len(CALIBRATION_ORDER):
        display = frame_bgr.copy()
        _, en_prompt, _ = CALIBRATION_ORDER[idx]
        cv2.rectangle(display, (12, 12), (min(display.shape[1] - 12, 820), 58), (15, 20, 30), -1)
        cv2.putText(display, en_prompt, (22, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.68, (60, 215, 255), 2, cv2.LINE_AA)
        for name, (px, py) in pts.items():
            cv2.circle(display, (int(px), int(py)), 6, (0, 230, 120), -1)
            cv2.putText(display, name, (int(px) + 8, int(py) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        cv2.imshow(win, display)
        key = cv2.waitKey(20) & 0xFF
        if key == 13 and len(pts) >= 4:  # Enter
            break
        if key == 27:  # Esc
            break

    cv2.destroyWindow(win)
    if flip_x:
        swap_map = {
            "bl_paint_left": "bl_paint_right",
            "bl_paint_right": "bl_paint_left",
            "elbow_left": "elbow_right",
            "elbow_right": "elbow_left",
        }
        pts = {swap_map.get(k, k): v for k, v in pts.items()}
    return pts


def interactive_jersey_sample(frame_bgr, classifier: JerseyClassifier) -> None:
    """Let user click once on a Warriors player's jersey to lock exact LAB color."""
    import cv2

    clicked = {"done": False}

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            classifier.set_custom_sample(frame_bgr, x, y)
            clicked["done"] = True

    win = "Click a Warriors Player Jersey (Esc to cancel)"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.setMouseCallback(win, on_mouse)
    display = frame_bgr.copy()
    cv2.rectangle(display, (12, 12), (620, 54), (15, 20, 30), -1)
    cv2.putText(
        display,
        "Click directly on a Warriors player's torso jersey",
        (22, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.64,
        (60, 215, 255),
        2,
        cv2.LINE_AA,
    )
    while not clicked["done"]:
        cv2.imshow(win, display)
        if (cv2.waitKey(20) & 0xFF) == 27:
            break
    cv2.destroyWindow(win)


class AutoCourtDetector:
    """
    Zero-click automatic NBA half-court detector powered by YOLO11n-Pose (`models/nba_court_pose.pt`).
    Directly predicts the 4 canonical NBA paint corners (bl_paint_left, bl_paint_right, elbow_left,
    elbow_right) on both LEFT-basket and RIGHT-basket TV sideline views, with EMA smoothing to
    eliminate frame-to-frame jitter.
    """

    KP_NAMES = ("bl_paint_left", "bl_paint_right", "elbow_left", "elbow_right")

    def __init__(
        self,
        model_path: str = "models/nba_court_pose.pt",
        device: int | str = 0,
        half: bool = True,
        conf: float = 0.25,
        ema_alpha: float = 0.45,
    ):
        from ultralytics import YOLO

        self.model = YOLO(model_path)
        self.device = device
        self.half = half
        self.conf = conf
        self.ema_alpha = ema_alpha
        self.smoothed_kp: Optional[Dict[str, Tuple[float, float]]] = None
        self.state: str = "SEARCHING"
        self.lost_since: Optional[float] = None
        self.scene_cut_started_at: Optional[float] = None
        self.camera_jumped: bool = False
        self.last_H_px_to_ft: Optional[List[List[float]]] = None

    def current_homography_px_to_ft(self) -> Optional[List[List[float]]]:
        return self.last_H_px_to_ft

    def update(
        self,
        frame_bgr,
        now_sec: float,
        player_bboxes: Optional[List[Tuple[float, float, float, float]]] = None,
    ) -> Tuple[Dict[str, Tuple[float, float]], str]:
        import math

        res = self.model.predict(
            frame_bgr,
            imgsz=640,
            conf=self.conf,
            device=self.device,
            half=self.half,
            verbose=False,
        )
        if not res or res[0].keypoints is None or len(res[0].keypoints.xy) == 0:
            self.state = "SEARCHING"
            if self.scene_cut_started_at is None:
                self.scene_cut_started_at = now_sec
            self.smoothed_kp = None
            return {}, self.state

        xy = res[0].keypoints.xy[0].cpu().numpy()
        kp_conf = res[0].keypoints.conf[0].cpu().numpy() if res[0].keypoints.conf is not None else [1.0] * 4
        if len(xy) < 4 or min(float(c) for c in kp_conf[:4]) < 0.35:
            self.state = "SEARCHING"
            if self.scene_cut_started_at is None:
                self.scene_cut_started_at = now_sec
            return {}, self.state

        raw_kp = {self.KP_NAMES[i]: (float(xy[i][0]), float(xy[i][1])) for i in range(4)}

        # Geometric sanity check: paint width & length in pixels must be non-degenerate
        d_bl = math.hypot(raw_kp["bl_paint_left"][0] - raw_kp["bl_paint_right"][0],
                          raw_kp["bl_paint_left"][1] - raw_kp["bl_paint_right"][1])
        d_len = math.hypot(raw_kp["bl_paint_left"][0] - raw_kp["elbow_left"][0],
                           raw_kp["bl_paint_left"][1] - raw_kp["elbow_left"][1])
        if d_bl < 45.0 or d_len < 60.0:
            self.state = "SEARCHING"
            return {}, self.state

        # Smooth keypoints (reset EMA on jitter, only flag camera_jumped on true left<->right cut)
        self.camera_jumped = False
        if self.smoothed_kp is not None:
            dists = [
                math.hypot(raw_kp[k][0] - self.smoothed_kp[k][0], raw_kp[k][1] - self.smoothed_kp[k][1])
                for k in self.KP_NAMES
            ]
            max_jump = max(dists)
            mean_jump = sum(dists) / len(dists)
            if mean_jump > 260.0:
                self.smoothed_kp = raw_kp
                self.camera_jumped = True
            elif max_jump > 140.0:
                self.smoothed_kp = raw_kp
            else:
                a = self.ema_alpha
                self.smoothed_kp = {
                    k: (a * raw_kp[k][0] + (1.0 - a) * self.smoothed_kp[k][0],
                        a * raw_kp[k][1] + (1.0 - a) * self.smoothed_kp[k][1])
                    for k in self.KP_NAMES
                }
        else:
            self.smoothed_kp = raw_kp

        src_px = [self.smoothed_kp[k] for k in self.KP_NAMES]
        dst_ft = [COURT_LANDMARKS_FT[k] for k in self.KP_NAMES]
        H = compute_homography_dlt(src_px, dst_ft)
        if H is None:
            self.state = "SEARCHING"
            return {}, self.state

        self.last_H_px_to_ft = H
        self.state = "LOCKED"
        self.scene_cut_started_at = None
        return dict(self.smoothed_kp), self.state


def load_play_diagrams(train_dir: str = "train") -> Dict[str, List[List[Tuple[float, float]]]]:
    """
    Build canonical 5-player movement diagrams (each play -> 5 paths of 17 (x, y) ft points)
    for BOTH built-in playbook sets AND custom user-trained plays in `train/<play>/*.json`
    (such as `split_action`, `thumb_out`, and any future plays).
    """
    diagrams: Dict[str, List[List[Tuple[float, float]]]] = {}

    # 1. Built-in playbook templates + user's official 4 custom play diagrams
    from .custom_diagrams import get_custom_diagrams

    for play in get_playbook():
        paths = []
        for r in range(5):
            paths.append([sample_waypoints(play.waypoints[r], k / 16.0) for k in range(17)])
        diagrams[play.id] = paths

    for cid, play in get_custom_diagrams().items():
        paths = []
        for r in range(5):
            paths.append([sample_waypoints(play.waypoints[r], k / 16.0) for k in range(17)])
        diagrams[cid] = paths

    # 2. Auto-build smoothed canonical movement diagram ONLY for extra custom plays not in official diagrams
    root = Path(train_dir)
    if root.exists():
        for play_dir in sorted([d for d in root.iterdir() if d.is_dir()]):
            play_id = play_dir.name
            if play_id in diagrams:
                continue
            jsons = sorted(play_dir.glob("*.json"))
            if not jsons:
                continue
            # Pick the clip with median length for cleanest representative movement
            loaded = []
            for jp in jsons:
                try:
                    data = json.load(open(jp, encoding="utf-8"))
                    frs = data.get("frames", [])
                    if len(frs) >= 12:
                        loaded.append(frs)
                except Exception:
                    pass
            if not loaded:
                continue
            loaded.sort(key=len)
            rep = loaded[len(loaded) // 2]
            n = len(rep)
            # Sample 17 evenly spaced points and apply gentle moving-average smoothing
            raw_paths: List[List[Tuple[float, float]]] = [[] for _ in range(5)]
            for k in range(17):
                idx = int(round(k * (n - 1) / 16.0))
                for r in range(5):
                    px, py = rep[idx]["players"][r]
                    raw_paths[r].append((float(px), float(py)))
            smooth_paths: List[List[Tuple[float, float]]] = []
            for r in range(5):
                sp: List[Tuple[float, float]] = []
                for k in range(17):
                    lo, hi = max(0, k - 1), min(16, k + 1)
                    mx = sum(raw_paths[r][j][0] for j in range(lo, hi + 1)) / (hi - lo + 1)
                    my = sum(raw_paths[r][j][1] for j in range(lo, hi + 1)) / (hi - lo + 1)
                    sp.append((mx, my))
                smooth_paths.append(sp)
            diagrams[play_id] = smooth_paths

    return diagrams


def draw_court_wireframe(frame_bgr, H_inv) -> None:
    """Draw 3D projected half-court wireframe so user can verify Homography lock visually."""
    import cv2

    if H_inv is None:
        return
    h, w = frame_bgr.shape[:2]

    def proj(x: float, y: float) -> Optional[Tuple[int, int]]:
        u, v = apply_homography(H_inv, x, y)
        if -w <= u <= 2 * w and -h <= v <= 2 * h:
            return (int(u), int(v))
        return None

    segments = [
        ((0.0, 0.0), (50.0, 0.0)),
        ((17.0, 0.0), (17.0, 19.0)),
        ((33.0, 0.0), (33.0, 19.0)),
        ((17.0, 19.0), (33.0, 19.0)),
        ((3.0, 0.0), (3.0, 14.0)),
        ((47.0, 0.0), (47.0, 14.0)),
    ]
    for p1, p2 in segments:
        q1, q2 = proj(*p1), proj(*p2)
        if q1 and q2:
            cv2.line(frame_bgr, q1, q2, (80, 235, 190), 2, cv2.LINE_AA)


def draw_mini_court_radar(frame_bgr, out, playbook_by_id, play_diagrams: Optional[Dict] = None) -> None:
    """Draw a semi-transparent 2D half-court tactical radar + Player Movement Diagram when CONFIRMED."""
    import cv2

    _, w_img = frame_bgr.shape[:2]
    rw, rh = 240, 226
    x0 = w_img - rw - 16
    y0 = 16
    if x0 < 460:
        return

    overlay = frame_bgr.copy()
    cv2.rectangle(overlay, (x0, y0), (x0 + rw, y0 + rh), (16, 22, 32), -1)
    cv2.addWeighted(overlay, 0.84, frame_bgr, 0.16, 0, frame_bgr)
    cv2.rectangle(frame_bgr, (x0, y0), (x0 + rw, y0 + rh), (75, 95, 125), 1)

    def ft_to_radar(fx: float, fy: float) -> Tuple[int, int]:
        rx = x0 + int((fx / COURT_WIDTH) * rw)
        ry = y0 + int((fy / COURT_LENGTH) * rh)
        return rx, ry

    # Half-court lines (paint, hoop, 3pt corners)
    cv2.rectangle(frame_bgr, ft_to_radar(17, 0), ft_to_radar(33, 19), (75, 95, 120), 1)
    cv2.circle(frame_bgr, ft_to_radar(25, 4.75), 5, (60, 140, 255), 1)
    cv2.line(frame_bgr, ft_to_radar(3, 0), ft_to_radar(3, 14), (65, 82, 105), 1)
    cv2.line(frame_bgr, ft_to_radar(47, 0), ft_to_radar(47, 14), (65, 82, 105), 1)

    # Confirmed Play Movement Diagram (球員跑動圖)
    step = out.step if out else None
    if step and step.status == "CONFIRMED" and step.confirmed_play_id:
        pid = step.confirmed_play_id
        paths = None
        if play_diagrams and pid in play_diagrams:
            paths = play_diagrams[pid]
        elif pid in playbook_by_id:
            play = playbook_by_id[pid]
            paths = [[sample_waypoints(play.waypoints[r], k / 16.0) for k in range(17)] for r in range(5)]

        if paths is not None:
            role_colors = [(55, 220, 255), (90, 240, 140), (255, 195, 70), (255, 120, 180), (190, 160, 255)]
            for r, path in enumerate(paths):
                col = role_colors[r % len(role_colors)]
                pts = []
                for x, y in path:
                    if step.confirmed_mirrored:
                        x = COURT_WIDTH - x
                    pts.append(ft_to_radar(x, y))
                # Draw smooth path + arrowhead at end + numbered circle at start
                for i in range(len(pts) - 2):
                    cv2.line(frame_bgr, pts[i], pts[i + 1], col, 2, cv2.LINE_AA)
                if len(pts) >= 2:
                    cv2.arrowedLine(frame_bgr, pts[-2], pts[-1], col, 2, cv2.LINE_AA, tipLength=0.45)
                    cv2.circle(frame_bgr, pts[0], 7, col, -1, cv2.LINE_AA)
                    cv2.putText(
                        frame_bgr, str(r + 1), (pts[0][0] - 4, pts[0][1] + 4),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.36, (12, 18, 26), 1, cv2.LINE_AA
                    )
            cv2.putText(
                frame_bgr,
                f"DIAGRAM: {step.confirmed_play_name_en}",
                (x0 + 8, y0 + rh - 8),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.38,
                (70, 235, 140),
                1,
                cv2.LINE_AA,
            )

    # Live reconstructed Warriors players & ball
    if out and out.reconstructed_offense_ft:
        for i, (px, py) in enumerate(out.reconstructed_offense_ft):
            color = (44, 210, 255) if i == out.reconstructed_holder else (255, 165, 40)
            cv2.circle(frame_bgr, ft_to_radar(px, py), 5, color, -1, cv2.LINE_AA)
            cv2.circle(frame_bgr, ft_to_radar(px, py), 5, (255, 255, 255), 1, cv2.LINE_AA)


def draw_ar_hud(
    frame_bgr,
    out,
    playbook_by_id,
    tracker_state: str,
    fps: float,
    gpu_label: str,
    paused: bool,
    model_tag: str = "DTW",
    play_diagrams: Optional[Dict] = None,
) -> None:
    """Draw live Broadcast AR floor arrows (via H^-1), court wireframe, HUD, and 2D radar."""
    import cv2

    step = out.step if out else None
    H_inv = out.homography_ft_to_px if out else None

    if tracker_state == "LOCKED" and H_inv is not None:
        draw_court_wireframe(frame_bgr, H_inv)

    if tracker_state == "LOCKED" and step and step.status == "CONFIRMED" and step.confirmed_play_id and H_inv is not None:
        pid = step.confirmed_play_id
        paths = None
        if play_diagrams and pid in play_diagrams:
            paths = play_diagrams[pid]
        elif pid in playbook_by_id:
            play = playbook_by_id[pid]
            paths = [[sample_waypoints(play.waypoints[r], k / 16.0) for k in range(17)] for r in range(5)]
        if paths is not None:
            for path in paths:
                pts_px = []
                for x, y in path:
                    if step.confirmed_mirrored:
                        x = COURT_WIDTH - x
                    u, v = apply_homography(H_inv, x, y)
                    pts_px.append((int(u), int(v)))
                for i in range(len(pts_px) - 2):
                    cv2.line(frame_bgr, pts_px[i], pts_px[i + 1], (44, 199, 255), 3, cv2.LINE_AA)
                if len(pts_px) >= 2:
                    cv2.arrowedLine(frame_bgr, pts_px[-2], pts_px[-1], (44, 199, 255), 3, cv2.LINE_AA, tipLength=0.35)

    overlay = frame_bgr.copy()
    cv2.rectangle(overlay, (16, 16), (452, 224), (15, 20, 28), -1)
    cv2.addWeighted(overlay, 0.80, frame_bgr, 0.20, 0, frame_bgr)
    cv2.rectangle(frame_bgr, (16, 16), (452, 224), (65, 82, 105), 1)

    state_color = (70, 220, 120) if tracker_state == "LOCKED" else (60, 175, 255)
    status_badge = "PAUSED" if paused else tracker_state
    cv2.putText(
        frame_bgr,
        f"{gpu_label} | {model_tag} | {fps:.1f} FPS | {status_badge}",
        (26, 38),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.44,
        state_color,
        1,
        cv2.LINE_AA,
    )

    if tracker_state != "LOCKED":
        cv2.putText(
            frame_bgr,
            "Scene cut / Camera lost - Auto-relocalizing...",
            (26, 78),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.54,
            (60, 195, 255),
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            frame_bgr,
            "Press 'c' to recalibrate manually if angle changed",
            (26, 110),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.46,
            (200, 210, 225),
            1,
            cv2.LINE_AA,
        )
    elif step is None:
        n_found = len(out.reconstructed_offense_ft) if out else 0
        cv2.putText(
            frame_bgr,
            f"Waiting for 5 GSW players in half-court ({n_found}/5)...",
            (26, 78),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (220, 225, 235),
            2,
            cv2.LINE_AA,
        )
    else:
        status_color = (
            (70, 220, 120)
            if step.status == "CONFIRMED"
            else (44, 199, 255)
            if step.status == "INCOMPLETE"
            else (245, 165, 65)
        )
        side_tag = " [L->R]" if step.confirmed_mirrored else ""
        title = (
            f"CONFIRMED: {step.confirmed_play_name_en}{side_tag}"
            if step.status == "CONFIRMED"
            else "INCOMPLETE PLAY - Top Candidates"
            if step.status == "INCOMPLETE"
            else f"DEVELOPING: {step.candidates[0].name_en}"
        )
        cv2.putText(frame_bgr, title, (26, 72), cv2.FONT_HERSHEY_SIMPLEX, 0.56, status_color, 2, cv2.LINE_AA)

        for i, c in enumerate(step.candidates[:3]):
            y = 104 + i * 34
            pct = int(c.probability * 100)
            prog = int(c.matched_progress * 100)
            cv2.putText(
                frame_bgr,
                f"{i + 1}. {c.name_en} ({pct}% | prog {prog}%)",
                (26, y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.47,
                (235, 240, 248),
                1,
                cv2.LINE_AA,
            )
            bar_w = int(390 * c.probability)
            cv2.rectangle(frame_bgr, (26, y + 6), (416, y + 13), (45, 55, 70), -1)
            cv2.rectangle(
                frame_bgr,
                (26, y + 6),
                (26 + bar_w, y + 13),
                status_color if i == 0 else (140, 155, 175),
                -1,
            )

    cv2.putText(
        frame_bgr,
        "[r]Reset  [c]Calib  [s]Jersey  [f]Flip  [p]Pause  [q]Quit",
        (26, 214),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.41,
        (165, 178, 195),
        1,
        cv2.LINE_AA,
    )

    draw_mini_court_radar(frame_bgr, out, playbook_by_id, play_diagrams=play_diagrams)
