"""무작위로 상품을 고르는 검색. 채점기가 어떻게 동작하는지 보여 주는 예시다.

여러분의 검색 파일도 이 파일처럼 search(query, k) 함수 하나만 있으면 채점할 수 있다.
"""

import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

with open(ROOT / "data" / "products.csv", encoding="utf-8") as f:
    PRODUCT_IDS = [row["id"] for row in csv.DictReader(f)]


def search(query: str, k: int = 5) -> list[str]:
    """질문과 상관없이 상품 k개를 무작위로 고른다."""
    return random.Random(query).sample(PRODUCT_IDS, k)
