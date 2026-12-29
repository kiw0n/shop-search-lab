"""개선한 검색: 가격·카테고리는 SQL로 거르고, 뜻 점수에 글자 점수를 더해 상품을 고른다. (미션 4)

0. "있어요?", "얼마예요?" 같은 말은 뺀다.
1. "2만 원 이하", "3만원대" 같은 가격 조건과 "신발", "반려동물 용품" 같은 카테고리를 질문에서 읽는다.
2. 조건에 맞는 상품만 남긴다.
3. 상품마다 (뜻 점수 + 글자 점수)를 구해 높은 순서로 돌려준다.
4. "가장 비싼/싼"이 있으면 그 물건들 안에서 가격 순서로 놓는다.
"""

import re

from db.connect import connect

WORD_WEIGHT = 0.15  # 글자 점수를 섞는 비율

# 카테고리를 부르는 말 → products 표의 카테고리 이름
CATEGORIES = {
    "의류": "의류", "옷": "의류", "신발": "신발", "주방": "주방", "주방용품": "주방",
    "가전": "생활가전", "생활가전": "생활가전", "가전제품": "생활가전", "캠핑": "캠핑", "캠핑용품": "캠핑",
    "뷰티": "뷰티", "화장품": "뷰티", "식품": "식품", "먹거리": "식품", "문구": "문구", "문구류": "문구",
    "반려동물": "반려동물", "반려동물용품": "반려동물", "애완용품": "반려동물", "유아": "유아", "유아용품": "유아",
}  # fmt: skip

DIGITS = {c: i for i, c in enumerate("일이삼사오육칠팔구", start=1)}
MONEY = r"(?:([\d.]+|[일이삼사오육칠팔구])?(십)?\s*만\s*)?(?:([\d,]+|[일이삼사오육칠팔구])?\s*(천)\s*|([\d,]{4,})\s*)?원?"
AMOUNT = re.compile(r"(?<![\w.,-])(?=[\d일이삼사오육칠팔구십만천])" + MONEY)
BETWEEN = re.compile(r"(\S*\s?원)\s*(?:에서|부터|~|-)\s*(\S*\s?원)\s*(?:사이|까지)?")
CHEAPEST = re.compile(r"(가장|제일|최고로)\s*(싼|저렴한|값싼)|최저가")
PRICIEST = re.compile(r"(가장|제일|최고로)\s*(비싼|고급)|최고가")
# "있어요?", "얼마예요?"처럼 물건과 상관없는 말. 남겨 두면 뜻 점수가 엉뚱한 상품으로 끌려간다.
FILLER = re.compile(
    r"((은|는|이|가)\s+)?(있어요|있나요|있을까요|있니|얼마\S*|팔아요|파나요|파세요|어떻게\s*(돼|되)\S*|"
    r"(추천|소개)\s*(좀\s*)?(해|부탁)\s*\S*|(알려|찾아|보여|골라)\s*(줘|주)\S*)(?=[\s?!.]|$)[?!.]*"
)
PARTICLES = re.compile(r"(에서|으로|부터|까지|이나|에게|은|는|이|가|을|를|에|의|도|로|와|과)$")
# 가격 뒤에 붙는 말: (정규식, 조건 종류)
LIMITS = [
    (re.compile(r"\s*대"), "range"),
    (re.compile(r"\s*(을|를|이|은)?\s*(안\s*넘|넘지|이하|미만|아래|밑|이내|안쪽|안으로|안에|까지|으로|로|보다\s*(싼|저렴))\S*(\s*않\S*)?"), "max"),
    (re.compile(r"\s*(을|를|이|은)?\s*(넘|이상|초과|부터|위|보다\s*비싼)\S*"), "min"),
    (re.compile(r"\s*(정도|쯤|짜리|내외)\S*"), "about"),
]  # fmt: skip


def number(text: str | None) -> float:
    """'2', '1.5', '삼'을 숫자로 바꾼다. 비어 있으면 1이다('만 원' = 1만 원)."""
    if not text:
        return 1
    return DIGITS[text] if text in DIGITS else float(text.replace(",", ""))


def to_won(m: re.Match) -> int:
    """'1만 5천 원', '십만 원', '15,000원'을 원 단위 숫자로 바꾼다."""
    man, ten, thousand, has_thousand, plain = m.groups()
    won = 0.0
    if "만" in m.group():
        won += number(man) * (10 if ten else 1) * 10000
    if has_thousand:
        won += number(thousand) * 1000
    if plain:
        won += number(plain)
    return round(won)


def read_price(query: str) -> tuple[int, int, str]:
    """질문에서 가격 조건을 읽어 (최소, 최대, 가격 표현을 뺀 질문)을 돌려준다."""
    low, high, rest = 0, 10**9, query
    if BETWEEN.search(query):  # "2만 원에서 4만 원 사이" → "2만 원 이상 4만 원 이하"
        query = rest = BETWEEN.sub(r"\1 이상 \2 이하 ", query)
    for m in AMOUNT.finditer(query):
        won = to_won(m)
        if won < 1000 or not re.search(r"[만천원]", m.group()):
            continue
        for pattern, kind in LIMITS:
            if tail := pattern.match(query, m.end()):
                break
        else:
            continue
        if kind == "max":
            high = min(high, won - ("미만" in tail.group()))
        elif kind == "min":
            strict = re.search(r"넘|초과|비싼", tail.group())
            low = max(low, won + bool(strict))
        elif kind == "range":
            unit = 10 ** (len(str(won)) - 1)
            low, high = won, won + unit - 1
        else:
            low, high = int(won * 0.8), int(won * 1.2)
        rest = rest.replace(query[m.start() : tail.end()], " ")
    return low, high, " ".join(rest.split())


def read_category(text: str, has_condition: bool) -> str | None:
    """가격 조건이 있거나, 질문이 카테고리 이름으로 끝날 때만 카테고리를 읽는다.

    '캠핑장에서 마실 커피'의 캠핑처럼 배경으로 나온 말은 조건으로 보지 않는다.
    """
    words = re.sub(r"\s+(용품|제품|상품)", r"용품", text).split()
    for word in words if has_condition else words[-1:]:
        for name in (word, PARTICLES.sub("", word)):
            category = CATEGORIES.get(name) or CATEGORIES.get(name.removesuffix("용품"))
            if category:
                return category
    return None


def word_scores(text: str, bodies: dict[str, str]) -> dict[str, float]:
    """질문 단어가 상품 글에 들어 있는 비율. 드문 단어일수록 크게 센다."""
    words = [PARTICLES.sub("", w) if len(w) > 2 else w for w in text.split()]
    words = [w for w in words if len(w) > 1]
    found = {w: {pid for pid, body in bodies.items() if w.lower() in body.lower()} for w in words}
    weight = {w: 1 / len(found[w]) ** 0.5 if found[w] else 1 for w in words}
    total = sum(weight.values()) or 1
    return {pid: sum(weight[w] for w in words if pid in found[w]) / total for pid in bodies}


def meaning_scores(conn, text: str) -> dict[str, float]:
    """상품마다 질문과 가장 가까운 조각의 뜻 점수 (1에 가까울수록 가깝다)."""
    from search.vector import embed_query

    n = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
    rows = conn.execute(
        """SELECT c.product_id, 1 - v.distance FROM chunks_vec v JOIN chunks c ON c.id = v.rowid
           WHERE v.embedding MATCH ? AND k = ? ORDER BY v.distance""",
        (embed_query(text), n),
    )
    best: dict[str, float] = {}
    for pid, score in rows:
        best.setdefault(pid, score)  # 가까운 순서라 처음 나온 것이 가장 가까운 조각
    return best


def search(query: str, k: int = 5) -> list[str]:
    if not query.strip():
        return []
    conn = connect()
    low, high, text = read_price(query)
    order = 1 if CHEAPEST.search(text) else -1 if PRICIEST.search(text) else 0
    for pattern in (CHEAPEST, PRICIEST, FILLER):
        text = pattern.sub(" ", text)
    text = " ".join(text.split()) or query
    category = read_category(text, has_condition=bool(low or high < 10**9 or order))

    products = conn.execute(
        """SELECT p.id, p.name, p.price, group_concat(c.body, ' ') FROM products p JOIN chunks c ON c.product_id = p.id
           WHERE p.price BETWEEN ? AND ? AND (? IS NULL OR p.category = ?) GROUP BY p.id""",
        (low, high, category, category),
    ).fetchall()
    meaning = meaning_scores(conn, text)
    words = word_scores(text, {pid: body for pid, _, _, body in products})
    score = {pid: meaning[pid] + WORD_WEIGHT * words[pid] for pid, *_ in products}
    ranked = sorted(score, key=score.get, reverse=True)

    if order:  # 가장 비싼/싼: 이름에 그 물건이 들어 있는 상품 → 없으면 카테고리 전체 → 없으면 점수 상위 3개
        price = {pid: p for pid, _, p, _ in products}
        named = [pid for pid, name, _, _ in products if all(PARTICLES.sub("", w) in name for w in text.split())]
        target = named or (ranked if category else ranked[:3])
        target = sorted(target, key=lambda pid: order * price[pid])
        ranked = target + [pid for pid in ranked if pid not in target]
    return ranked[:k]
