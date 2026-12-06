"""
AI_Agent_crossatt_multimodal_merged.py 【V45 優雅降級版 + 最新 Gemini 2.5 API】
- 核心邏輯：執行 L2 歸一化後計算 (User - Exemplar) 殘差
- 數值對齊：將 0~1 的模型輸出映射回 0~100 分
- 防錯機制：修正了先前導致 SyntaxError 的縮排與換行問題
- AI 教練：整合最新 google-genai 套件與 gemini-2.5-flash 模型
- 🚀 新增：雙軌並行生理感測 (Sensor Fusion) 與優雅降級 (Graceful Degradation) 機制
"""
import os
import argparse
import cv2
import numpy as np
import torch
import torch.nn.functional as F
from collections import deque
from ultralytics import YOLO
from PIL import Image, ImageDraw, ImageFont
import threading
import time
from google import genai

# 🆕 載入藍牙心率微服務與外部 HTTP 心率 (Apple Watch)
try:
    from hr_service import HeartRateService, external_hr_store
except ImportError:
    HeartRateService = None
    external_hr_store = None

# 🆕 載入視覺心率微服務 (rPPG)
try:
    from rPPG_service import RPPGService
except ImportError:
    RPPGService = None

# --- 導入模型組件 ---
try:
    from models.stgcn_encoder import STGCNFeatureExtractor, remap21_to_25, normalize_ntu_skeleton
    from models.cross_att_pose import PoseCrossAttModel
    print("✅ 成功啟動多模態融合引擎 (ST-GCN + Cross-Attention)")
except ImportError as e:
    print(f"⚠️ 找不到模型檔案: {e}")


class FitnessAIAgent:
    def __init__(self, weight_path, stgcn_path, exemplar_path):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        
        # ==========================================
        # 🌟 生理感測變數與優雅降級狀態機
        # ==========================================
        self.real_heart_rate = 0 
        self.hr_ble = 0          
        self.hr_rppg = 0         
        self.ble_connected = False
        self._ble_was_connected = False
        self.is_graceful_degradation = False
        self.system_start_time = time.time()
        
        self.hr_sensor_ble = None
        self.hr_sensor_rppg = None
        self.current_hr_source = "BLE"
        self.sim_hr = None
        self.force_ble_drop = False
        
        print("🔍 正在初始化居家模組：雙軌並行生理感測...")
        
        # 1. 啟動藍牙心率感測器 (預設自動掃描 HeartCast / 0x180D；若需鎖定特定 MAC 可設 BLE_HR_ADDRESS)
        ble_addr = os.getenv("BLE_HR_ADDRESS", "").strip() or None
        if HeartRateService:
            try:
                self.hr_sensor_ble = HeartRateService(address=ble_addr)
                print("✅ 居家模組：藍牙心率感測器監聽中...")
            except Exception as e:
                print(f"⚠️ 藍牙連線失敗: {e}")

        # 2. 不管有沒有藍牙，一律常駐啟動 rPPG 影像心率！
        if RPPGService:
            try:
                self.hr_sensor_rppg = RPPGService(window_size=150)
                print("✅ 居家模組：rPPG 視覺影像心率已常駐啟動！")
            except Exception as e:
                print(f"❌ 影像心率啟動失敗: {e}")
        # ==========================================

        # 1. 載入 ST-GCN 視覺骨幹
        self.backbone = STGCNFeatureExtractor().to(self.device)
        if os.path.exists(stgcn_path):
            s_dict = torch.load(stgcn_path, map_location=self.device)
            self.backbone.load_state_dict({k.replace('model.', ''): v for k, v in s_dict.items()}, strict=False)
        
        # 狀態變數
        self.score, self.action, self.feedback = 0, "偵測中", "請運動"
        self.diff_val = 0.0
        
        # 👇 新增這兩行：計數器與冷卻碼表
        self.rep_counts = {}
        self.last_count_time = 0

        # 2. 載入範本庫
        if os.path.exists(exemplar_path):
            self.exemplar_bank = torch.load(exemplar_path, map_location=self.device)
            print("📚 範本庫載入成功")
        else:
            self.exemplar_bank = {}
            print("❌ 找不到 exemplar_bank.pt")

        # 3. 載入融合模型
        self.fusion_model = self._load_model(weight_path)
        
        self.backbone.eval()
        self.fusion_model.eval()
        self.yolo = YOLO('yolov8n-pose.pt')
        self.pose_history = deque(maxlen=50)
        
        # 狀態變數
        self.score, self.action, self.feedback = 0, "偵測中", "請運動"
        self.diff_val = 0.0

        api_key = os.getenv("GEMINI_API_KEY")
        self.gemini_client = genai.Client(api_key=api_key) if api_key else None
        self.gemini_advice = "等待 AI 教練講評中..."
        self.is_calling_gemini = False 

    def set_demo_override(self, sim_hr=None, force_ble_drop=False):
        """供網頁端 Demo 控制面板動態覆寫模擬心率或觸發 BLE 斷線優雅降級"""
        self.sim_hr = int(sim_hr) if sim_hr is not None else None
        self.force_ble_drop = bool(force_ble_drop)
        if self.force_ble_drop:
            self.ble_connected = False
            self.is_graceful_degradation = True
            self.current_hr_source = "rPPG (備援)"
        if self.sim_hr is not None:
            self.real_heart_rate = self.sim_hr
            if self.sim_hr >= 150:
                self.gemini_advice = f"心率達 {self.sim_hr} BPM！已觸發疲勞防護，請放慢呼吸！"

    def chat_with_coach(self, user_msg: str) -> str:
        """處理前端「Hey 教練」語音提問"""
        if not self.gemini_client:
            if self.real_heart_rate >= 150:
                reply = f"目前心率 {self.real_heart_rate} 偏高，先暫停調整呼吸再繼續！"
            else:
                reply = f"收到！目前動作是 {self.action}，評分 {self.score} 分，保持節奏！"
            self.gemini_advice = reply
            return reply

        prompt = f"""
        你是一位專業且溫暖的 AI 居家健身教練。
        目前偵測動作：{self.action}（評分 {self.score}/100，已完成 {getattr(self, 'total_reps', 0)} 次）
        目前即時心率：{self.real_heart_rate} BPM（來源：{self.current_hr_source}）
        使用者剛剛用語音問你：「{user_msg}」
        請用繁體中文在 30 字內直接口語回覆，若心率 ≥ 150 BPM 請優先提醒安全與休息。
        """
        try:
            response = self.gemini_client.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt
            )
            reply = response.text.strip()
        except Exception:
            reply = "我在！保持核心穩定與規律呼吸，繼續加油！"
        self.gemini_advice = reply
        return reply

    def _load_model(self, path):
        if not os.path.exists(path):
            print(f"⚠️ 找不到權重檔 {path}，使用初始參數")
            return PoseCrossAttModel().to(self.device)
        
        sd = torch.load(path, map_location=self.device)
        clean_sd = {k.replace('fusion_model.', '').replace('visual_backbone.model.', '').replace('visual_backbone.', ''): v for k, v in sd.items()}
        
        h_dim = clean_sd.get('score_head.weight', torch.zeros(1, 128)).shape[1]
        a_hid = clean_sd.get('aux_mlp.0.weight', torch.zeros(128, 1)).shape[0]
        
        model = PoseCrossAttModel(hidden=h_dim, aux_hidden=a_hid).to(self.device)
        model.load_state_dict(clean_sd, strict=False)
        return model

    def assess_quality(self):
        if len(self.pose_history) < 50: return
        
        poses = np.array(list(self.pose_history))
        pose_norm = normalize_ntu_skeleton(remap21_to_25(np.pad(poses, ((0,0),(0,4),(0,1))))[None, ...])[0]
        pose_tensor = torch.from_numpy(pose_norm).permute(2, 0, 1).unsqueeze(-1).float().unsqueeze(0).to(self.device)
        
        with torch.no_grad():
            q_feat = self.backbone(pose_tensor) 
            target_domain = 'qevd'
            q_feat_unit = F.normalize(q_feat, p=2, dim=1)
            
            best_action = "未知動作"
            min_diff = float('inf')
            best_kv_feat_unit = None
            
            if target_domain in self.exemplar_bank:
                for action_name, exemplars in self.exemplar_bank[target_domain].items():
                    if isinstance(exemplars, list):
                        kv_feat = torch.stack(exemplars).mean(0).to(self.device).view(1, -1)
                    else:
                        kv_feat = exemplars.mean(0).to(self.device).view(1, -1)
                        
                    kv_feat_unit = F.normalize(kv_feat, p=2, dim=1)
                    diff_tensor_temp = q_feat_unit - kv_feat_unit
                    diff_val_temp = torch.abs(diff_tensor_temp).mean().item()
                    
                    if diff_val_temp < min_diff:
                        min_diff = diff_val_temp
                        best_action = action_name
                        best_kv_feat_unit = kv_feat_unit
                        best_diff_tensor = diff_tensor_temp
            
            if best_kv_feat_unit is None: return

            self.action = best_action
            self.diff_val = min_diff
            diff_tensor = best_diff_tensor
            self.diff_val = torch.abs(diff_tensor).mean().item()
            diff_feat_3d = diff_tensor.unsqueeze(1) 
            
            # 動態將決策後的心率 (real_heart_rate) 正規化送入跨模態模型（無心率時退回預設基準）
            hr_val_norm = float(np.clip((self.real_heart_rate - 100.0) / 50.0, -1.0, 2.0)) if self.real_heart_rate > 0 else (-25.0 / 50.0)
            hr_norm = torch.tensor([[hr_val_norm]], dtype=torch.float32).to(self.device)

            logits_cls, score, logits_err, _ = self.fusion_model(diff_feat_3d, aux=hr_norm)
            self.score = int(np.clip(score.item() * 100, 0, 100))
            
            # ==========================================
            # 🌟 無敵計數邏輯 (自帶初始化，絕對不報錯！)
            # ==========================================
            import time
            if not hasattr(self, 'total_reps'):
                self.total_reps = 0
                self.last_count_time = 0
                
            current_time = time.time()
            if self.score >= 50 and (current_time - self.last_count_time) > 1.5:
                self.total_reps += 1
                self.last_count_time = current_time
            # ==========================================
            
            err_idx = torch.argmax(logits_err).item()
            print(f"📊 [Inference] Score:{self.score} | UnitDiff:{self.diff_val:.6f}")

            if not self.is_calling_gemini:
                self.is_calling_gemini = True
                threading.Thread(
                    target=self._ask_gemini_coach, 
                    args=(self.action, self.score, self.feedback)
                ).start()

    def run(self, camera_id=0):
        # 使用 cv2.CAP_DSHOW 解決 Windows 鏡頭讀取錯誤
        cap = cv2.VideoCapture(camera_id, cv2.CAP_DSHOW)
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret: break
            frame = cv2.flip(frame, 1) # 鏡像翻轉
            
            # ==========================================
            # 🚀 雙軌並行監測與優雅降級 (Graceful Degradation)
            # ==========================================
            # 1. 讀取實體藍牙心率 (主線)
            if self.hr_sensor_ble and getattr(self.hr_sensor_ble, 'connected', False):
                self.ble_connected = True
                self._ble_was_connected = True
                self.is_graceful_degradation = False 
                
                hr_data = self.hr_sensor_ble.get_data()
                if hr_data and hr_data.get("hr", 0) > 0:
                    self.hr_ble = hr_data["hr"]
            else:
                self.ble_connected = False
                # 觸發優雅降級
                time_elapsed = time.time() - self.system_start_time
                if (self._ble_was_connected or time_elapsed > 10) and not self.is_graceful_degradation:
                    print("\n⚠️ [優雅降級啟動] 居家模式：藍牙異常，系統由 rPPG 接管！\n")
                    self.is_graceful_degradation = True
            
            # 2. 永遠常駐讀取 rPPG 影像心率
            if self.hr_sensor_rppg:
                rgb_mean = self.hr_sensor_rppg.extract_roi_mean(frame, None)
                signal = self.hr_sensor_rppg.process(rgb_mean)
                
                if signal is not None and len(signal) >= 150:
                    fps = 30.0 
                    freqs = np.fft.rfftfreq(len(signal), d=1.0/fps)
                    mags = np.abs(np.fft.rfft(signal))
                    
                    valid_idx = np.where((freqs >= 0.8) & (freqs <= 3.0))[0]
                    if len(valid_idx) > 0:
                        peak_freq = freqs[valid_idx[np.argmax(mags[valid_idx])]]
                        new_hr = int(peak_freq * 60)
                        self.hr_rppg = int((self.hr_rppg * 0.7) + (new_hr * 0.3)) if self.hr_rppg > 0 else new_hr

            # 3. 決策最終心率 
            self.real_heart_rate = self.hr_ble if self.ble_connected else self.hr_rppg
            # ==========================================
            
            results = self.yolo(frame, verbose=False)
            for r in results:
                if r.keypoints is not None and len(r.keypoints.data) > 0:
                    kps = r.keypoints.data[0].cpu().numpy()
                    self.pose_history.append(kps[:, :2])
                    
                    self._draw_skeleton(frame, kps)
                    
                    if len(self.pose_history) == 50:
                        self.assess_quality()
            
            self._display_ui(frame)
            cv2.imshow("NCU Fitness Coach V45 (Dual HR)", frame)
            if cv2.waitKey(1) & 0xFF == ord('q'): break
        cap.release(); cv2.destroyAllWindows()

    def _draw_skeleton(self, frame, kps):
        links = [(5, 6), (5, 7), (7, 9), (6, 8), (8, 10), (5, 11), (6, 12), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16)]
        for link in links:
            p1 = tuple(kps[link[0]][:2].astype(int))
            p2 = tuple(kps[link[1]][:2].astype(int))
            cv2.line(frame, p1, p2, (0, 255, 255), 2)
        for i, kp in enumerate(kps):
            cv2.circle(frame, (int(kp[0]), int(kp[1])), 5, (0, 255, 0), -1)

    def _display_ui(self, frame):
        import time
        if not hasattr(self, 'start_time'): self.start_time = time.time()

        img_pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).convert("RGBA")
        overlay = Image.new('RGBA', img_pil.size, (255, 255, 255, 0))
        draw = ImageDraw.Draw(overlay)

        W, H = img_pil.size
        scale = min(W / 640.0, H / 480.0) * 0.75

        def S(val): 
            return int(val * scale)

        # 完美字體設定
        try:
            font_L = ImageFont.truetype("msjh.ttc", S(26))
            font_M = ImageFont.truetype("msjh.ttc", S(18))
            font_S = ImageFont.truetype("msjh.ttc", S(14))
        except:
            try:
                mac_font = "/System/Library/Fonts/STHeiti Light.ttc"
                font_L = ImageFont.truetype(mac_font, S(26))
                font_M = ImageFont.truetype(mac_font, S(18))
                font_S = ImageFont.truetype(mac_font, S(14))
            except:
                font_L = font_M = font_S = ImageFont.load_default()

        # 處理 Gemini 講評與動態斷行
        advice = self.gemini_advice
        chars_per_line = 10  
        lines = [advice[i:i+chars_per_line] for i in range(0, len(advice), chars_per_line)]
        if len(lines) > 3:
            lines = lines[:3]
            lines[2] = lines[2][:-1] + ".."

        # 動態計算橫線位置
        next_y = 52 + len(lines) * 20 + 5
        
        # 🌟 動態拉長面板高度，保留底部的完美比例
        panel_height = next_y + 173  
        panel_box = [S(15), S(15), S(220), S(panel_height)]
        try:
            draw.rounded_rectangle(panel_box, radius=S(20), fill=(40, 30, 20, 210))
        except AttributeError:
            draw.rectangle(panel_box, fill=(40, 30, 20, 210))

        # 頂部時間
        elapsed = int(time.time() - self.start_time)
        mins, secs = divmod(elapsed, 60)
        draw.ellipse([S(25), S(25), S(40), S(40)], outline=(255, 220, 0, 255), width=max(1, S(2)))
        draw.line([(S(32), S(32)), (S(32), S(27))], fill=(255, 220, 0, 255), width=max(1, S(2)))
        draw.text((S(50), S(21)), f"{mins:02d}:{secs:02d}", font=font_M, fill=(255, 220, 0, 255))
        
        # 繪製講評
        for i, line_text in enumerate(lines):
            draw.text((S(25), S(52 + i * 20)), line_text, font=font_M, fill=(255, 255, 255, 255))

        # 分隔橫線
        draw.line([(S(25), S(next_y)), (S(210), S(next_y))], fill=(100, 90, 80, 150), width=max(1, S(2)))


       # ==========================================
        # 🌟 完美還原：左大右小錯開排版，加上「動作次數」
        # ==========================================
        base_y = next_y

        action_key = self.action.lower().replace("_", " ").replace("-", " ").strip()
        
        # 把截圖上的動作也加進來了！
        action_dict = {
            "high plank": "高姿棒式", 
            "plank": "棒式",
            "plank preparation": "棒式預備", 
            "squat": "深蹲", 
            "squats": "深蹲",
            "push up": "伏地挺身", 
            "lunge": "弓箭步"
        }
        
        action_name = "分析中" if self.action == "偵測中" else action_dict.get(action_key, self.action)
        draw.text((S(25), S(base_y + 10)), f"{action_name}", font=font_M, fill=(255, 220, 0, 255))
        
        # 直接抓取無敵計數器！保證畫面一定會跟著動
        current_rep = getattr(self, 'total_reps', 0)
        draw.text((S(25), S(base_y + 40)), f"{current_rep:02d} 次", font=font_L, fill=(255, 255, 255, 255))

        # 右側：心率圖示與數值 (排在次數的右下方)
        heart_color = (255, 60, 60, 255)
        hy = base_y + 63
        draw.ellipse([S(135), S(hy), S(145), S(hy+10)], fill=heart_color)
        draw.ellipse([S(143), S(hy), S(153), S(hy+10)], fill=heart_color)
        draw.polygon([(S(136), S(hy+7)), (S(152), S(hy+7)), (S(144), S(hy+17))], fill=heart_color)
        
        hr_val = f"{int(self.real_heart_rate)}" if self.real_heart_rate > 0 else "--"
        hr_w = draw.textlength(hr_val, font=font_L)
        draw.text((S(125) - hr_w, S(base_y + 53)), hr_val, font=font_L, fill=(255, 255, 255, 255))

        # 右側下半部：卡路里圖示與計算
        fy = base_y + 118
        fire_color = (255, 100, 50, 255)
        draw.polygon([(S(140), S(fy)), (S(146), S(fy-5)), (S(149), S(fy+3)), (S(156), S(fy)), (S(148), S(fy+13)), (S(140), S(fy+8))], fill=fire_color)
        draw.text((S(162), S(fy+1)), "大卡", font=font_S, fill=fire_color)
        
        if not hasattr(self, 'total_cal'): self.total_cal = 0.0; self.last_cal_time = time.time()
        dt = time.time() - self.last_cal_time
        self.last_cal_time = time.time()
        if self.action != "偵測中": self.total_cal += dt * (8.0 / 60.0)

        cal_str = f"{int(self.total_cal)}"
        cal_w = draw.textlength(cal_str, font=font_L)
        draw.text((S(130) - cal_w, S(base_y + 113)), cal_str, font=font_L, fill=(255, 255, 255, 255))

        img_pil = Image.alpha_composite(img_pil, overlay).convert("RGB")
        frame[:] = cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)[:]

    def _ask_gemini_coach(self, action, score, basic_feedback):
        if not self.gemini_client:
            if self.real_heart_rate >= 150:
                self.gemini_advice = f"心率 {self.real_heart_rate} 過高！請先放慢節奏休息！"
            else:
                self.gemini_advice = f"{action} 表現 {score} 分，繼續保持！"
            self.is_calling_gemini = False
            return

        prompt = f"""
        你是一個充滿活力的 AI 健身教練。
        目前玩家正在進行的動作：{action}
        目前的動作分數：{score}/100
        系統初步診斷：{basic_feedback}
        目前即時心率：{self.real_heart_rate} BPM
        
        請用一句話（限 20 字內）給予玩家熱情的鼓勵或精準的姿勢糾正建議。如果心率過高請提醒休息。口吻要像真正的教練。
        """
        try:
            response = self.gemini_client.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt
            )
            self.gemini_advice = response.text.strip()
        except Exception as e:
            print(f"Gemini API 錯誤: {e}")
            self.gemini_advice = "繼續保持！"
        finally:
            self.is_calling_gemini = False

    # 確保網頁串流呼叫時，也能吃到雙軌心率邏輯與動態臉部 rPPG
    def process_frame(self, frame):
        primary_kps = None
        results = self.yolo(frame, verbose=False)
        for r in results:
            if r.keypoints is not None and len(r.keypoints.data) > 0:
                kps = r.keypoints.data[0].cpu().numpy()
                primary_kps = kps
                self.pose_history.append(kps[:, :2])
                self._draw_skeleton(frame, kps)

        # 1. 雙軌並行監測與優雅降級 (+ Demo 模擬覆寫)
        if not self.force_ble_drop and self.hr_sensor_ble and getattr(self.hr_sensor_ble, 'connected', False):
            self.ble_connected = True
            self._ble_was_connected = True
            self.is_graceful_degradation = False 
            hr_data = self.hr_sensor_ble.get_data()
            if hr_data and hr_data.get("hr", 0) > 0:
                self.hr_ble = hr_data["hr"]
        else:
            self.ble_connected = False
            time_elapsed = time.time() - self.system_start_time
            if (self.force_ble_drop or self._ble_was_connected or time_elapsed > 10) and not self.is_graceful_degradation:
                print("\n⚠️ [優雅降級啟動] 網頁模式：藍牙異常，系統由 rPPG 接管！\n")
                self.is_graceful_degradation = True
        
        if self.hr_sensor_rppg:
            bpm = self.hr_sensor_rppg.estimate_bpm(frame, primary_kps)
            if bpm > 0:
                self.hr_rppg = bpm

        ext_hr, ext_src = external_hr_store.get_fresh(max_age_sec=10.0) if external_hr_store else (0, None)
        if self.sim_hr is not None:
            self.real_heart_rate = self.sim_hr
            self.current_hr_source = "rPPG (Demo備援)" if self.force_ble_drop else "Demo模擬"
        elif ext_hr > 0 and not self.force_ble_drop:
            self.real_heart_rate = ext_hr
            self.current_hr_source = ext_src or "AppleWatch"
        else:
            self.real_heart_rate = self.hr_ble if self.ble_connected else self.hr_rppg
            self.current_hr_source = "BLE" if self.ble_connected else ("rPPG" if self.hr_rppg > 0 else "rPPG(暖機)")

        if len(self.pose_history) == 50:
            self.assess_quality()
                    
        self._display_ui(frame)
        return frame

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="best_model 1.pth")
    parser.add_argument("--stgcn", default="models/gcn_weight.pth")
    parser.add_argument("--bank", default="exemplar_bank.pt")
    args = parser.parse_args()
    FitnessAIAgent(args.model, args.stgcn, args.bank).run()