[My Github URL](https://github.com/Lyx1814/1122-js-demo-19)

[My Vercel Homepage](https://1122-js-demo-19.vercel.app/)

## API Project 簡要說明

### 重點 1

#### 利用 Foreign Key 把 mutiple table 連結到 cartoon table
![](p1.png)

![](p2.png)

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

---

### 學習甘苦談

#### => 1.
##### 我覺得在做完後，我學到了不只如何去運用Js來讓內容呈現，也練習到SQL的基本指令，因為資料庫的所有內容都是我自己去想且實際操作，我更能知道我所需要的是甚麼。雖然過程中遇到了不少的困難，像是資料無法顯示，或資料無法抓取，但幸運的是最後都有完成，也讓我debug與對前端語言更佳熟練。
