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
    - [研究動機](#研究動機)
    - [系統四層架構](#系統四層架構)
    - [第三層：兩種模式](#第三層兩種模式)
    - [UX/UI 設計](#uxui-設計)
    - [結論](#結論)
    - [主要參考文獻](#主要參考文獻)
  - [二、影音平台：JavaScript 網頁設計 (1122)](#二影音平台javascript-網頁設計-1122)
    - [每週 Demo 重點](#每週-demo-重點)
    - [期末上機考 f2（2024-06-13，自評 92 分）](#期末上機考-f22024-06-13自評-92-分)
    - [Disney 風格 API 專題](#disney-風格-api-專題)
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
**組員：** 陳冠庭 (412200213)、李沅羲 (413417097)，資工三C

### 執行方式

```bash
# 1. 啟動 FastAPI 伺服器
uvicorn app:app --host 0.0.0.0 --port 8000
# 2. （選用）用 ngrok 產生對外網址
.\ngrok http 8000
```

- 本機測試直接開 http://localhost:8000
- 需先設定環境變數 `GEMINI_API_KEY`
- ngrok 網址是臨時的，每次重開都會變，最新網址記在 `運行網址.md`

### 研究動機

- 市面健身 App 多半只做**影像骨架比對**，算次數或檢查靜態姿勢，看不到使用者的**內在疲勞與心肺壓力**。
- 疲勞時容易出現**代償性發力**，是運動傷害的主因。
- 因此打造「由外而內」的多模態感知：外在用 ST-GCN 看連續動作，內在用 BLE 心率 + rPPG 視覺心率看生理狀態。

### 系統四層架構

| 層級 | 名稱 | 重點 |
| --- | --- | --- |
| 1 | 多模態感知層 | **BLE 心率胸帶**（`hr_service.py`，R-R 區間、HRV）、**YOLOv8-pose** 擷取 17 個關節點、**rPPG** 臉部 ROI 色彩變化 → 去趨勢化 → FFT 推算心率 |
| 2 | 資料分發與融合決策 | **Mode_Selector**：依臉部置信度與 SNR 動態調整兩種心率的權重，互相備援 (Failover)；**Router 狀態機**：心率超過閾值就中斷訓練，切到疲勞防護路徑 |
| 3 | AI 核心評估層 | 居家模式與重訓模式兩套分析（見下方） |
| 4 | 生成式互動層 | **Gemini 2.5 Flash** 把分數與診斷代碼轉成有溫度的中文語音回饋；「**Hey 教練**」語音喚醒，免持操作 |

### 第三層：兩種模式

**居家模式**
- **疲勞路徑（左軌）：** 交給 Strength TrainingAgent，`get_angle` 用向量內積算關節夾角、抓代償動作，觸發 UP/DOWN 放鬆機制，引導離心收縮與呼吸調節。
- **常規路徑（右軌）：** FitnessAgent 建立 `pose_history` 時間滑動窗 →
  - **ST-GCN**：空間邊（骨架連結）+ 時間邊（同關節跨影格）
  - **UnitDiff**：與 Exemplar 標準樣本做對比學習
  - **PoseCrossAttModel**：交叉注意力融合心率與骨架誤差，輸出動作分數 + 診斷代碼

**重訓模式**（深蹲、肩推、划船）
- 用**啟發式幾何演算法**做零延遲意圖識別，取代高延遲的神經網路分類。
- **關節幾何 + FSM**：追蹤髖-膝-踝夾角，UP/DOWN 狀態機切出離心與向心階段。
- **assess_rep 評估引擎**：BLE 為主、rPPG 為備援（優雅降級）；心率越高，同樣的姿勢偏差扣分越重（例如 170 BPM 以上視為力竭代償）。
- 輸出 Rep Score 與診斷代碼（如 `KNEE_CAVE`、`NOT_DEEP_ENOUGH`）。

### UX/UI 設計

- 全中文化、RWD。
- **減法設計**：移除進度條與計時器、縮小評估字級，畫面焦點留給使用者的動作。
- 「視覺極簡、聽覺輔助」：用語音引導修正，幫助進入心流狀態。

### 結論

- 雙軌心率在晃動、光影變化、流汗等情境下，決策心率準確率維持 **95% 以上**。
- ST-GCN + UnitDiff 能精準計數，並抓出膝蓋內夾、腰部下沉等動態瑕疵。
- 未來方向：擴充 Exemplar 樣本庫支援器械訓練、提升 rPPG 在低光源下的抗噪能力。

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

### Disney 風格 API 專題

來源：[project_19.md](./影音平台/final_exam/md/project_19.md)

- **資料庫設計：** `mutiple_19` 用 **Foreign Key** (`cartoon_id`) 連到 `cartoon_19`；開啟 RLS 並設 SELECT / INSERT / UPDATE / DELETE 政策。
- **前端功能：**
  1. 輪播動畫：依時間由右向左切換內容
  2. 滑鼠移到 card 上會跳出對應動畫
  3. 分類篩選（家庭 / 動作 / 科幻 / all）
  4. **More Movie**：透過 Foreign Key 顯示對應的內容
- **遇到的問題：** 函式沒包起來導致按鈕選不到 → 整段包起來；按鈕不顯示 → 改寫進事件監聽；用 id 找對應資料。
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
| 前端 | HTML、CSS / SCSS、RWD（breakpoints、Grid `minmax`）、JavaScript（DOM、ES Module、Promise、async/await、Fetch / XHR） |
| 後端 / 資料庫 | Supabase（PostgreSQL、Storage、RLS、Foreign Key）、FastAPI |
| AI / 感測 | YOLOv8-pose、ST-GCN、Cross-Attention、對比學習、rPPG + FFT、BLE GATT、Gemini 2.5 Flash |
| 部署 / 工具 | Git / GitHub、Vercel、ngrok |
