[My Github URL](https://github.com/MF1102/My-Project)

[My Vercel Homepage](https://myproject-mu-kohl.vercel.app/)

## API Project 簡要說明

### 重點 1

#### 利用 Foreign Key 把 mutiple table 連結到 cartoon table
![](p1.png)

![](p2.png)

### 重點 2

#### 擴充為完整互動式影音平台（預告片播放、後台 CRUD、評論評分、片單收藏與 RWD）
- 在 Supabase 擴充 `description`、`trailer_url` 欄位，並新增透過 Foreign Key 關聯至 `cartoon_19` 的 `reviews_19` 評論評分資料表。
- 前端整合站內 YouTube 預告片播放器、後台管理（`cartoon_19` 與 `mutiple_19` 完整 CRUD）、導覽列下拉式分類選單、即時搜尋、獨立「我的片單」收藏彈窗、最近瀏覽紀錄、一鍵分享連結與 RWD 響應式設計。

---

## API 資料及網路資源來源說明

### 網路資源來源 1
[網路資料 Github URL](https://github.com/withaarzoo/Disney-Hotstar-Clone)
![](p6.png)

---

## 後端 Supabase 資料庫設計

### SQL schema and data

![](p9-1.png)

![](p9-2.png)

![](p9-3.png)

#### => table 1

![](p10-1.png)

![](p10-2.png)

#### => table 2

![](p11-1.png)

![](p11-2.png)

#### => 提供執行一次就可重新建立 schema 及 data 之 SQL 指令

```
CREATE TABLE mutiple_19(
  id serial NOT NULL PRIMARY KEY,
  title VARCHAR(255),
  "img" text,
  "cartoon_id" CHAR(36),
  CONSTRAINT fk_1 FOREIGN KEY ("cartoon_id") REFERENCES cartoon_19(id) on DELETE SET NULL on UPDATE CASCADE
);

ALTER TABLE mutiple_19 ENABLE ROW LEVEL SECURITY;
create policy "Allow SELECT access for all users" on "public"."mutiple_19" as PERMISSIVE for SELECT to public using (true);
create policy "Allow INSERT access for all users" on "public"."mutiple_19" as PERMISSIVE for INSERT to public with check (true);
create policy "Allow UPDATE access for all users" on "public"."mutiple_19" as PERMISSIVE for UPDATE to public using (true) with check (true);
create policy "Allow DELETE access for all users" on "public"."mutiple_19" as PERMISSIVE for DELETE to public using (true);

DROP TABLE mutiple_19;
```

#### => 進階功能資料庫升級 SQL（預告片、簡介與評論評分表 `reviews_19`）

```sql
-- 1. 新增動畫簡介與預告片連結欄位
ALTER TABLE cartoon_19 ADD COLUMN IF NOT EXISTS description TEXT;
ALTER TABLE mutiple_19 ADD COLUMN IF NOT EXISTS trailer_url TEXT;

-- 2. 新增觀眾評論與星等評分資料表（Foreign Key 關聯 cartoon_19）
CREATE TABLE IF NOT EXISTS reviews_19 (
  id SERIAL PRIMARY KEY,
  cartoon_id CHAR(36) NOT NULL,
  author VARCHAR(100) NOT NULL DEFAULT '匿名觀眾',
  rating INT NOT NULL CHECK (rating >= 1 AND rating <= 5),
  comment TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CONSTRAINT fk_reviews_cartoon
    FOREIGN KEY (cartoon_id)
    REFERENCES cartoon_19(id)
    ON DELETE CASCADE
    ON UPDATE CASCADE
);

-- 3. 開啟 RLS 與存取權限
ALTER TABLE reviews_19 ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Allow SELECT reviews for all users" ON public.reviews_19 AS PERMISSIVE FOR SELECT TO public USING (true);
CREATE POLICY "Allow INSERT reviews for all users" ON public.reviews_19 AS PERMISSIVE FOR INSERT TO public WITH CHECK (true);
CREATE POLICY "Allow DELETE reviews for all users" ON public.reviews_19 AS PERMISSIVE FOR DELETE TO public USING (true);
```
---

### 前端程式設計說明

#### => 功能 1
##### 根據時間的轉動，會有一個由右向左的動畫，來顯示不同的內容以及說明

![](p12-1.png)

![](p12-2.png)


#### => 功能 2
##### 當滑鼠移置對應的 card 上，會根據標題所跳出對應的動畫

![](p13-1.png)

![](p13-2.png)

#### => 功能 3
##### 當點擊家庭、動作或科幻分類時，會因 cartoon 的 category 的對應所跳出相應的內容，點擊 all 鍵可顯示全部內容

![](p14-1.png)

![](p14-2.png)

![](p14-3.png)

![](p14-4.png)

#### => 功能 4
##### 點擊 More Movie 鍵，利用 mutiple table 的 Foreign Key 所聯向的 cartoon table id，可顯示相對應的內容

![](p15-1.png)

#### => 功能 5：站內 YouTube 預告片播放
##### 點開動畫詳情 Modal 後，點擊任一季數或劇場版卡片，即可將 `mutiple_19.trailer_url` 自動轉換為 YouTube 內嵌播放器於站內播放；收合或關閉彈窗時自動停止播放。

#### => 功能 6：後台管理（完整 CRUD）
##### 點擊導覽列右上角「管理影片」開啟後台管理視窗，可切換分頁對 `cartoon_19`（動畫主檔）與 `mutiple_19`（季數與預告片連結）進行新增、編輯與刪除，並即時同步更新首頁卡片與分類選單。

#### => 功能 7：觀眾評論與 1～5 星評分系統
##### 在動畫詳情 Modal 下方提供星等選擇與留言表單，送出後寫入 Supabase `reviews_19` 資料表，並自動計算與顯示該動畫的平均星等與總評論數，同時支援刪除評論。

#### => 功能 8：互動式導覽與個人化體驗
##### - **下拉式分類選單**：導覽列平常只顯示 `All` 按鈕與總數，滑鼠移入自動往下展開各分類選項與作品數量，點擊即可篩選並平滑捲動至影片列表。
##### - **即時搜尋**：於導覽列搜尋框輸入動畫名稱、分類或簡介關鍵字，即時過濾卡片並支援一鍵清除。
##### - **我的片單（收藏）**：每張卡片右上角與詳情彈窗皆有愛心收藏按鈕，透過 `localStorage` 持久化儲存，點擊導覽列「我的片單」以獨立彈窗檢視與管理。
##### - **最近瀏覽／繼續觀看**：自動記錄使用者點開過的動畫，並於首頁以由左至右排列方式顯示（附一鍵清除紀錄）。
##### - **分享連結與 Toast 通知**：詳情彈窗支援複製帶 `?cartoon=ID` 參數的分享連結（開啟連結自動彈出該動畫詳情），各項操作皆搭配右下角 Toast 即時提示。

#### => 功能 9：輪播圖效能優化與 RWD 響應式設計
##### 改為固定 DOM 節點循環切換，加上左右切換按鈕、底部圓點指示器、滑鼠移入暫停、鍵盤 `←` / `→` 方向鍵切換與「立即查看」按鈕；並補齊平板與手機斷點的 RWD 排版。


---

### 解決問題說明

#### => 問題 1
##### 因為一開始執行時，沒有包起來會使按鈕無法被選取到，將整段函式包起來即可運行

![](p17.png)

#### => 問題 2
##### 原本無法顯示按鈕，透過寫進監聽後即可執行

![](p18.png)

#### => 問題 3
##### 透過選取 id 來找到相對應資料

![](p19.png)

#### => 問題 4
##### 修正原本 `.modal` 定位被覆蓋與輪播圖無限新增 DOM 節點的問題：將彈窗改為固定置中搭配半透明遮罩與 `Esc` 關閉，並將輪播圖重構為固定節點循環以提升長時間瀏覽效能；同時修正 `<video muted>` 屬性與所有水平滑動區塊的左右按鈕綁定。

---

### 學習甘苦談

#### => 1.
##### 我覺得在做完後，我學到了不只如何去運用Js來讓內容呈現，也練習到SQL的基本指令，因為資料庫的所有內容都是我自己去想且實際操作，我更能知道我所需要的是甚麼。雖然過程中遇到了不少的困難，像是資料無法顯示，或資料無法抓取，但幸運的是最後都有完成，也讓我debug與對前端語言更佳熟練。
