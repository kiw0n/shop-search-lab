"""뜻으로 찾기: 질문과 뜻이 가까운 조각을 가진 상품을 찾는다. (미션 3)"""

from functools import lru_cache

from sentence_transformers import SentenceTransformer

from db.connect import connect

MODEL = "dragonkue/multilingual-e5-small-ko"


@lru_cache(maxsize=1)
def load_model() -> SentenceTransformer:
    """모델은 처음 한 번만 불러온다."""
    return SentenceTransformer(MODEL)


def embed_query(query: str) -> bytes:
    """질문을 벡터로 바꿔 DB에 넘길 바이트로 만든다."""
    return load_model().encode(f"query: {query}", normalize_embeddings=True).astype("float32").tobytes()


def search(query: str, k: int = 5) -> list[str]:
    """가까운 조각을 넉넉히 찾은 뒤, 같은 상품은 한 번만 남긴다."""
    rows = connect().execute(
        """SELECT c.product_id FROM chunks_vec v JOIN chunks c ON c.id = v.rowid
           WHERE v.embedding MATCH ? AND k = ? ORDER BY v.distance""",
        (embed_query(query), k * 6),
    )
    return list(dict.fromkeys(pid for (pid,) in rows))[:k]
