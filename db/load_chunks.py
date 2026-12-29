"""data/chunks.json의 조각을 chunks 표에 넣고, 조각마다 벡터를 만들어 넣는다. (미션 2, 3, 4)

- chunks_vec: 미션 3 모델(e5-small-ko, 384차원)
- chunks_vec_ko: 미션 4에서 더한 한국어 모델(ko-sroberta, 768차원)

사용법: python db/load_chunks.py
조각을 바꿨을 때만 다시 실행한다. 검색할 때는 여기서 저장한 벡터를 그대로 쓴다.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from db.connect import connect  # noqa: E402
from search.my_best import load_ko_model  # noqa: E402
from search.vector import load_model  # noqa: E402


def main() -> None:
    chunks = json.loads((ROOT / "data" / "chunks.json").read_text(encoding="utf-8"))
    print(f"조각 {len(chunks)}개를 벡터로 바꾸는 중...")
    vectors = load_model().encode([f"passage: {c['body']}" for c in chunks], normalize_embeddings=True)

    ko_vectors = load_ko_model().encode([c["body"] for c in chunks], normalize_embeddings=True)

    conn = connect()
    with conn:
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_vec_ko "
            "USING vec0 (embedding float[768] distance_metric=cosine)"
        )
        conn.execute("DELETE FROM chunks_vec_ko")
        conn.execute("DELETE FROM chunks_vec")
        conn.execute("DELETE FROM chunks")
        for i, (c, v, ko) in enumerate(zip(chunks, vectors, ko_vectors), start=1):
            conn.execute(
                "INSERT INTO chunks (id, product_id, section, body) VALUES (?, ?, ?, ?)",
                (i, c["product_id"], c["section"], c["body"]),
            )
            conn.execute(
                "INSERT INTO chunks_vec (rowid, embedding) VALUES (?, ?)", (i, v.astype("float32").tobytes())
            )
            conn.execute(
                "INSERT INTO chunks_vec_ko (rowid, embedding) VALUES (?, ?)", (i, ko.astype("float32").tobytes())
            )
    print("chunks, chunks_vec, chunks_vec_ko에 넣었습니다.")


if __name__ == "__main__":
    main()
