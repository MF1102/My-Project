-- 主table
CREATE TABLE cartoon_19 (
    id CHAR(36) NOT NULL PRIMARY KEY,
    title VARCHAR(255),
    img VARCHAR(500)
);

-- 第二 table
CREATE TABLE mutiple_19 (
    id serial NOT NULL PRIMARY KEY,
    title VARCHAR(255),
    img text,
    CONSTRAINT fk_1 FOREIGN KEY ("cartoon_id") REFERENCES cartoon_19(id) on DELETE SET NULL on UPDATE CASCADE);
);

INSERT INTO cartoon_19(id, title, img)
VALUES
(1, '間諜家家酒', 'https://prod-ripcut-delivery.disney-plus.net/v1/variant/disney/195FA26BCD32FDF63BE24D748034DAFCA543775E64C0E9FC5A747EA0E70B0081/scale?width=1200&amp;aspectRatio=1.78&amp;format=webp'),
(2, '五等分的新娘', 'https://live.staticflickr.com/65535/53103888422_d80a1dbb18_c.jpg'),
(3, '火影忍者', 'https://img.cbook.tw/2022/10/1664957343-36ff2a04769eabe5add432acd7a0b292.jpg'),
(4, '進擊的巨人', 'https://d3gjxtgqyywct8.cloudfront.net/o2o/image/20b0a5de-bb89-4775-a6b9-a13e15f8a157.jpg'),
(5, '影子籃球員', 'https://static.popdaily.com.tw/u/202302/64ce50f3-d100-405e-b290-8d8caa0580d4.jpeg'),
(7, '鬼滅之刃', 'https://hips.hearstapps.com/hmg-prod/images/demondemon-6433b363650f3.jpg?crop=1.00xw:0.704xh;0,0.114xh&resize=640:*'),
(8, '咒術迴戰', 'https://img.mintnews.tw/userfiles/sm/sm640_images_A1/26619/2021111258622417.jpg')

DELETE FROM cartoon_19
WHERE id = '8';

INSERT INTO Cards_19(Cards_id, title, img)
VALUES
(1, '間諜家家酒', './cartoon_img/Card_img/'),
(2, '五等分的新娘', 'https://live.staticflickr.com/65535/53103888422_d80a1dbb18_c.jpg'),
(3, '火影忍者', 'https://img.cbook.tw/2022/10/1664957343-36ff2a04769eabe5add432acd7a0b292.jpg'),
(4, '進擊的巨人', 'https://d3gjxtgqyywct8.cloudfront.net/o2o/image/20b0a5de-bb89-4775-a6b9-a13e15f8a157.jpg'),
(5, '影子籃球員', 'https://static.popdaily.com.tw/u/202302/64ce50f3-d100-405e-b290-8d8caa0580d4.jpeg'),
(7, '鬼滅之刃', 'https://hips.hearstapps.com/hmg-prod/images/demondemon-6433b363650f3.jpg?crop=1.00xw:0.704xh;0,0.114xh&resize=640:*'),
(8, '咒術迴戰', 'https://img.mintnews.tw/userfiles/sm/sm640_images_A1/26619/2021111258622417.jpg')

INSERT INTO cartoon_19(id, title, img)
VALUES
(6, '鬼滅之刃', 'https://hips.hearstapps.com/hmg-prod/images/demondemon-6433b363650f3.jpg?crop=1.00xw:0.704xh;0,0.114xh&resize=640:*'),
(7, '咒術迴戰', 'https://img.mintnews.tw/userfiles/sm/sm640_images_A1/26619/2021111258622417.jpg')


INSERT INTO cartoon_19(Family_id, title, img, id)
VALUES
(1, '間諜家家酒第一季', 'https://p-cdnstatic.svc.litv.tv/pics/54820-000000-488036.jpg', 1),
(2, '間諜家家酒第二季', 'https://p2.bahamut.com.tw/B/2KU/97/b20cf156cf8ff5fa0b3d6ea0ca1n8hd5.JPG?v=1694686270457', 1),
(3, '間諜家家酒劇場版','https://img.4gamers.com.tw/ckfinder/images/Katy/animation%2005/231030-spy-01.jpg?versionId=sExF7JIqO6EsqwahPqCQHoJA_ihkLbft', 1)

INSERT INTO Five_bride_19(Bride_id, title, img, id)
VALUES
(1, '五等分的新娘第一季', 'https://gcs.rimg.com.tw/g2/2/f2/f8/22028870097656_909.jpg', 2),
(2, '五等分的新娘第二季', 'https://p2.bahamut.com.tw/B/2KU/88/df008e5b90171164a6aa6f39d31a2sc5.JPG', 2),
(3, '五等分的新娘第三季', 'https://p2.bahamut.com.tw/B/2KU/80/c99215553b66cf360edc584bf11lka85.JPG', 2)

INSERT INTO Ninja_19(Ninja_id, title, img, id)
VALUES
(1, '火影忍者', 'https://hips.hearstapps.com/hmg-prod/images/f6z9it2auamxtun-65e9de56d27a7.jfif?crop=1xw:1xh;center,top&resize=980:*', 3),
(2, '火影忍者疾風傳', 'https://shows.cts.com.tw/shows_img/upload/images/14_600.jpg', 3),
(3, '火影忍者博人傳', 'https://encrypted-tbn0.gstatic.com/images?q=tbn:ANd9GcQlnE-mXPNBAnRiRvtOeuOVLnaQUH8X0aXP3WqXqkfdMQ&s', 3)

INSERT INTO Giant_19(Giant_id, title, img, id)
VALUES
(1, '進擊的巨人', 'https://today-obs.line-scdn.net/0hNyDZjC-YEVZ5IwIJD_9uAUF1HSdKRQtfWxdZZVpwTDJdD1RQFkVCNVlzHXoEEgRQWRVYNV8gSW8BE1QJQw/w644', 4),
(2, '進擊的巨人第二季', 'https://p2.bahamut.com.tw/B/ACG/c/55/0000072755.JPG', 4),
(3, '進擊的巨人第三季', 'https://p2.bahamut.com.tw/B/2KU/78/35e9532f1828f345ec0fb806e11ass65.JPG', 4),
(4, '進擊的巨人第四季', 'https://cdn.hk01.com/di/media/images/dw/20211229/552877782967783424289714.jpeg/MZ4QSKTgniuolrSb5k7fAC8hw59qQlvzoUsHiaFLB4k?v=w1920', 4)

INSERT INTO Basketball_19(Basketball_id, title, img, id)
VALUES
(1, '影子籃球員', 'https://encrypted-tbn0.gstatic.com/images?q=tbn:ANd9GcTEMiEtWDGJM1rDtNtSQVvxHnWFkSgowk_U2yVtWZNzTg&s', 5),
(2, '影子籃球員第二季', 'https://blogger.googleusercontent.com/img/b/R29vZ2xl/AVvXsEiLmJdlH2q24B5Wgha7G3GaRnBePI6zQyeg2xcLH3GRnSVlVIOKZXgPhTCgTm9c25Uyat9kaFpD0nFb7MxN4uUx2AxxQag8ZD6bRPPIEXSKpaU_-dD1hUiIGbuGvhlW98X2eBwUWj4W9e77/s1600/%25E9%25BB%2591%25E5%25AD%2590%25E7%259A%2584%25E7%25B1%2583%25E7%2590%2583+%25E7%25AC%25AC%25E4%25B8%2580%25E5%25AD%25A3.jpg', 5),
(3, '影子籃球員劇場版', 'https://p2.bahamut.com.tw/B/2KU/94/0001499694.JPG', 5)

INSERT INTO Ghost_19(Ghost_id, title, img, id)
VALUES
(1, '鬼滅之刃', 'https://img.linetv.tw/large/drama/10441-p.jpg', 6),
(2, '鬼滅之刃 無限列車', 'https://upload.wikimedia.org/wikipedia/zh/thumb/e/e6/%E9%AC%BC%E6%BB%85%E4%B9%8B%E5%88%83%E5%8A%87%E5%A0%B4%E7%89%88_%E7%84%A1%E9%99%90%E5%88%97%E8%BB%8A%E7%AF%87.jpeg/220px-%E9%AC%BC%E6%BB%85%E4%B9%8B%E5%88%83%E5%8A%87%E5%A0%B4%E7%89%88_%E7%84%A1%E9%99%90%E5%88%97%E8%BB%8A%E7%AF%87.jpeg', 6),
(3, '鬼滅之刃 遊郭篇', 'https://upload.wikimedia.org/wikipedia/zh/d/da/%E9%AC%BC%E6%BB%85%E4%B9%8B%E5%88%83_%E9%81%8A%E9%83%AD%E7%AF%87_%E6%B5%B7%E5%A0%B1.jpg', 6),
(4, '鬼滅之刃 刀匠村篇', 'https://upload.wikimedia.org/wikipedia/zh/a/a8/%E9%AC%BC%E6%BB%85%E4%B9%8B%E5%88%83_%E5%88%80%E5%8C%A0%E6%9D%91%E7%AF%87_%E6%B5%B7%E5%A0%B1.jpg', 6)

INSERT INTO Curse_19(Curse_id, title, img, id)
VALUES
(1, '咒術迴戰第一季', 'https://img.myvideo.net.tw/images/MED010/0000/1553/202101141036066411_420x600.jpg', 7),
(2, '咒術迴戰第二季', 'https://media.vogue.com.tw/photos/64b4e5b1f1d4182137062b47/2:3/w_2560%2Cc_limit/%25E5%2592%2592%25E8%25A1%2593%25E5%259B%259E%25E6%2588%25B0.jpeg', 7)
