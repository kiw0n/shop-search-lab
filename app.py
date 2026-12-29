"""상품 검색 챗봇 웹사이트. (미션 5, 과제 1)

실행: python -m streamlit run app.py

질문을 입력하면 answer.py의 answer()가 상품을 찾고, 찾은 상세 페이지만 보고 AI가 답한다.
화면에는 답과 참고한 상품을 함께 보여 준다.
"""

import csv
import os
import subprocess
from pathlib import Path

import streamlit as st

from answer import answer, find, sections

ROOT = Path(__file__).resolve().parent

# 화면에 보여 줄 검색 방식 이름. 여기에 없는 파일은 파일 이름이 그대로 나온다.
SEARCH_LABELS = {
    "my_best": "개선한 검색 (미션 4)",
    "vector": "뜻으로 찾기 (미션 3)",
    "keyword": "글자로 찾기 (미션 2)",
    "random_baseline": "무작위 (비교용)",
}
EXAMPLES = ["세탁기로 빨 수 있는 패딩 있어요?", "2만 원 이하 반려동물 용품", "변기에 버릴 수 있는 고양이 모래"]

with open(ROOT / "data" / "products.csv", encoding="utf-8") as f:
    PRODUCTS = {row["id"]: row for row in csv.DictReader(f)}


@st.cache_data(show_spinner=False)
def cached_answer(search_name: str, question: str) -> tuple[str, list[str]]:
    """같은 질문을 다시 하면 AI를 또 부르지 않고 저장한 답을 쓴다."""
    return answer(search_name, question)


def show_products(product_ids: list[str]) -> None:
    """찾은 상품을 카드로 나란히 보여 주고, AI가 읽은 글도 펼쳐 볼 수 있게 한다."""
    for column, pid in zip(st.columns(3), product_ids):
        product = PRODUCTS[pid]
        with column.container(border=True):
            st.caption(f"{pid} · {product['category']}")
            st.markdown(f"**{product['name']}**")
            st.write(f"{int(product['price']):,}원")
    with st.expander("AI가 읽은 상세 페이지 보기"):
        for pid in product_ids:
            st.markdown(f"**[{pid}] {PRODUCTS[pid]['name']}**")
            st.text("\n".join(line.partition(" - ")[2] for line in sections(pid)))


def show_answer(search_name: str, question: str) -> list[str]:
    """AI 답을 보여 주고 참고한 상품 ID를 돌려준다. AI를 못 불러도 찾은 상품은 돌려준다."""
    try:
        with st.spinner("상품을 찾고 답을 쓰는 중..."):
            text, found = cached_answer(search_name, question)
        st.success(text.replace("~", r"\~"))  # ~ 두 개 사이 글자에 취소선이 그어지지 않게
        return found
    except FileNotFoundError:
        st.error("claude 명령을 찾을 수 없습니다. Claude Code를 설치한 뒤 다시 켜 주세요.")
    except subprocess.TimeoutExpired:
        st.error("AI 답이 3분 안에 오지 않았습니다. 잠시 뒤 다시 물어봐 주세요.")
    except subprocess.CalledProcessError as error:
        st.error("AI가 답하지 못했습니다. 터미널에서 claude를 한 번 실행해 로그인했는지 확인하세요.")
        st.code(f"{error.stdout or ''}\n{error.stderr or ''}".strip()[:500] or "오류 내용 없음", language=None, wrap_lines=True)
    return find(search_name, question)


st.set_page_config(page_title="상품 검색 챗봇", page_icon="🛍️")
st.title("🛍️ 상품 검색 챗봇")

names = [n for n in SEARCH_LABELS if (ROOT / "search" / f"{n}.py").exists()]
names += sorted(p.stem for p in (ROOT / "search").glob("*.py") if p.stem not in {"__init__", *names})
search_name = st.sidebar.selectbox("검색 방식", names, format_func=lambda n: SEARCH_LABELS.get(n, n))
if os.environ.get("FAKE_LLM") == "1":
    st.sidebar.warning("FAKE_LLM=1: 진짜 AI 대신 근거 첫 줄을 그대로 보여 줍니다.")

picked = st.pills("예시 질문", EXAMPLES)
typed = st.text_input("무엇을 찾으세요?", placeholder="예: 여름에 입기 시원한 바지")
question = (typed or picked or "").strip()

if question:
    st.subheader("AI 답변")
    found = show_answer(search_name, question)

    st.subheader("참고한 상품")
    if found:
        show_products(found)
    else:
        st.write("조건에 맞는 상품이 없습니다.")
