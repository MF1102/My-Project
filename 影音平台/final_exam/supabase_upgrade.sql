-- ============================================================
-- 影音平台第二點功能：Supabase 資料庫升級腳本
-- 請至 Supabase Dashboard -> SQL Editor 貼上並執行 (Run)
-- ============================================================

-- 1. 在 cartoon_19 新增簡介欄位（選用，讓卡片與詳情頁不再顯示假字）
ALTER TABLE cartoon_19
ADD COLUMN IF NOT EXISTS description TEXT;

-- 2. 在 mutiple_19 新增預告片連結欄位（支援 YouTube 網址或嵌入網址）
ALTER TABLE mutiple_19
ADD COLUMN IF NOT EXISTS trailer_url TEXT;

-- 3. 新增評論與星等評分資料表 reviews_19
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

-- 4. 開啟 reviews_19 的 RLS 並設定存取權限（方便前端直接讀寫）
ALTER TABLE reviews_19 ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Allow SELECT reviews for all users" ON public.reviews_19;
CREATE POLICY "Allow SELECT reviews for all users"
  ON public.reviews_19 AS PERMISSIVE FOR SELECT TO public USING (true);

DROP POLICY IF EXISTS "Allow INSERT reviews for all users" ON public.reviews_19;
CREATE POLICY "Allow INSERT reviews for all users"
  ON public.reviews_19 AS PERMISSIVE FOR INSERT TO public WITH CHECK (true);

DROP POLICY IF EXISTS "Allow DELETE reviews for all users" ON public.reviews_19;
CREATE POLICY "Allow DELETE reviews for all users"
  ON public.reviews_19 AS PERMISSIVE FOR DELETE TO public USING (true);

-- 5. 確認 cartoon_19 與 mutiple_19 皆有完整 CRUD 權限（若原本已設過可略過）
ALTER TABLE cartoon_19 ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Allow ALL cartoon_19 for all users" ON public.cartoon_19;
CREATE POLICY "Allow ALL cartoon_19 for all users"
  ON public.cartoon_19 AS PERMISSIVE FOR ALL TO public USING (true) WITH CHECK (true);

-- 6. (範例資料) 為現有動畫補上 YouTube 預告片連結，可自行修改或透過前端後台編輯
UPDATE mutiple_19 SET trailer_url = 'https://www.youtube.com/watch?v=ofXigq9aIpo' WHERE title LIKE '%間諜家家酒%' AND trailer_url IS NULL;
UPDATE mutiple_19 SET trailer_url = 'https://www.youtube.com/watch?v=MGRm4IzK1SQ' WHERE title LIKE '%進擊的巨人%' AND trailer_url IS NULL;
UPDATE mutiple_19 SET trailer_url = 'https://www.youtube.com/watch?v=VQGCKyvzIM4' WHERE title LIKE '%鬼滅之刃%' AND trailer_url IS NULL;
UPDATE mutiple_19 SET trailer_url = 'https://www.youtube.com/watch?v=pkKu9hLT-t8' WHERE title LIKE '%咒術迴戰%' AND trailer_url IS NULL;
UPDATE mutiple_19 SET trailer_url = 'https://www.youtube.com/watch?v=-G9BqkgZXRA' WHERE title LIKE '%火影忍者%' AND trailer_url IS NULL;
