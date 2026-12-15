# My-Project 重點整理

> 本文件彙整 `My-Project` 底下所有資料夾內 md 檔的重點，點各段落的「來源」可以打開原始檔。

- GitHub：https://github.com/MF1102/My-Project
- Vercel：https://myproject-mu-kohl.vercel.app/
- 作者：李沅羲（淡江大學 資訊工程系）

## 目錄

- [My-Project 重點整理](#my-project-重點整理)
  - [目錄](#目錄)
  - [專案結構](#專案結構)
  - [一、專題 final：疲勞感知 AI 教練](#一專題-final疲勞感知-ai-教練)
    - [執行方式](#執行方式)
    - [研究動機與整體目的](#研究動機與整體目的)
    - [團隊分工與個人負責模組](#團隊分工與個人負責模組)
    - [系統四層架構](#系統四層架構)
    - [第三層：兩種模式](#第三層兩種模式)
    - [UX/UI 設計](#uxui-設計)
    - [模型選擇與方法比較](#模型選擇與方法比較)
    - [資料集規模與 8GB VRAM 優化](#資料集規模與-8gb-vram-優化)
    - [量化實驗結果與延遲效能](#量化實驗結果與延遲效能)
    - [系統限制與未來改善方向](#系統限制與未來改善方向)
    - [結論](#結論)
    - [主要參考文獻](#主要參考文獻)
  - [二、影音平台：JavaScript 網頁設計 (1122)](#二影音平台javascript-網頁設計-1122)
    - [每週 Demo 重點](#每週-demo-重點)
    - [期末上機考 f2（2024-06-13，自評 92 分）](#期末上機考-f22024-06-13自評-92-分)
    - [Disney 風格 API 專題（互動式影音平台）](#disney-風格-api-專題互動式影音平台)
  - [三、myself：靜態網頁個人 Portfolio (1121)](#三myself靜態網頁個人-portfolio-1121)
    - [期末 Project 三大部分](#期末-project-三大部分)
    - [各頁面與參考資源](#各頁面與參考資源)
    - [期中上機考-2（2023-11-16）](#期中上機考-22023-11-16)
  - [技術總覽](#技術總覽)

---

## 專案結構

| 資料夾 | 內容 | 入口 |
| --- | --- | --- |
| `專題final/` | 畢業專題：疲勞感知 AI 健身教練（Python / FastAPI） | [index.html](./專題final/index.html) |
| `影音平台/` | JavaScript 網頁設計課程每週 demo、期中期末考、Disney 風格 API 專題 | [index.html](./index.html)（首頁） |
| `myself/` | 靜態網頁課程期末個人 Portfolio（Hero / Resume / Gallery / Learning / Target） | [index.html](./myself/index.html) |

---

## 一、專題 final：疲勞感知 AI 教練

來源：[專題final/README.md](./專題final/README.md)、[運行網址.md](./專題final/運行網址.md)

**題目：** 基於混合專家系統之疲勞感知 AI 教練：融合時空圖卷積與雙軌生理感測
**組員：** 陳冠庭 (412200213)、李沅羲 (413417097)，資工四C

### 執行方式

```bash
# 1. 安裝依賴並設定環境變數（填入 GEMINI_API_KEY，選填 BLE_HR_ADDRESS）
pip install -r requirements.txt
copy .env.example .env

# 2. 啟動 FastAPI 伺服器
uvicorn app:app --host 0.0.0.0 --port 8000

# 3. （選用）用 ngrok 產生對外網址
.\ngrok http 8000
```

- 本機測試直接開 http://localhost:8000 ；若未設定 `GEMINI_API_KEY`，系統會自動切換為內建規則式教練回饋。
- ngrok 網址是臨時的，每次重開都會變，最新網址記在 `運行網址.md`。
- **進階功能入口**：
  - **🧪 Demo / 效能面板**（右上角預設收合）：即時監控 WebSocket 端到端延遲（ms / FPS），支援「模擬心率滑桿」與「模擬 BLE 斷線 → rPPG 接管」測試。
  - **⏹️ 停止並結算**：自動彈出個人訓練總結報告（心率四區間分布、AI 教練總評、JSON 下載），並保存至本地 SQLite 歷史紀錄（`GET /api/history`）。
  - **Apple Watch 心率串接（`POST /api/hr`）**：支援接收 Apple Watch（`apple_watch/WatchHRSender.swift`）、iOS 捷徑或 Webhook 推播即時心率（`{"hr": 132, "source": "AppleWatch"}`），逾時 10 秒自動降級回 BLE 或 rPPG。

### 研究動機與整體目的

- **痛點**：市面健身 App 多半只做**影像骨架比對**，看不到使用者的**內在疲勞與心肺壓力**；力竭時容易出現**代償性發力**造成運動傷害。
- **四大研究目的**：
  1. **混合專家（MoE）場景自適應評估**：`WebModeSelector` 自動分流至居家徒手專家（`FitnessAIAgent`）或大重量重訓專家（`StrengthTrainingAgent`）。
  2. **高可用雙軌生理感測與優雅降級**：結合 BLE 胸帶與非接觸式 rPPG，未配戴或斷訊時無縫切換。
  3. **消費級 8GB VRAM 訓練與即時部署**：針對約 30 萬筆動作資料設計低顯存管線與輕量化模型。
  4. **零視覺干擾與免持語音互動**：整合 `Gemini 2.5 Flash`、「Hey 教練」語音喚醒與減法式 RWD 介面。

### 團隊分工與個人負責模組

| 成員 | 主要負責領域 | 負責模組與工作內容 |
| :---: | :--- | :--- |
| **李沅羲** | 資料集與模型訓練、重訓模式專家、前後端串流與語音介面 | 蒐集整理約 30 萬筆資料與多模態對齊（`models/mmfit_dataset.py`），在 8GB VRAM 完成 `ST-GCN` / `PoseCrossAttModel` 訓練並建置 `exemplar_bank.pt`；獨立開發 `AI_Agent_Strength_Training.py`（啟發式幾何、FSM、`assess_rep`、非同步 Gemini 串接）；開發 `index.html`（極簡 RWD、Web Speech API 喚醒與 TTS）及 `app.py`（FastAPI WebSocket 與 ngrok 部署）。 |
| **陳冠庭** | 雙軌生理訊號處理、智能分流引擎、居家模式整合 | 開發 `hr_service.py`（BLE GATT、R-R 區間與自動重連）與 `rPPG_service.py`（臉部 ROI、POS 色差投影與 FFT）；開發 `Mode_Selector.py`；整合 `AI_Agent_crossatt_multimodal_merged.py` 雙軌容錯切換與線上推論。 |

### 系統四層架構

| 層級 | 名稱 | 重點 |
| --- | --- | --- |
| 1 | 多模態感知層 | **BLE 心率胸帶**（`hr_service.py`，R-R 區間、HRV）、**Apple Watch / HTTP API**（`POST /api/hr`）、**YOLOv8n-pose** 擷取 17 個關節點、**rPPG**（臉部關鍵點動態追蹤額頭 ROI → POS 色差投影 → Butterworth 帶通濾波 `0.75–3.0 Hz` → 自適應 FPS / FFT 推算心率） |
| 2 | 資料分發與融合決策 | **Mode_Selector**：依臉部置信度與 SNR 動態調整兩種心率的權重，互相備援 (Failover)；**Router 狀態機**：心率超過閾值就中斷訓練，切到疲勞防護路徑 |
| 3 | AI 核心評估層 | 居家模式與重訓模式兩套分析（見下方） |
| 4 | 生成式互動層 | **Gemini 2.5 Flash** 把分數與診斷代碼轉成 20 字內有溫度的繁中語音回饋；「**Hey 教練**」語音喚醒，免持操作 |

### 第三層：兩種模式

**居家模式**
- **疲勞路徑（左軌）：** 交給 `StrengthTrainingAgent`，`get_angle` 用向量內積算關節夾角、抓代償動作，觸發 UP/DOWN 放鬆機制，引導離心收縮與呼吸調節。
- **常規路徑（右軌）：** `FitnessAIAgent` 建立 50 幀 `pose_history` 時間滑動窗 →
  - **ST-GCN**：空間邊（25 點骨架連結）+ 時間邊（同關節跨影格）
  - **UnitDiff**：與 `exemplar_bank.pt` 標準樣本做對比殘差學習
  - **PoseCrossAttModel**：門控交叉注意力融合心率與骨架誤差，輸出動作分數 + 診斷代碼

**重訓模式**（深蹲、肩推、划船）
- 用**啟發式幾何演算法**做零延遲意圖識別，取代高延遲的神經網路分類。
- **關節幾何 + FSM**：追蹤髖-膝-踝夾角，UP/DOWN 狀態機切出離心與向心階段。
- **assess_rep 評估引擎**：BLE 為主、rPPG 為備援（優雅降級）；心率越高，同樣的姿勢偏差扣分越重（例如 170 BPM 以上視為力竭代償）。
- 輸出 Rep Score 與診斷代碼（如 `KNEE_CAVE`、`NOT_DEEP_ENOUGH`、左右不對稱代償 `ASYMMETRY`）。

### UX/UI 設計

- 全中文化、RWD。
- **減法設計**：移除進度條與計時器、縮小評估字級，畫面焦點留給使用者的動作。
- 「視覺極簡、聽覺輔助」：用語音引導修正，支援「Hey 教練」喚醒與 Barge-in 打斷，幫助進入心流狀態。

### 模型選擇與方法比較

| 任務階段 | 採用方案 | 相較候選方案的優勢 |
| --- | --- | --- |
| 姿態擷取 | **YOLOv8n-pose**（約 6.8 MB） | 比 MediaPipe 更抗全身大範圍移動與側面遮擋，比 HRNet 省顯存與算力 |
| 居家連續動作 | **ST-GCN** | 處理 `(3, 50, 25, 1)` 骨架圖，比 3D CNN（`I3D`）省 VRAM 且不受背景光影干擾，比單幀 2D 具時序資訊 |
| 重訓複合動作 | **啟發式幾何 + FSM** | 零神經網路延遲，直接輸出明確物理角度（如深蹲 `≤110°`），可解釋性高 |
| 評分與融合 | **UnitDiff + PoseCrossAttModel** | 透過 L2 正規化殘差與可學習門控 `tanh(alpha)`，避免直接 Concat 被單一模態主導 |
| 語音指導 | **Gemini 2.5 Flash**（非同步） | 比罐頭語音具動態個人化能力，比 Pro 模型首字延遲更低 |

### 資料集規模與 8GB VRAM 優化

- **資料規模**：使用約 **30 萬筆**健身影片（QEVD 超過 140 類動作 + MM-Fit 心率對齊），離線轉為骨架序列並透過 ST-GCN 壓縮成約 **565 KB** 的 `exemplar_bank.pt` 供毫秒級比對。
- **8GB VRAM 三大優化**：
  1. **記憶體映射按需讀取**：`np.load(..., mmap_mode='r')` 僅讀取當下 Batch 區間，避免 OOM。
  2. **固定時間視窗（`T=50`）**：超長截斷、不足補零，固定輸入形狀 `(3, 50, 25, 1)`，消除顯存峰值。
  3. **輕量化網路與無梯度推論**：`hidden=128`、2 層 GatedCrossAttentionBlock（4 Heads），ST-GCN 權重約 12.4 MB、融合模型約 19.1 MB，搭配 `torch.no_grad()`。

### 量化實驗結果與延遲效能

於 **MM-Fit 10 類動作**進行嚴格跨受試者（Cross-Subject）評估（`ST-GCN` 參數量 `3,076,682`）：

- **動作辨識準確率**
  - **Hold-out（8 位未見受試者，4,357 視窗 / 229 組）**：Window Acc **98.71%**、Macro-F1 **98.69%**、Segment Acc **98.25%**、Top-3 **100.00%**、ECE `0.0087`。
  - **5-Fold 跨受試者 OOF（全 21 位，12,141 視窗 / 616 組）**：Window Acc **98.76%**（各折平均 `98.74% ± 1.70%`）、Macro-F1 **98.82%**、Segment Acc **98.70%**、ROC-AUC `0.99969`、ECE `0.0076`；21 位中有 18 位動作組達 100%。
- **生理訊號消融實驗（18 組受試者，Test 6 位 / 3,272 視窗）**
  - `Pose-Only ST-GCN`：Window Acc **96.79%**、Segment Acc **98.22%**，但生理過載／急升風險偵測率 **0%**。
  - `Pose + HR ST-GCN`：Window Acc **94.83%**（-1.96%，因跨受試者基礎心率差異與生理延遲），但高強度過載／急升風險偵測率 **100%**（232 / 232 視窗，佔測試集 7.09%）。
  - **架構印證**：證明「視覺骨架專責動作辨識、雙軌心率獨立驅動疲勞防護狀態機與 Gemini 決策」的**解耦設計**最佳，同時保有 98.76% 辨識精度與 100% 過載預警。
- **推論延遲（`Batch=1` 端到端）與防阻塞串流**
  - **RTX 4060 Laptop GPU**：Pose-Only **8.583 ms（116.5 FPS）**、Pose+HR **8.990 ms（111.2 FPS）**（僅增 +0.407 ms；`Batch=64` 吞吐 `690.9 samples/sec`）。
  - **純 CPU**：Pose-Only **27.200 ms（36.8 FPS）**、Pose+HR **28.214 ms（35.4 FPS）**，皆優於即時 30 FPS（≤33.3 ms）。
  - **四層防阻塞機制**：前端 `640×480` JPEG 0.4 + `isProcessing` Frame-Locking（1500 ms 超時解鎖）、重訓零 NN 開銷、居家 `deque(50)` 滑動視窗、Gemini 獨立背景執行緒非同步呼叫。

### 系統限制與未來改善方向

- **近期已升級項目**：`rPPG_service.py` 已升級為 YOLOv8-pose 動態額頭 ROI、POS 色差投影、Butterworth 帶通濾波（`0.75–3.0 Hz`）與前 60 幀暖機；已完成 `WebModeSelector` 真實雙軌心率接入、`FitnessAIAgent` 動態 `hr_norm` 傳入、重訓 `ASYMMETRY` 檢測，以及 `app.py` 即時端到端延遲／FPS 遙測。
- **目前限制**：單視角 2D 缺乏 Z 軸深度；rPPG 在極低光源、強背光、頻閃或背對鏡頭時光學雜訊仍高（需 60 幀暖機）；HRV（SDNN / RMSSD）尚未獨立作為模型輸入且 `gym` 器械樣本待擴充；尚未建立多款行動端與 4G/5G 跨網路長期壓測報表，且語音喚醒依賴瀏覽器 `Web Speech API`。
- **未來方向**：串接 2D-to-3D 姿態提升（MotionBERT / VideoPose3D）、進一步強化動態 rPPG 抗噪能力、打通 HRV 與 `%HRR` 閉環及跨裝置壓測、擴充 `gym` 器械範本與導入本地語音辨識（Whisper Tiny / WebGPU）。

### 結論

- 雙軌心率在晃動、光影變化、流汗等情境下維持 **95% 以上**決策心率準確率，搭配解耦式疲勞防護狀態機達成 100% 生理過載預警。
- ST-GCN 在 5-Fold 跨受試者評估達 **98.76%** 準確率，且於 GPU / CPU 皆能以高於 30 FPS 即時推論。
- 搭配 Gemini 2.5 Flash、減法式 UI 與「Hey 教練」免持語音互動，打造兼顧安全與心流體驗的居家／重訓 AI 教練。

### 主要參考文獻

YOLOv8 (Ultralytics, 2023)、Gemini 2.5 Flash (Google DeepMind)、ST-GCN (Yan et al., AAAI 2018)、rPPG (De Haan 2013; Wang 2016)、Attention Is All You Need (Vaswani 2017)、SimCLR (Chen 2020)、HRV 指標 (Shaffer 2017) 等。

---

## 二、影音平台：JavaScript 網頁設計 (1122)

舊課程 Repo：https://github.com/Lyx1814/1122-js-demo-19

### 每週 Demo 重點

來源：`影音平台/demo/md/` 下的 w01 ~ w15 md 檔

| 週次 | 主題 | 重點內容 |
| --- | --- | --- |
| [W01](./影音平台/demo/md/w01-dom_19/w01_19.md) | DOM | 顯示標題，實作加、減、乘、除函式 |
| [W02](./影音平台/demo/md/w02_tictactoe_19/w02_19.md) | 井字遊戲 | CSS 版面、reset 按鈕、`checkWin(player)` / `winMessage(player)`、平手判斷 |
| [W03](./影音平台/demo/md/w03_basics_19/w03_19.md) | JS 基礎 | 攝氏/華氏溫度轉換（console 與網頁版）、從 `data_xx.js` import 資料、找最高與最低分 |
| [W04](./影音平台/demo/md/w04_basics_19/w04_19.md) | JS 基礎 2 | Counter 計數器、Tours 顯示 JSON 陣列資料、BMI 計算與建議 |
| [W05](./影音平台/demo/md/w05_menu_19/w05_19.md) | Mega Menu | 用 megamenu 串 W1~W4 demo、部署到 Vercel、加 GitHub / globe 圖示、從 JSON 陣列產生菜單與分類按鈕 |
| [W06](./影音平台/demo/md/w06_modal_19/w06_19.md) | Filter & Modal | 動態產生分類、篩選按鈕（breakfast / lunch / all）、開啟與關閉 Modal |
| [W10](./影音平台/demo/md/w10_mid21_19/w10_19.md) | Supabase 入門 | 建立 `product_xx` table、上傳圖片到 Storage、取資料顯示在 console 和頁面 |
| [W11](./影音平台/demo/md/w11_mid21_19/w11_19.md) | 非同步 | 期中考 p2、p3 解答，Promise、async/await |
| [W12](./影音平台/demo/md/w12_mid21_19/w12_19.md) | AJAX | 讀文字檔、XHR、Fetch API vs XHR 比較、async/await 取 JSON |
| [W13](./影音平台/demo/md/w13_menu_19/w13_19.md) | Supabase 菜單 | 從本機 `/api/data_xx.json` 取資料、建 `menu_xx` table 與 **RLS 讀取政策**、`menuSupa.js`、建 `company_xx` / `store_xx` |
| [W14](./影音平台/demo/md/w14_products_19/w14_19.md) | 產品頁三種資料來源 | 外部 API、本機 JSON、Supabase；用 SQL 建 `company_xx` / `products_xx` schema |
| [W15](./影音平台/demo/md/w15_products_19/w15_19.md) | 公司篩選 | 用 SCSS 做篩選選單、依公司篩選產品（兩種實作）、整合進 project-demo |

> 每週都有 git commit 紀錄（W01-P1 ~ Wxx-Pn），最後一題固定是 `git logs`。

### 期末上機考 f2（2024-06-13，自評 92 分）

來源：[f2_19.md](./影音平台/demo/w17_finalexam_19/md_19/f2_19.md)（另拆成 [f2_19-1.md](./影音平台/demo/w17_finalexam_19/md_19/f2_19-1.md)、[f2_19-2.md](./影音平台/demo/w17_finalexam_19/md_19/f2_19-2.md)、[f_19-3.md](./影音平台/demo/w17_finalexam_19/md_19/f_19-3.md)）

| 題目 | 配分 | 內容 |
| --- | --- | --- |
| P1-1 ~ P1-4 | 40% | GitHub repo 整理、W10~W15 git log、把 W15 部署到 Vercel、用 SQL 建 `blog_f2_xx` 並匯入 6 筆資料 |
| P2 | 20% | 用 theme-crown 做靜態頁：Shop_xx、logo、category 切換（依學號決定 category） |
| P3 | 15% | 用 SQL `create table` 建 `store_f2_xx`，`insert into` 匯入資料並 `select` 篩選 |
| P4 | 15% | category 頁的圖片改從 Supabase 取得 |
| P5 | 10% | overview 頁兩個 category 各 4 張圖改從 Supabase 取得（用 `slice` 取前四筆） |

### Disney 風格 API 專題（互動式影音平台）

來源：[project_19.md](./影音平台/final_exam/md/project_19.md)

- **資料庫設計（Supabase）：**
  - `mutiple_19` 用 **Foreign Key** (`cartoon_id`) 連到 `cartoon_19`，並擴充 `cartoon_19.description` 與 `mutiple_19.trailer_url` 欄位。
  - 新增 `reviews_19` 評論評分表（Foreign Key 關聯 `cartoon_19`，含 1～5 星 `CHECK` 約束），各表皆開啟 RLS 與公開 CRUD 政策。
- **前端核心與擴充功能：**
  1. **輪播圖優化與 RWD**：重構為固定 DOM 節點循環切換，支援左右按鈕、圓點指示器、滑鼠移入暫停、鍵盤 `←` / `→` 切換與「立即查看」，並補齊平板／手機斷點排版。
  2. **影片卡片與 More Movie**：滑鼠移入播放對應預覽動畫；點擊 **More Movie** 透過 Foreign Key 載入該動畫的季數與劇場版。
  3. **站內 YouTube 預告片播放**：在動畫詳情 Modal 點擊季數／劇場版卡片，自動將 `trailer_url` 轉為 YouTube 內嵌播放器，收合或關閉時自動停止播放。
  4. **後台管理（完整 CRUD）**：右上角「管理影片」可分頁對 `cartoon_19` 與 `mutiple_19` 進行新增、編輯、刪除，即時同步首頁卡片與分類選單。
  5. **觀眾評論與 1～5 星評分**：詳情 Modal 支援星等留言寫入 `reviews_19`、自動計算平均星等與總評論數，並可刪除評論。
  6. **互動式導覽與個人化體驗**：導覽列 `All` 下拉式分類選單（顯示各類數量並平滑捲動）、即時關鍵字搜尋、我的片單收藏（`localStorage` 持久化 + 獨立管理彈窗）、最近瀏覽／繼續觀看紀錄、帶 `?cartoon=ID` 參數的一鍵分享連結與右下角 Toast 通知。
- **解決問題：** 函式未包覆導致按鈕選不到 → 封裝並改寫進事件監聽；修正 `.modal` 定位覆蓋（改固定置中遮罩與 `Esc` 關閉）、輪播圖無限新增 DOM、`<video muted>` 屬性與水平滑動按鈕綁定。
- **參考資源：** [Disney-Hotstar-Clone](https://github.com/withaarzoo/Disney-Hotstar-Clone)
- **心得：** 練到 JS 呈現內容和 SQL 基本指令，也更熟悉 debug。

---

## 三、myself：靜態網頁個人 Portfolio (1121)

來源：[myself/md/myself.md](./myself/md/myself.md)、[w10_mid2_xx.md](./myself/demo/w11_mid-2_19/md_19/w10_mid2_xx.md)

舊課程 Repo：https://github.com/Lyx1814/1121-sweb-demo-212410319

### 期末 Project 三大部分

| 部分 | 配分 | 內容 |
| --- | --- | --- |
| Part 1 個人化 Portfolio | 60% | 要有 header、footer，以及 Hero、Resume、Gallery，另外加了 Learning、Target 頁 |
| Part 2 響應式網頁 | 20% | 至少 3 個斷點（desktop / tablet / phone），同時使用 breakpoints 和 `minmax` |
| Part 3 Class Demo | 20% | W2~W7、W11~W16 每週 demo 都要能從 Gallery 連結並正確執行 |

### 各頁面與參考資源

| 頁面 | 檔案 | 參考來源 |
| --- | --- | --- |
| Hero 主頁 | [index.html](./myself/index.html) | 相片互動 (CodePen t_afif)、星星特效 (juejin) |
| Resume 履歷 | [resume.html](./myself/resume.html) | CodePen knaman2609 |
| Gallery 作品集 | [gallery.html](./myself/gallery.html) | 文字響應式 (CodePen argyleink)、CodePen pehaa |
| Learning 心得 | [learning.html](./myself/learning.html) | 響應式 (CodePen havardob) |
| Target 目標 | [target.html](./myself/target.html) | 響應式 (CodePen havardob) |

- Gallery 用每週的 index 檔連到各週 demo，每週 demo 都加了 navbar。
- 每週 demo 已複製到 `myself/demo/`。

### 期中上機考-2（2023-11-16）

| 題目 | 配分 | 內容 |
| --- | --- | --- |
| P1 | 15% | 8 張圖片，每行 4 張 |
| P2 | 25% | 響應式：<500px 1 張 → 500~700px 2 張 → … → 1300px 以上 6 張 |
| P3-1 / P3-2 | 30% | 補 CSS 完成卡片；用 **CSS Grid + `minmax`** 做 6 張產品圖響應式 |
| P4 | 15% | 用 CSS 和 JS 做選單切換頁面 |
| P5 | 15% | **navbar-fixed**：捲動超過 100px 才出現固定選單，並能跳到 W1-intro、W2-card |

---

## 技術總覽

| 類別 | 技術 |
| --- | --- |
| 前端 | HTML、CSS / SCSS、RWD（breakpoints、Grid `minmax`）、JavaScript（DOM、ES Module、Promise、async/await、Fetch / XHR、`localStorage`、Web Speech API / TTS） |
| 後端 / 資料庫 | Supabase（PostgreSQL、Storage、RLS、Foreign Key）、FastAPI（WebSocket / REST API）、SQLite |
| AI / 感測 | YOLOv8n-pose、ST-GCN、Gated Cross-Attention、UnitDiff 對比學習、rPPG（動態 ROI / POS / Butterworth / FFT）、BLE GATT、Apple Watch 心率推播、Gemini 2.5 Flash |
| 部署 / 工具 | Git / GitHub、Vercel、ngrok |
