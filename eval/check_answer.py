"""RAG 답을 채점한다. (과제 1 확인용)

사용법: python eval/check_answer.py <search 폴더의 파일 이름>
예시:   python eval/check_answer.py vector
        FAKE_LLM=1 python eval/check_answer.py vector   # LLM 없이 흐름만 확인

질문마다 세 가지를 본다.
- 근거: 정답 상품이 검색 결과(근거) 안에 들어왔나
- 출처: 답에 정답 상품 ID가 [P002]처럼 붙었나
- 내용: 답에 꼭 들어가야 할 말(facts)이 있나
정답 상품이 없는 질문(product: null)은 "찾을 수 없다"고 답해야 맞다.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from answer import answer  # noqa: E402


def main() -> None:
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    questions = json.loads((ROOT / "eval" / "rag_questions.json").read_text(encoding="utf-8"))
    totals = {"근거": 0, "출처": 0, "내용": 0}
    for q in questions:
        text, found = answer(sys.argv[1], q["question"])
        pid = q["product"]
        ok = {
            "근거": pid is None or pid in found,
            "출처": f"[{pid}]" in text if pid else "[P" not in text,
            "내용": all(f in text for f in q["facts"]),
        }
        for key, value in ok.items():
            totals[key] += value
        marks = " ".join(f"{k}{'O' if v else 'X'}" for k, v in ok.items())
        print(f"{q['id']} {marks}  {q['question']}\n    → {text[:100]}")
    n = len(questions)
    print("\n" + "  ".join(f"{k} {v}/{n}" for k, v in totals.items()))


if __name__ == "__main__":
    main()
