"""개선한 검색: 조건은 SQL로 거르고, 뜻 점수 두 개와 글자 점수를 상품 단위로 섞는다. (미션 4)

0. 상품 코드(CP-1005)가 있으면 그 상품을 맨 위에 놓는다. "있어요?", "얼마예요?" 같은 말은 뺀다.
1. "2만 원 이하", "3만원대" 같은 가격 조건과 "신발", "반려동물 용품", "겉옷" 같은 상품 종류를 질문에서 읽어 거른다.
2. 상품마다 점수 세 개를 구해 섞는다.
   - 한국어 모델(ko-sroberta)의 뜻 점수, 미션 3 모델(e5-small-ko)의 뜻 점수
   - 글자 점수: 자음·모음까지 쪼개 비교해 "긁어요"와 "긁는"도 비슷하다고 본다
3. "가장 비싼/싼"이 있으면 그 물건들 안에서 가격 순서로 놓는다.
"""

import re
import unicodedata
from functools import lru_cache
from statistics import mean, pstdev

from db.connect import connect

KO_MODEL = "jhgan/ko-sroberta-multitask"  # 한국어 문장으로 학습한 무료 모델(768차원)
# 섞는 비율
KO_WEIGHT = 1.0
E5_WEIGHT = 0.5
LETTER_WEIGHT = 22.0

# 카테고리를 부르는 말 → products 표의 카테고리 이름
CATEGORIES = {
    "의류": "의류", "옷": "의류", "신발": "신발", "주방": "주방", "주방용품": "주방",
    "가전": "생활가전", "생활가전": "생활가전", "가전제품": "생활가전", "캠핑": "캠핑", "캠핑용품": "캠핑",
    "뷰티": "뷰티", "화장품": "뷰티", "식품": "식품", "먹거리": "식품", "문구": "문구", "문구류": "문구",
    "반려동물": "반려동물", "반려동물용품": "반려동물", "애완용품": "반려동물", "유아": "유아", "유아용품": "유아",
}  # fmt: skip

# 이 말로 끝나는 질문은 그 종류의 상품만 찾는다. ("산에 갈 때 입을 겉옷" → 의류)
KINDS = {
    "의류": ("옷", "바지", "셔츠", "재킷", "자켓", "점퍼", "외투", "코트", "패딩", "니트", "스웨터"),
    "신발": ("신발", "구두", "운동화", "부츠", "장화", "슬리퍼", "샌들", "로퍼"),
}
OTHER_WEARERS = re.compile(r"강아지|고양이|반려|아기|신생아")  # "강아지 옷"은 의류가 아니다

# 동물 이름은 반려동물 상품 대부분에 들어 있어 점수를 비슷하게 올린다.
# 그래서 동물 이름을 뺀 질문("밥 챙겨 주는 기계")으로도 점수를 구해 섞는다.
PET = re.compile(r"(강아지|고양이|반려견|반려묘)(에게|이|가|는|를|의)?\s+")
NO_PET_WEIGHT = 0.7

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
SKU = re.compile(r"[A-Za-z]{2}-\d{4}")  # 상품 코드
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
    if words and not OTHER_WEARERS.search(text):
        for category, names in KINDS.items():
            if words[-1].rstrip("?!.").endswith(names):
                return category
    return None


@lru_cache(maxsize=1)
def load_ko_model():
    """모델은 처음 검색할 때 한 번만 불러온다."""
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(KO_MODEL)


def split_letters(text: str) -> str:
    """'긁는'을 자음·모음으로 쪼갠다. '긁어요'와 앞부분이 같아진다."""
    return unicodedata.normalize("NFD", text.lower())


@lru_cache(maxsize=1)
def letter_index():
    """상품마다 글을 하나로 이어 글자 조각(2~4개)의 TF-IDF 표를 만든다. 처음 한 번만 만든다."""
    from sklearn.feature_extraction.text import TfidfVectorizer

    rows = connect().execute(
        """SELECT p.id, p.name || ' ' || group_concat(substr(c.body, instr(c.body, '] ') + 2), ' ')
           FROM products p JOIN chunks c ON c.product_id = p.id GROUP BY p.id"""
    ).fetchall()
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
    return [pid for pid, _ in rows], vectorizer, vectorizer.fit_transform([split_letters(t) for _, t in rows])


def letter_scores(text: str) -> dict[str, float]:
    pids, vectorizer, table = letter_index()
    scores = (table @ vectorizer.transform([split_letters(text)]).T).toarray().ravel()
    return dict(zip(pids, scores))


def meaning_scores(conn, table: str, vector: bytes) -> dict[str, float]:
    """상품마다 질문과 가장 가까운 조각의 뜻 점수. 모델마다 점수 범위가 달라 평균 0, 표준편차 1로 맞춘다."""
    n = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
    rows = conn.execute(
        f"""SELECT c.product_id, 1 - v.distance FROM {table} v JOIN chunks c ON c.id = v.rowid
            WHERE v.embedding MATCH ? AND k = ? ORDER BY v.distance""",
        (vector, n),
    )
    best: dict[str, float] = {}
    for pid, score in rows:
        best.setdefault(pid, score)  # 가까운 순서라 처음 나온 것이 가장 가까운 조각
    average, spread = mean(best.values()), pstdev(best.values()) or 1
    return {pid: (score - average) / spread for pid, score in best.items()}


def mixed_scores(conn, text: str) -> dict[str, float]:
    """뜻 점수 두 개와 글자 점수를 상품 단위로 섞는다."""
    from search.vector import embed_query

    ko_vector = load_ko_model().encode(text, normalize_embeddings=True).astype("float32").tobytes()
    ko = meaning_scores(conn, "chunks_vec_ko", ko_vector)
    e5 = meaning_scores(conn, "chunks_vec", embed_query(text))
    letters = letter_scores(text)
    return {pid: KO_WEIGHT * ko[pid] + E5_WEIGHT * e5[pid] + LETTER_WEIGHT * letters[pid] for pid in ko}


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
        """SELECT id, name, price FROM products
           WHERE price BETWEEN ? AND ? AND (? IS NULL OR category = ?)""",
        (low, high, category, category),
    ).fetchall()

    score = mixed_scores(conn, text)
    rest = PET.sub("", text)
    if rest and rest != text:
        rest_score = mixed_scores(conn, rest)
        score = {pid: (1 - NO_PET_WEIGHT) * score[pid] + NO_PET_WEIGHT * rest_score[pid] for pid in score}
    score = {pid: score[pid] for pid, *_ in products}
    ranked = sorted(score, key=score.get, reverse=True)

    if code := SKU.search(query):  # 상품 코드가 있으면 그 상품을 맨 위에 놓는다
        exact = [pid for (pid,) in conn.execute("SELECT id FROM products WHERE sku = ?", (code.group().upper(),))]
        ranked = exact + [pid for pid in ranked if pid not in exact]
    if order:  # 가장 비싼/싼: 이름에 그 물건이 들어 있는 상품 → 없으면 카테고리 전체 → 없으면 점수 상위 3개
        price = {pid: p for pid, _, p in products}
        named = [pid for pid, name, _ in products if all(PARTICLES.sub("", w) in name for w in text.split())]
        target = named or (ranked if category else ranked[:3])
        target = sorted(target, key=lambda pid: order * price[pid])
        ranked = target + [pid for pid in ranked if pid not in target]
    return ranked[:k]
