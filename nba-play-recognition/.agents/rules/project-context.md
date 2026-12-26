---
description: Golden State Warriors Real-Time 3D Live Broadcast Play Recognition project context, architecture, and continuation plan
---
# Project Memory: 金州勇士隊即時戰術跑動辨識系統

## 使用者目標與核心需求
- **目標**：開發一套在「觀看 NBA 直播（3D 電視轉播視角）」時也能即時運作的戰術辨識系統。
- **優先球隊**：先以**金州勇士隊（Golden State Warriors）**的招牌傳切與無球掩護進攻體系為主。
- **核心行為規格**：
  1. **漸進式辨識 (`DEVELOPING`)**：當球員開始跑動時，自動隨時間慢慢更新各戰術的後驗機率。
  2. **戰術跑出來 (`CONFIRMED`)**：當信心值與戰術完成度達標，鎖定並顯示**戰術名稱**與**標準球員跑動圖**（以及 3D 地板 AR 疊加）。
  3. **戰術沒跑出來 (`INCOMPLETE`)**：當跑動受阻、換防瓦解或轉為單打時，判定為未完成，並列出中斷前最有可能的 **Top-3 候選戰術**與缺少的關鍵動作。

## 目前已完成模組（Phase 1 + Phase 2 核心）
- `src/playbook.py`：8 套金州勇士隊經典半場戰術（50x47 ft 座標、共享真實起手分支：`Split Action` / `Split Slip` / `Elbow Zoom` 與 `Elevator Doors` / `Floppy Stagger`，外加 `Curry-Draymond Short Roll`、`Horns Flare`、`Hammer Set`）。
- `src/dataset.py`：合成 2D 追蹤資料產生器（空間漂移/雜訊、變速、左右鏡像、中斷情境、SportVU JSON 匯出）。
- `src/recognizer.py`：`ProgressivePlayRecognizer`（角色置換不變 + 左右鏡像不變 + Open-Ended Prefix-DTW + 三態狀態機）。
- `src/homography.py`：3D 針孔轉播鏡頭模型（TV 主播、高空戰術、底線視角）＋ 14 個 NBA 半場地標定義 ＋ Normalized DLT + RANSAC 單應矩陣求解器（$H_t$ 與逆矩陣 $H_t^{-1}$）。
- `src/broadcast_pipeline.py`：`BroadcastPlayPipeline`（即時每幀解算 $H_t$、腳底像素反投影消除 3D 身高視差、空中籃球 3D 高度視差修正、短暫遮擋容錯）。
- `scripts/live_screen_watcher.py` & `requirements-live.txt`：電腦本機看直播用的螢幕擷取（`mss`）＋ YOLOv11/ByteTrack ＋ 勇士球衣 HSV 分隊 ＋ 光流追點 ＋ OpenCV AR HUD 疊加工具。
- `scripts/evaluate.py` & `scripts/evaluate_broadcast_3d.py`：
  - 2D 基準（240 回合）：25% Top-1 `94.4%` / Top-3 `100%`；完整鎖定 `100%`；中斷 Top-3 召回 `100%`。
  - 3D 直播端到端基準（128 回合，含 Pan/Zoom、YOLO 噪點、關鍵點離群值與 5% 遮擋）：平均反投影誤差 `0.51 ft`、完整鎖定 `100%`、中斷辨識 `100%`、單次更新 `19.1 ms`（`52.3 Hz`）。
- `web/index.html`（2D 互動原型）與 `web/broadcast_3d.html`（3D 直播視角 + YOLO 框 + 即時 $H_t$ + 地板 AR 疊加原型）。

## 在本機電腦接續開發的下一步建議
1. 安裝 `pip install -r requirements-live.txt`（建議搭配 NVIDIA CUDA GPU 或 Apple Silicon MPS）並用一段真實勇士隊比賽 MP4 片段測試 `python scripts/live_screen_watcher.py --source <clip.mp4>`。
2. 將 `interactive_court_calibration`＋光流追點升級為**自動球場關鍵點偵測模型**（如 YOLO-Pose / HRNet 訓練 NBA 球場 14 個地標），做到全自動換鏡頭免手動點選。
3. 擴充更多勇士戰術（`Delay Action`、`Chin Series`、`Relocation 3`）並以真實比賽片段微調球衣分隊與傳球偵測參數。
