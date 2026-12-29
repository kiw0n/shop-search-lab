"""상품 목록과 상세 페이지를 데이터베이스에 넣는다.

사용법: python db/load_data.py

여러 번 실행해도 된다. 실행할 때마다 db/schema.sql 로 테이블을 지우고 다시 만든다.
chunks, chunks_vec 테이블(조각과 벡터)도 함께 비워진다. 상품이 바뀌면 벡터도 다시 만들어야 하기 때문이다.
"""

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from db.connect import connect  # noqa: E402


def main() -> None:
    with open(ROOT / "data" / "products.csv", encoding="utf-8") as f:
        products = list(csv.DictReader(f))
    pages = {p.stem: p.read_text(encoding="utf-8") for p in sorted((ROOT / "data" / "pages").glob("*.md"))}

    conn = connect()
    with conn:
        conn.executescript((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))
        conn.executemany(
            "INSERT INTO products (id, sku, name, category, price) VALUES (?, ?, ?, ?, ?)",
            [(p["id"], p["sku"], p["name"], p["category"], int(p["price"])) for p in products],
        )
        conn.executemany("INSERT INTO pages (product_id, body) VALUES (?, ?)", list(pages.items()))
        n_products = conn.execute("SELECT count(*) FROM products").fetchone()[0]
        n_pages = conn.execute("SELECT count(*) FROM pages").fetchone()[0]
        by_category = conn.execute(
            "SELECT category, count(*) FROM products GROUP BY category ORDER BY count(*) DESC, category"
        ).fetchall()

    print(f"상품 {n_products}개, 상세 페이지 {n_pages}개를 넣었습니다.")
    print("카테고리별:", ", ".join(f"{c} {n}" for c, n in by_category))


if __name__ == "__main__":
    main()
