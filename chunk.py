"""상품 상세 페이지를 검색용 조각으로 나눠 data/chunks.json에 저장한다. (미션 1)

사용법:
    python chunk.py             # AI에게 나누게 하기 (llm.py의 ask 사용)
    FAKE_LLM=1 python chunk.py --force   # AI 없이 흐름만 확인 (저장하지 않음)
    python chunk.py --heading   # AI를 부르지 않고 소제목 ## 마다 나누기 (비교용)
    python chunk.py --check     # 지금 있는 조각만 확인하기
    --force 를 붙이면 이미 있는 data/chunks.json을 다시 만든다.
"""

import argparse
import csv
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from llm import ask

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "chunks.json"
SKIP = {"배송과 교환"}  # 모든 상품에 똑같은 구역
MAX_LEN = 400
BATCH = 6  # AI에게 한 번에 보내는 상품 수
WORKERS = 4  # 동시에 보내는 묶음 수
FAKE = os.environ.get("FAKE_LLM") == "1"

with open(ROOT / "data" / "products.csv", encoding="utf-8") as f:
    PRODUCTS = {row["id"]: row for row in csv.DictReader(f)}

PROMPT = f"""아래 상품 상세 페이지들을 검색용 조각으로 나눠라.
- 뜻이 한 덩어리인 단위로 나누고, 한 조각은 {MAX_LEN}자를 넘지 않는다.
- 원문 문장을 바꾸거나 줄이지 말고 그대로 옮긴다.
- 배송과 교환 안내는 뺀다.
- 상품 코드가 적힌 맨 위 부분도 조각 하나로 만든다.
- 조각마다 맨 앞에 [상품 이름 · 카테고리 · 가격] 머리말을 붙인다.
- 설명 없이 JSON으로만 답한다:
[{{"product_id": "P001", "section": "특징", "body": "[린넨 와이드 팬츠 · 의류 · 39,000원] ..."}}]
"""


def read_page(pid: str) -> str:
    return (ROOT / "data" / "pages" / f"{pid}.md").read_text(encoding="utf-8")


def squash(text: str) -> str:
    """줄바꿈과 여러 칸 공백을 한 칸으로 줄인다."""
    return " ".join(text.split())


def header(pid: str) -> str:
    p = PRODUCTS[pid]
    return f"[{p['name']} · {p['category']} · {int(p['price']):,}원]"


def split_by_heading(pid: str) -> list[dict]:
    """소제목 ## 마다 조각 하나. 맨 위 상품 코드 부분도 '상품 정보' 조각으로 남긴다."""
    top, *blocks = read_page(pid).split("\n## ")
    parts = [("상품 정보", top.partition("\n")[2])]
    parts += [(b.partition("\n")[0].strip(), b.partition("\n")[2]) for b in blocks]
    return [
        {"product_id": pid, "section": title, "body": f"{header(pid)} {squash(body)}"}
        for title, body in parts
        if title not in SKIP
    ]


def split_by_ai(pids: list[str]) -> list[dict]:
    """상품 몇 개를 묶어 AI에게 보내고 JSON 답을 읽는다."""
    pages = "\n\n".join(f"=== {pid} ===\n{read_page(pid)}" for pid in pids)
    reply = ask(PROMPT + "\n" + pages)
    if FAKE:  # 가짜 AI는 JSON을 만들지 못하므로 ## 기준 조각으로 대신해 뒤쪽 흐름을 확인한다
        return [c for pid in pids for c in split_by_heading(pid)]
    found = re.search(r"\[\s*\{.*\}\s*\]", reply, re.S)
    if not found:
        raise SystemExit(f"{pids[0]}~{pids[-1]}: AI 답에 JSON이 없습니다.")
    return [{"section": "기타", **c} for c in json.loads(found.group())]


def check(chunks: list[dict]) -> list[str]:
    """조각이 없는 상품, 원문과 다른 문장, 너무 긴 조각을 찾는다."""
    problems = [f"{pid}: 조각이 없음" for pid in PRODUCTS if pid not in {c["product_id"] for c in chunks}]
    for c in chunks:
        pid, body = c["product_id"], c["body"]
        if pid not in PRODUCTS or not body.startswith(header(pid)):
            problems.append(f"{pid}: 머리말이 다름 → {body[:40]}")
        elif squash(body.removeprefix(header(pid))) not in squash(read_page(pid)):
            problems.append(f"{pid}: 원문과 다른 문장 → {body[:80]}")
        if len(body) > MAX_LEN:
            problems.append(f"{pid}: {len(body)}자로 너무 김")
    return problems


def main() -> None:
    ap = argparse.ArgumentParser(description="상품 상세 페이지를 조각으로 나눈다.")
    ap.add_argument("--heading", action="store_true", help="AI 없이 소제목 ## 마다 나눈다")
    ap.add_argument("--check", action="store_true", help="확인만 한다")
    ap.add_argument("--force", action="store_true", help="이미 있어도 다시 만든다")
    args = ap.parse_args()

    if args.check or (OUT.exists() and not args.force):
        print("이미 있는 data/chunks.json을 확인합니다.")
        chunks = json.loads(OUT.read_text(encoding="utf-8"))
    else:
        pids = list(PRODUCTS)
        if args.heading:
            chunks = [c for pid in pids for c in split_by_heading(pid)]
        else:
            groups = [pids[i : i + BATCH] for i in range(0, len(pids), BATCH)]
            with ThreadPoolExecutor(WORKERS) as pool:
                chunks = [c for part in pool.map(split_by_ai, groups) for c in part]
        if FAKE:
            print("FAKE_LLM=1: 흐름만 확인하고 저장하지 않습니다.")
        else:
            OUT.write_text(json.dumps(chunks, ensure_ascii=False, indent=1), encoding="utf-8")

    problems = check(chunks)
    print(f"상품 {len({c['product_id'] for c in chunks})}개, 조각 {len(chunks)}개, 문제 {len(problems)}개")
    print("\n".join(problems))


if __name__ == "__main__":
    main()
