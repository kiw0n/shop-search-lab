"""같은 질문을 세 가지 방법으로 검색해 결과를 나란히 본다. (수업 시연용, 무료)

사용법:
    python try_search.py "질문"
    python try_search.py "질문" --max-price 30000 --category 반려동물

예시:
    python try_search.py "CP-1005"
    python try_search.py "여름에 입기 시원한 바지"
    python try_search.py "따뜻한 겨울 옷" --max-price 70000 --category 의류

① 키워드 (SQL LIKE): 질문의 단어가 글에 그대로 들어 있나
② 벡터 (sqlite-vec):  질문과 뜻이 가까운가
③ SQL + 벡터:         가격·카테고리는 SQL로 거르고, 남은 것 중 뜻이 가까운 것

DB는 메모리에만 만들어 쓰고 버린다. data/shop.db 와 미션 코드는 건드리지 않는다.
"""

import argparse
import csv
import sqlite3
from pathlib import Path

import numpy as np
import sqlite_vec
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parent
MODEL = "dragonkue/multilingual-e5-small-ko"
SKIP = {"배송과 교환"}  # 모든 상품에 똑같은 구역
TOP = 3


def load_db(model: SentenceTransformer) -> sqlite3.Connection:
    """상품과 상세 페이지 조각을 메모리 DB에 넣고, 조각마다 벡터를 만들어 넣는다."""
    db = sqlite3.connect(":memory:")
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    db.execute("CREATE TABLE products (id TEXT PRIMARY KEY, name TEXT, category TEXT, price INTEGER)")
    db.execute("CREATE TABLE chunks (id INTEGER PRIMARY KEY, product_id TEXT, body TEXT)")
    # 가격·카테고리를 벡터 표에도 같이 두면 벡터 검색과 SQL 조건을 한 번에 걸 수 있다
    db.execute(
        "CREATE VIRTUAL TABLE chunks_vec USING vec0("
        "embedding float[384] distance_metric=cosine, category TEXT, price INTEGER)"
    )

    with open(ROOT / "data" / "products.csv", encoding="utf-8") as f:
        products = {r["id"]: r for r in csv.DictReader(f)}
    db.executemany(
        "INSERT INTO products VALUES (?, ?, ?, ?)",
        [(p["id"], p["name"], p["category"], int(p["price"])) for p in products.values()],
    )

    pieces = []  # (상품 ID, 조각 글)
    for pid, p in products.items():
        text = (ROOT / "data" / "pages" / f"{pid}.md").read_text(encoding="utf-8")
        head, *blocks = text.split("\n## ")
        # 맨 위(상품 코드·카테고리·가격)도 조각 하나로 넣는다. 상품 코드로도 찾을 수 있게
        pieces.append((pid, f"{p['name']} - 상품 정보: {' '.join(head.split()[1:])}"))
        for block in blocks:
            title, _, body = block.partition("\n")
            if title.strip() not in SKIP:
                pieces.append((pid, f"{p['name']} - {title.strip()}: {' '.join(body.split())}"))

    print(f"조각 {len(pieces)}개를 벡터로 바꾸는 중...")
    vectors = model.encode([f"passage: {c}" for _, c in pieces], normalize_embeddings=True)
    for i, ((pid, body), v) in enumerate(zip(pieces, vectors), start=1):
        db.execute("INSERT INTO chunks VALUES (?, ?, ?)", (i, pid, body))
        db.execute(
            "INSERT INTO chunks_vec (rowid, embedding, category, price) VALUES (?, ?, ?, ?)",
            (i, v.astype(np.float32).tobytes(), products[pid]["category"], int(products[pid]["price"])),
        )
    return db


def keyword(db: sqlite3.Connection, query: str) -> list[str]:
    """① 질문의 단어가 많이 들어 있는 조각부터."""
    words = query.split()
    hit = " + ".join("(body LIKE ?)" for _ in words)
    rows = db.execute(
        f"SELECT product_id, max({hit}) AS hit FROM chunks GROUP BY product_id "
        f"HAVING hit > 0 ORDER BY hit DESC LIMIT ?",
        [f"%{w}%" for w in words] + [TOP],
    ).fetchall()
    return [pid for pid, _ in rows]


def vector(db: sqlite3.Connection, q: bytes, where: str = "", params: tuple = ()) -> list[str]:
    """②③ 질문과 뜻이 가까운 조각부터. where 로 SQL 조건을 더한다."""
    rows = db.execute(
        f"""SELECT c.product_id FROM chunks_vec v JOIN chunks c ON c.id = v.rowid
            WHERE v.embedding MATCH ? AND k = 30 {where}
            ORDER BY v.distance""",
        (q, *params),
    ).fetchall()
    return list(dict.fromkeys(pid for (pid,) in rows))[:TOP]


def show(db: sqlite3.Connection, title: str, pids: list[str]) -> None:
    print(f"\n{title}")
    if not pids:
        print("   (찾은 상품 없음)")
    for rank, pid in enumerate(pids, start=1):
        name, cat, price = db.execute("SELECT name, category, price FROM products WHERE id = ?", (pid,)).fetchone()
        print(f"   {rank}. [{pid}] {name} · {cat} · {price:,}원")


def main() -> None:
    ap = argparse.ArgumentParser(description="같은 질문을 키워드·벡터·SQL+벡터로 검색해 비교한다.")
    ap.add_argument("query", help="검색할 질문")
    ap.add_argument("--max-price", type=int, help="이 가격 이하만 (원)")
    ap.add_argument("--category", help="이 카테고리만 (예: 반려동물, 의류, 주방)")
    args = ap.parse_args()

    model = SentenceTransformer(MODEL)
    db = load_db(model)
    q = model.encode(f"query: {args.query}", normalize_embeddings=True).astype(np.float32).tobytes()

    print(f"\n질문: {args.query}")
    show(db, "① 키워드 (SQL LIKE) — 단어가 그대로 들어 있나", keyword(db, args.query))
    show(db, "② 벡터 (sqlite-vec) — 뜻이 가까운가", vector(db, q))

    # SQL 조건: sql 은 실제로 붙일 글, shown 은 화면에 보여 줄 글
    sql, shown, params = [], [], []
    if args.max_price is not None:
        sql.append("v.price <= ?")
        shown.append(f"price <= {args.max_price}")
        params.append(args.max_price)
    if args.category:
        sql.append("v.category = ?")
        shown.append(f"category = '{args.category}'")
        params.append(args.category)
    if sql:
        where = "AND " + " AND ".join(sql)
        show(db, f"③ SQL + 벡터 — {' AND '.join(shown)} 로 거른 뒤 뜻으로", vector(db, q, where, tuple(params)))
    else:
        print("\n③ SQL + 벡터 — --max-price, --category 를 주면 조건으로 거른 뒤 뜻으로 찾습니다.")


if __name__ == "__main__":
    main()
