-- 테이블 만들기. python db/load_data.py 를 실행할 때마다 지우고 다시 만든다.

DROP TABLE IF EXISTS chunks_vec_ko;
DROP TABLE IF EXISTS chunks_vec;
DROP TABLE IF EXISTS chunks;
DROP TABLE IF EXISTS pages;
DROP TABLE IF EXISTS products;

-- 상품 목록 (data/products.csv)
CREATE TABLE products (
    id       TEXT PRIMARY KEY,     -- P001
    sku      TEXT NOT NULL,        -- CL-1001
    name     TEXT NOT NULL,
    category TEXT NOT NULL,
    price    INTEGER NOT NULL
);

-- 상품 상세 페이지 원문 (data/pages/P001.md)
CREATE TABLE pages (
    product_id TEXT PRIMARY KEY REFERENCES products (id),
    body       TEXT NOT NULL
);

-- 검색할 조각. 미션 2에서 미션 1의 조각을 넣는다.
CREATE TABLE chunks (
    id         INTEGER PRIMARY KEY,
    product_id TEXT NOT NULL REFERENCES products (id),
    section    TEXT NOT NULL,      -- 상품 소개, 특징, 소재와 관리 ...
    body       TEXT NOT NULL
);

-- 조각의 벡터. sqlite-vec 의 vec0 표이고, rowid 가 chunks.id 와 같다.
-- 384는 dragonkue/multilingual-e5-small-ko 모델의 벡터 크기다.
-- 다른 모델로 바꾸면 이 숫자도 그 모델에 맞춰 바꿔야 한다.
-- distance_metric=cosine: 뜻이 가까운 정도를 거리로 재고, 작을수록 가깝다.
CREATE VIRTUAL TABLE chunks_vec USING vec0 (
    embedding float[384] distance_metric=cosine
);

-- 미션 4에서 더한 한국어 모델 jhgan/ko-sroberta-multitask 의 벡터(768차원). rowid 는 chunks.id 와 같다.
CREATE VIRTUAL TABLE chunks_vec_ko USING vec0 (
    embedding float[768] distance_metric=cosine
);
