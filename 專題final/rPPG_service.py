import time
import numpy as np
import cv2

try:
    from scipy.signal import butter, filtfilt, detrend
    HAS_SCIPY = True
except ImportError:
    HAS_SCIPY = False


class RPPGService:
    """
    非接觸式視覺心率估測服務 (rPPG)
    - 支援 YOLOv8-pose 臉部關鍵點 (0:鼻, 1:左眼, 2:右眼, 3:左耳, 4:右耳) 動態鎖定額頭 ROI
    - 自動追蹤實際影格時間戳記計算真實採樣率 (FPS)，避免網頁串流與本機 FPS 落差
    - 使用 POS (Plane-Orthogonal-to-Skin) 色差投影 + 去趨勢化 + 帶通濾波 (0.75~3.0 Hz) + FFT 估算 BPM
    """

    def __init__(self, window_size=150, min_frames=60):
        self.window_size = window_size
        self.min_frames = min_frames
        self.buffer = []       # 儲存 [R, G, B] 均值
        self.timestamps = []   # 對應每一幀的時間戳記 (秒)
        self.current_hr = 0
        self.last_roi_box = None  # (x1, y1, x2, y2) 方便外部除錯或繪製

    def extract_roi_mean(self, frame, face_landmarks=None):
        """
        根據臉部關鍵點動態擷取額頭區域 RGB 均值。
        face_landmarks 可傳入 YOLOv8-pose 的 (17, 3) numpy array，若無有效臉部點則退回中央上方預設區。
        """
        h, w, _ = frame.shape
        x1, y1, x2, y2 = int(w * 0.4), int(h * 0.1), int(w * 0.6), int(h * 0.2)

        if face_landmarks is not None and len(face_landmarks) >= 5:
            kps = np.asarray(face_landmarks)
            nose = kps[0]
            l_eye, r_eye = kps[1], kps[2]
            l_ear, r_ear = kps[3], kps[4]

            # 判斷雙眼置信度是否足夠
            if l_eye[2] > 0.4 and r_eye[2] > 0.4:
                eye_cx = (l_eye[0] + r_eye[0]) / 2.0
                eye_cy = (l_eye[1] + r_eye[1]) / 2.0
                eye_dist = max(float(np.hypot(l_eye[0] - r_eye[0], l_eye[1] - r_eye[1])), 16.0)

                # 額頭位於雙眼中心正上方約 0.35~1.05 倍眼距處
                box_w = eye_dist * 1.1
                box_h = eye_dist * 0.65
                rx1 = int(max(0, eye_cx - box_w / 2.0))
                rx2 = int(min(w, eye_cx + box_w / 2.0))
                ry1 = int(max(0, eye_cy - eye_dist * 1.05))
                ry2 = int(min(h, eye_cy - eye_dist * 0.35))
                if rx2 - rx1 >= 8 and ry2 - ry1 >= 6:
                    x1, y1, x2, y2 = rx1, ry1, rx2, ry2
            elif nose[2] > 0.4 and (l_ear[2] > 0.3 or r_ear[2] > 0.3):
                # 備援：僅看到鼻子與單側耳朵時推估額頭位置
                ear_x = l_ear[0] if l_ear[2] >= r_ear[2] else r_ear[0]
                span = max(abs(nose[0] - ear_x), 24.0)
                rx1 = int(max(0, nose[0] - span * 0.6))
                rx2 = int(min(w, nose[0] + span * 0.6))
                ry1 = int(max(0, nose[1] - span * 1.3))
                ry2 = int(min(h, nose[1] - span * 0.5))
                if rx2 - rx1 >= 8 and ry2 - ry1 >= 6:
                    x1, y1, x2, y2 = rx1, ry1, rx2, ry2

        self.last_roi_box = (x1, y1, x2, y2)
        roi = frame[y1:y2, x1:x2]
        if roi.size == 0:
            return np.array([128.0, 128.0, 128.0], dtype=np.float32)

        # OpenCV 為 BGR，轉為 [R, G, B] 順序
        bgr_mean = np.mean(roi, axis=(0, 1))
        return np.array([bgr_mean[2], bgr_mean[1], bgr_mean[0]], dtype=np.float64)

    def process(self, rgb_mean, timestamp=None):
        """輸入單幀 RGB 均值，回傳經 POS 投影與去趨勢化後的時序訊號（未滿 min_frames 回傳 None）"""
        ts = time.time() if timestamp is None else float(timestamp)
        self.buffer.append(np.asarray(rgb_mean, dtype=np.float64))
        self.timestamps.append(ts)

        if len(self.buffer) > self.window_size:
            self.buffer.pop(0)
            self.timestamps.pop(0)

        if len(self.buffer) < self.min_frames:
            return None

        # --- POS (Plane-Orthogonal-to-Skin) 演算法核心 ---
        C = np.array(self.buffer, dtype=np.float64)  # shape: (N, 3) -> [R, G, B]
        mean_c = np.mean(C, axis=0)
        mean_c[mean_c < 1e-6] = 1.0
        Cn = C / mean_c

        # 標準 POS 投影矩陣: S1 = G - B, S2 = G + B - 2R
        S1 = Cn[:, 1] - Cn[:, 2]
        S2 = Cn[:, 1] + Cn[:, 2] - 2.0 * Cn[:, 0]
        std_s2 = np.std(S2)
        alpha = (np.std(S1) / std_s2) if std_s2 > 1e-6 else 1.0
        H = S1 + alpha * S2

        # 去趨勢化 (消除環境光緩慢漂移)
        if HAS_SCIPY:
            H = detrend(H)
        else:
            H = H - np.mean(H)

        return H

    def estimate_bpm(self, frame, face_landmarks=None):
        """
        一站式方法：從影像幀擷取動態 ROI → POS 投影 → 帶通濾波 (0.75~3.0 Hz) → FFT 估算平滑 BPM。
        """
        rgb_mean = self.extract_roi_mean(frame, face_landmarks)
        signal = self.process(rgb_mean)
        if signal is None:
            return self.current_hr

        duration = self.timestamps[-1] - self.timestamps[0]
        if duration <= 1.0:
            return self.current_hr
        fps = (len(self.timestamps) - 1) / duration
        if fps < 4.0:
            return self.current_hr

        # 若有 SciPy 且訊號長度足夠，先套用 Butterworth 帶通濾波 (0.75 ~ 3.0 Hz => 45 ~ 180 BPM)
        filtered = signal
        nyq = 0.5 * fps
        low = 0.75 / nyq
        high = min(3.0 / nyq, 0.95)
        if HAS_SCIPY and low < high and len(signal) > 20:
            try:
                b, a = butter(3, [low, high], btype="band")
                filtered = filtfilt(b, a, signal)
            except Exception:
                filtered = signal

        # 加 Hann 窗減少頻譜洩漏後進行 FFT
        windowed = filtered * np.hanning(len(filtered))
        freqs = np.fft.rfftfreq(len(windowed), d=1.0 / fps)
        mags = np.abs(np.fft.rfft(windowed))

        valid_idx = np.where((freqs >= 0.75) & (freqs <= 3.0))[0]
        if len(valid_idx) == 0:
            return self.current_hr

        peak_freq = freqs[valid_idx[int(np.argmax(mags[valid_idx]))]]
        new_hr = int(round(peak_freq * 60.0))
        new_hr = int(np.clip(new_hr, 45, 185))

        if self.current_hr > 0:
            self.current_hr = int(round(self.current_hr * 0.7 + new_hr * 0.3))
        else:
            self.current_hr = new_hr
        return self.current_hr
