"""데이터베이스와 sqlite-vec 가 잘 열리는지 확인한다.

사용법: python db/check.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db.connect import connect  # noqa: E402


def main() -> None:
    conn = connect()
    n_products = conn.execute("SELECT count(*) FROM products").fetchone()[0]
    n_pages = conn.execute("SELECT count(*) FROM pages").fetchone()[0]
    version = conn.execute("SELECT vec_version()").fetchone()[0]
    print(f"상품 {n_products}개, 상세 페이지 {n_pages}개가 들어 있습니다. sqlite-vec {version} 사용 가능.")


if __name__ == "__main__":
    main()
