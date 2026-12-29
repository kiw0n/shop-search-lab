"""검색 함수를 채점한다.

사용법: python eval/score.py <search 폴더의 파일 이름> [질문 파일]
예시:   python eval/score.py random_baseline

질문 파일을 주지 않으면 eval/queries.json으로 채점한다.

점수는 1위 정답률(맨 위 결과가 정답인 질문의 비율)이다.

채점할 파일에는 search(query: str, k: int) -> list[str] 함수가 있어야 한다.
돌려주는 값은 관련 있는 순서대로 정렬한 상품 ID 목록이다. (예: ["P013", "P029", ...])
같은 상품이 여러 번 나오면 처음 나온 것만 센다.
"""

import csv
import importlib
import json
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
K = 5


def unique(ids: list[str]) -> list[str]:
    """순서를 유지하며 중복 상품 ID를 뺀다."""
    seen = set()
    return [i for i in ids if not (i in seen or seen.add(i))]


def score_one(found: list[str], answers: list[str]) -> tuple[float, float]:
    """질문 하나의 1위 정답 여부와 Recall@K를 계산한다.

    1위 정답: 맨 위 결과가 정답 중 하나면 1, 아니면 0
    Recall@K: 정답 중 상위 K개 안에 들어온 비율
    """
    top = found[:K]
    hit1 = float(bool(top) and top[0] in answers)
    recall = sum(a in top for a in answers) / len(answers)
    return hit1, recall


def main() -> None:
    if len(sys.argv) not in (2, 3):
        names = sorted(p.stem for p in (ROOT / "search").glob("*.py") if p.stem != "__init__")
        print(__doc__)
        print("채점할 수 있는 파일:", ", ".join(names))
        sys.exit(1)

    name = sys.argv[1].removesuffix(".py")
    sys.path.insert(0, str(ROOT))
    search = importlib.import_module(f"search.{name}").search
    query_file = Path(sys.argv[2]) if len(sys.argv) == 3 else ROOT / "eval" / "queries.json"
    queries = json.loads(query_file.read_text(encoding="utf-8"))

    by_type = defaultdict(list)
    misses = []
    start = time.perf_counter()
    for q in queries:
        found = unique(search(q["query"], k=K))
        hit1, recall = score_one(found, q["answers"])
        by_type[q["type"]].append(hit1)
        by_type["전체"].append(hit1)
        by_type["_recall"].append(recall)
        if not hit1 or recall < 1:
            misses.append((q, found[:K]))
    elapsed = (time.perf_counter() - start) / len(queries) * 1000

    total = sum(by_type["전체"]) / len(queries) * 100
    recall = sum(by_type["_recall"]) / len(queries) * 100
    print(f"\n[{name}] 점수 {total:.1f}점 (1위 정답률) · Recall@{K} {recall:.1f} · 질문당 {elapsed:.0f}ms\n")
    for t in ["키워드", "뜻", "상세", "조건"]:
        vals = by_type[t]
        if vals:
            print(f"  {t:<4} {sum(vals) / len(vals) * 100:5.1f}점  ({len(vals)}문항)")

    if misses:
        print(f"\n1위가 틀렸거나 정답을 다 찾지 못한 질문 {len(misses)}개")
        for q, top in misses:
            print(f"  [{q['id']}] {q['query']}  정답 {q['answers']}  →  내 결과 {top}")

    log = ROOT / "eval" / "results.csv"
    new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new:
            writer.writerow(["time", "name", "score", "recall"])
        writer.writerow([datetime.now().strftime("%H:%M"), name, f"{total:.1f}", f"{recall:.1f}"])


if __name__ == "__main__":
    main()
