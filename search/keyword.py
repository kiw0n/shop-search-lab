"""글자로 찾기: 질문의 단어가 그대로 들어 있는 상품을 찾는다. (미션 2)"""

from db.connect import connect


def search(query: str, k: int = 5) -> list[str]:
    """질문 단어가 가장 많이 들어 있는 조각을 가진 상품부터 돌려준다."""
    words = query.split()
    if not words:
        return []
    hits = " + ".join("(body LIKE ?)" for _ in words)
    rows = connect().execute(
        f"""SELECT product_id, max({hits}) AS hit FROM chunks
            GROUP BY product_id HAVING hit > 0
            ORDER BY hit DESC, product_id LIMIT ?""",
        [f"%{w}%" for w in words] + [k],
    )
    return [pid for pid, _ in rows]
