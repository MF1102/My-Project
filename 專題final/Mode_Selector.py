import cv2
import time
import subprocess
import numpy as np
from ultralytics import YOLO

# ---------------------------------------------------------
# 💡 1. 載入 rPPG 視覺心率微服務
# ---------------------------------------------------------
try:
    from rPPG_service import RPPGService
    print("✅ 成功載入 rPPG 視覺心率微服務 (rPPG_service.py)")
except ImportError:
    print("⚠️ 找不到 rPPG_service.py，請確認檔案在同一層資料夾")

# ---------------------------------------------------------
# 💡 2. 載入 BLE 藍牙心率微服務
# ---------------------------------------------------------
try:
    from hr_service import HeartRateService
    print("✅ 成功載入 BLE 藍牙心率微服務 (hr_service.py)")
except ImportError:
    print("⚠️ 找不到 hr_service.py，請確認檔案在同一層資料夾")


# ==========================================
# 🌐 專為網頁端 (FastAPI) 設計的「無阻擋決策引擎」
# ==========================================
class WebModeSelector:
    def __init__(self):
        print("🔄 初始化網頁版 AI 智能決策引擎...")
        # 確保有載入 YOLO
        from ultralytics import YOLO
        self.yolo = YOLO('yolov8n-pose.pt')
        self.start_time = None  
        self.pose_list = []
        self.decision_made = None

    def process_frame(self, frame, current_hr):
        import time
        import cv2
        import numpy as np
        # ✅ 新增 PIL 處理模組，讓系統能畫出完美中文！
        from PIL import Image, ImageDraw, ImageFont 

        # 確保在收到第一張照片時，才開始按碼表計時
        if self.start_time is None:
            self.start_time = time.time()
            
        elapsed_time = time.time() - self.start_time
        
        # 1. 抓取骨架判斷姿勢
        results = self.yolo(frame, verbose=False)
        current_pose = "UNKNOWN"
        for r in results:
            if r.keypoints is not None and len(r.keypoints.data) > 0:
                kps = r.keypoints.data[0].cpu().numpy()
                if kps[5][2] > 0.5 and kps[15][2] > 0.5:
                    h = abs(((kps[15][1]+kps[16][1])/2) - ((kps[5][1]+kps[6][1])/2))
                    w = abs(((kps[15][0]+kps[16][0])/2) - ((kps[5][0]+kps[6][0])/2))
                    current_pose = "STANDING" if h > w else "PRONE"
                    self.pose_list.append(current_pose)

        # ==========================================
        # 2. 畫上科技感的全中文掃描介面 (透過 PIL)
        # ==========================================
        # 先用 OpenCV 畫一個稍微半透明的深色底框
        overlay = frame.copy()
        cv2.rectangle(overlay, (15, 15), (380, 160), (40, 30, 20), -1)
        frame = cv2.addWeighted(overlay, 0.8, frame, 0.2, 0)
        
        # 轉換為 PIL 圖片格式來畫中文字
        img_pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(img_pil)
        
        # 載入中文字體 (附帶 Mac 備援防呆)
        try:
            font_L = ImageFont.truetype("msjh.ttc", 24)
            font_M = ImageFont.truetype("msjh.ttc", 20)
        except:
            try:
                mac_font = "/System/Library/Fonts/STHeiti Light.ttc"
                font_L = ImageFont.truetype(mac_font, 24)
                font_M = ImageFont.truetype(mac_font, 20)
            except:
                font_L = font_M = ImageFont.load_default()

        # 中文化文字與邏輯轉換
        countdown = max(0, 35.0 - elapsed_time)
        if elapsed_time < 5.0:
            status_text = f"🔄 AI 掃描分析中... ({int(elapsed_time)}/5s)"
        else:
            status_text = f"⏳ 決策確認中... {countdown:.1f}s"
            
        pose_zh = "站姿 (準備重訓)" if current_pose == "STANDING" else ("趴姿 (準備居家)" if current_pose == "PRONE" else "偵測中...")

        # 將文字畫上去
        draw.text((30, 35), status_text, font=font_L, fill=(255, 255, 0))
        draw.text((30, 75), f"🧍 偵測姿態: {pose_zh}", font=font_M, fill=(100, 255, 100))
        draw.text((30, 115), f"❤️ 即時心率: {current_hr} BPM", font=font_M, fill=(255, 200, 200))

        # 畫完後轉回 OpenCV 的 BGR 圖片格式送回網頁
        frame = cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)
        # ==========================================

        # 3. 決策邏輯
        if elapsed_time > 35.0 or (elapsed_time > 5.0 and current_hr > 0):
            majority_pose = "STANDING"
            if self.pose_list:
                majority_pose = "STANDING" if self.pose_list.count("STANDING") >= self.pose_list.count("PRONE") else "PRONE"
            
            # 綜合判斷分流
            if majority_pose == "STANDING" and current_hr >= 85:
                print("🚀 綜合判定：進入【重訓模式】！")
                self.decision_made = "1" 
            elif majority_pose == "PRONE" or (current_hr > 0 and current_hr < 85):
                print("🏠 綜合判定：進入【居家模式】！")
                self.decision_made = "2" 
            else:
                print("⚠️ 視覺判定：未抓到心率，純視覺分流！")
                self.decision_made = "1" if majority_pose == "STANDING" else "2"

        return frame, self.decision_made
    

if __name__ == "__main__":
    MY_MAC_ADDRESS = "EE:F6:A0:C6:9D:19"
    selector = WebModeSelector(mac_address=MY_MAC_ADDRESS, cam_id=0)
    selector.run_selection()