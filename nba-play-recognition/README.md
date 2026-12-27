# 金州勇士隊 · 3D 直播視角 NBA 即時戰術跑動辨識系統

以**金州勇士隊（Golden State Warriors）**傳切與無球跑動體系為核心，專為 **RTX 4060 Laptop GPU（FP16 CUDA）** 最佳化的即時 **3D NBA 轉播戰術辨識系統**。支援**全自動零點擊球場偵測（AutoCourt Pose）**、**Key-Actor 核心 3 人動向神經網路**、**進球入網瞬間彈出戰術名稱**，以及**看球時 `[1]~[4]` 一鍵錯題回饋學習**。

---

## 核心功能亮點

- **全自動球場偵測（零手動點擊）**：自訓輕量級 `YOLO11n-Pose` 球場四角模型（`Pose mAP50 = 99.3%`，單幀 `1.1 ms`），自動鎖定左右半場禁區四角並即時計算透視矩陣 $H_t$，換邊切鏡自動重置回合。
- **Key-Actor 核心 3 人動向引擎（`KeyActorPlayNet`）**：即使直播畫面被遮擋或只抓到 3～4 位勇士球員，系統仍會自動挑選最活躍的前 3 位核心跑動／持球球員，搭配掩護距離變化、相對起點淨位移與左右鏡像推論（Mirror TTA）進行漸進式辨識：
  - **跑動進行中 (`DEVELOPING`)**：隨球員跑動動態更新 Top-3 候選戰術機率，靜止站位絕不誤鎖。
  - **戰術跑出來 (`CONFIRMED`)**：鎖定戰術名稱，於右上角即時繪製 **2D 標準球員跑動圖**（地板 3D 黃色箭頭預設關閉，可按 `A` 切換）。
  - **戰術中斷 (`INCOMPLETE`)**：列出中斷前最可能的 Top-3 候選戰術。
- **進球入網瞬間彈出戰術名稱（`ShotNetDetector`）**：透過 Homography＋橘色籃框精準鎖定 3D 籃框與白網，在球進網的瞬間於籃框綻放金色水波光環，並在畫面上方中央彈出廣播級 **「進球入網！執行戰術」** 卡片與信心度。
- **自動球衣顏色適應＋雙螢幕直播擷取**：支援藍／黃／黑／白球衣自動切換與 `[S]` 手動點選取樣；支援單／雙螢幕 `[F8]` 全域熱鍵框選直播播放器（League Pass／YouTube／Twitch）。
- **一鍵錯題回饋學習（Active Learning）**：播放影片或看直播時若發現模型猜錯，直接按鍵盤 **`[1]~[4]`** 即時把當下回合軌跡存進 `train/<戰術>/feedback_*.json`，重訓時自動給予 **3 倍錯題加權**。

---

## 辨識準確度與實測圖表

目前已針對勇士 4 大核心戰術收集 **13 部高畫質（720p／1080p）純無圖示實戰影片**，經全自動半場剪輯與直切分割擷取出 **84 段真實比賽軌跡**，結合 4 組官方戰術示意圖訓練 **65 epoch**（`models/warriors_play_net.pt`，290K 參數，RTX 4060 推論 `< 1.5 ms`）。

### 1. 四大戰術準確率與漸進式辨識曲線
![四大戰術準確率與漸進式辨識曲線](docs/accuracy_dashboard.png)

### 2. 四大戰術混淆矩陣與核心模組效能總覽
![四大戰術混淆矩陣與核心模組效能總覽](docs/confusion_matrix.png)

### 3. 實測數據明細

| 戰術名稱 | 真實比賽樣本數 | 真實比賽 Top-1 準確率 | 真實比賽 Top-3 命中率 | 官方示意圖（5人完整） | 官方示意圖（3人遮擋） |
| --- | :---: | :---: | :---: | :---: | :---: |
| **勇士強側分裂掩護 (`Split Action`)** | 35 段 | **97.1%** (34/35) | **100.0%** (35/35) | **100%** (信心 93.9%) | **100%** (信心 93.5%) |
| **勇士底線掩護戰術 (`BLOB Rub`)** | 19 段 | **89.5%** (17/19) | **89.5%** (17/19) | **100%** (信心 95.4%) | **100%** (信心 95.5%) |
| **勇士邊線戰術 (`SLOB WTF`)** | 20 段 | **85.0%** (17/20) | **100.0%** (20/20) | **100%** (信心 94.3%) | **100%** (信心 94.6%) |
| **勇士拇指外彈戰術 (`Thumb Out`)** | 10 段 | **80.0%** (8/10) | **90.0%** (9/10) | **100%** (信心 93.3%) | **100%** (信心 82.0%) |
| **整體平均 (`Overall`)** | **84 段** | **90.5%** (76/84) | **96.4%** (81/84) | **100.0%** (4/4) | **100.0%** (4/4) |

- **漸進式跑動收斂（真實比賽 84 段）**：
  - `20%` 進度：Top-1 **70.2%** / Top-3 **96.4%**
  - `40%` 進度：Top-1 **77.4%** / Top-3 **98.8%**
  - `60%` 進度：Top-1 **83.3%** / Top-3 **96.4%**
  - `100%` 進度：Top-1 **90.5%** / Top-3 **96.4%**
- **全自動球場偵測模型 (`models/nba_court_pose.pt`)**：`Pose mAP50 = 99.3%`、`mAP50-95 = 90.7%`（RTX 4060 推論 `1.1 ms`）。
- **2D / 3D 基準測試（合成 8 套勇士戰術）**：2D 240 回合鎖定率 **100.0%**；3D 直播視角 128 回合反投影誤差 **0.51 ft**、鎖定與中斷 Top-3 命中率皆 **100.0%**。

---

## 專案結構

```text
nba-play-recognition/
├── docs/
│   ├── accuracy_dashboard.png   # 四大戰術準確率與漸進式收斂曲線圖
│   └── confusion_matrix.png     # 四大戰術混淆矩陣與核心模組效能總覽圖
├── src/
│   ├── neural_model.py          # Key-Actor 3 人動向 Set-Transformer + Causal GRU + Mirror TTA
│   ├── live_vision.py           # AutoCourtDetector (YOLO11n-Pose)、球衣分類與場內篩選
│   ├── shot_detector.py         # 3D 橘色籃框鎖定與 3 重物理進球入網偵測引擎
│   ├── broadcast_ui.py          # ESPN 風格毛玻璃繁中 HUD、進球金色彈窗與 2D 戰術板
│   ├── broadcast_pipeline.py    # 3D 直播框腳底反投影、槽位追蹤與空中籃球視差修正
│   ├── custom_diagrams.py       # 四大勇士戰術官方 2D 跑動示意圖座標定義
│   ├── homography.py            # Normalized DLT & RANSAC 球場透視反投影求解器
│   ├── playbook.py              # 金州勇士隊 8 套經典半場戰術模板
│   ├── recognizer.py            # 基準 Prefix-DTW 漸進式辨識引擎
│   └── dataset.py               # 合成 2D 追蹤資料產生器
├── scripts/
│   ├── live_screen_watcher.py   # 本機 RTX 4060 直播／影片即時辨識主程式
│   ├── train_play_model.py      # PyTorch CUDA 戰術模型訓練（含錯題 3x 加權）
│   ├── train_auto_court_model.py# 全自動 NBA 球場四角 Pose 模型訓練
│   ├── auto_extract_video.py    # 全自動半場回合直切分割與軌跡擷取工具
│   ├── trim_halfcourt_videos.py # 自動剪輯影片只保留半場進攻畫面工具
│   ├── extract_clip_tracks.py   # 單支影片互動式軌跡擷取工具
│   └── extract_train_folder.py  # 批次資料夾軌跡擷取工具
├── train/
│   ├── split_action/            # Split Action 訓練軌跡 JSON（.mp4 由 .gitignore 忽略）
│   ├── thumb_out/               # Thumb Out 訓練軌跡 JSON
│   ├── slob_wtf/                # SLOB WTF 訓練軌跡 JSON
│   └── blob_rub/                # BLOB Rub 訓練軌跡 JSON
├── web/
│   ├── index.html               # 2D 半場漸進辨識互動原型
│   └── broadcast_3d.html        # 3D 直播視角＋地板 AR 原型
└── requirements-live.txt        # 本機直播 CV 相依套件（ultralytics, opencv-python, mss, Pillow 等）
```

---

## 快速上手與指令指南

### 1. 安裝相依套件（建議 Python 3.11 + CUDA PyTorch）
```powershell
pip install -r requirements-live.txt
```

### 2. 觀看直播或測試比賽影片（全自動免點擊）
```powershell
# 直接擷取螢幕直播（--monitor 1 主螢幕 / --monitor 2 副螢幕，按 F8 框選播放器）
python scripts/live_screen_watcher.py --source screen --monitor 1 --jersey auto --play-model models/warriors_play_net.pt

# 測試本機影片片段（自動偵測球場、自動切換球衣、進球瞬間彈出戰術名稱）
python scripts/live_screen_watcher.py --source warriors_clip.mp4 --jersey auto --play-model models/warriors_play_net.pt
```

### 3. 直播視窗快捷鍵
| 按鍵 | 功能說明 |
| :---: | --- |
| **`1` / `2` / `3` / `4`** | **一鍵糾正正確答案**（`1`: Split Action、`2`: Thumb Out、`3`: SLOB WTF、`4`: BLOB Rub），即時存檔供重訓 3 倍加權 |
| **`S`** | 點擊畫面上勇士球員胸口，手動鎖定精準球衣顏色 |
| **`B`** | 手動觸發／預覽進球入網金色戰術彈窗 |
| **`A`** | 開關 3D 地板預期跑動黃色箭頭（預設關閉） |
| **`R`** | 手動重置新進攻回合 |
| **`W`** | 螢幕直播模式下重新框選播放器區域 |
| **`P` / `Q`** | 暫停（暫停時亦可按 `1~4` 糾正）／離開程式 |

### 4. 擴充新影片與重新訓練模型
```powershell
# 1. 將新影片放入 train/<戰術名稱>/ 後，自動剪掉非半場片段（特寫／片頭／過場）
python scripts/trim_halfcourt_videos.py --dir train

# 2. 自動擷取新影片的半場進攻軌跡 JSON
python scripts/auto_extract_video.py --source "train/thumb_out/你的影片.mp4" --label thumb_out --prefix thumb_new --jersey gsw

# 3. 使用 RTX 4060 重新訓練模型（自動納入所有 [1~4] 錯題回饋並給予 3 倍加權）
python scripts/train_play_model.py --no-synthetic --real-oversample 20 --seq-len 32 --epochs 65 --lr 2e-3
```
