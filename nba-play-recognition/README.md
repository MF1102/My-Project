# 金州勇士隊 · 3D 直播視角 NBA 即時戰術跑動辨識系統

以**金州勇士隊（Golden State Warriors）**傳切與無球跑動體系為核心，支援從 **3D NBA 直播轉播視角** 即時解算動態球場透視（Homography $H_t$）、反投影至 2D 標準半場，並進行**漸進式戰術辨識（Progressive Recognition）**：
- **跑動進行中 (`DEVELOPING`)**：動態更新各候選戰術機率（例如 `Split Action` 與 `Split Slip` 前段重疊拉鋸、關鍵切入點後分流）。
- **戰術跑出來 (`CONFIRMED`)**：鎖定戰術名稱與左右發動側，自動顯示**標準球員跑動圖**並在 3D 轉播球場地板疊加 AR 跑動箭頭（$H_t^{-1}$）。
- **戰術沒跑出來 (`INCOMPLETE`)**：偵測跑動中斷／受阻／轉單打，列出中斷前最有可能的 **Top-3 候選戰術**與尚未完成的關鍵動作。

---

## 專案結構

```text
nba-play-recognition/
├── .agents/rules/
│   └── project-context.md      # Antigravity / VS Code 自動載入的專案記憶與開發脈絡
├── src/
│   ├── playbook.py             # 金州勇士隊 8 套經典半場戰術（50ft x 47ft 座標與動作節點）
│   ├── dataset.py              # 合成 2D 追蹤資料產生器 + SportVU 相容 JSON 匯出
│   ├── recognizer.py           # 漸進式辨識引擎（角色置換不變 + 左右鏡像 + Prefix-DTW + 三態機）
│   ├── homography.py           # 3D 轉播相機投影 + 14 球場地標 + Normalized DLT & RANSAC 求解器
│   └── broadcast_pipeline.py   # 3D 直播框腳底反投影 + 空中籃球視差修正 + 遮擋容錯管線
├── scripts/
│   ├── evaluate.py             # 2D 軌跡 240 回合基準測試
│   ├── evaluate_broadcast_3d.py# 3D 直播視角 128 回合端到端基準測試
│   └── live_screen_watcher.py  # 本機電腦看直播即時擷取＋YOLOv11＋AR HUD 工具
├── web/
│   ├── index.html              # 2D 半場漸進辨識互動原型
│   └── broadcast_3d.html       # 3D 直播視角＋YOLO 框＋即時 H_t 反投影＋地板 AR 原型
├── requirements-live.txt       # 本機直播 CV 相依套件（ultralytics, opencv-python, mss 等）
└── data/
    └── sample_dataset.json     # SportVU 格式範例資料
```

---

## 基準實測表現

### 1. 2D 追蹤漸進辨識（240 回合：160 完整 + 80 中斷）
- **25% 進度**：Top-1 **94.4%** / Top-3 **100.0%**；**50%–100% 進度**：Top-1 **100.0%**
- **完整鎖定與左右方向正確率**：**160 / 160 (100.0%)**
- **中斷偵測**：正確標記未跑出 **78 / 80 (97.5%)**，Top-3 候選命中 **80 / 80 (100.0%)**

### 2. 3D 直播視角端到端（128 回合：TV 主播鏡頭動態 Pan/Zoom + YOLO 像素噪點 + 離群關鍵點 + 5% 遮擋 + 空中籃球視差）
- **3D→2D 地板反投影平均誤差**：**0.51 ft**（約 15 公分）
- **端到端串流延遲（RANSAC $H_t$ + 辨識引擎）**：**19.10 ms / 次**（`52.3 Hz`）
- **完整戰術鎖定與名稱正確率**：**80 / 80 (100.0%)**
- **中斷戰術偵測與 Top-3 候選命中率**：**48 / 48 (100.0%)**

---

## 在自己電腦上執行直播辨識

```bash
# 1. 安裝本機電腦視覺與螢幕擷取相依套件（建議 Python 3.10+）
pip install -r requirements-live.txt

# 2. 先用一段勇士比賽影片片段測試
python scripts/live_screen_watcher.py --source warriors_clip.mp4 --jersey blue

# 3. 看直播時直接擷取螢幕即時辨識（--monitor 1 代表主螢幕）
python scripts/live_screen_watcher.py --source screen --monitor 1 --jersey blue
```
操作快捷鍵：`r` 重置新回合、`c` 重新校準球場 4 點、`q` 離開。
