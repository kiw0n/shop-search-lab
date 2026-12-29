"""쿠팡 파트너스 상품 검색과 검색 페이지 링크."""

import hashlib
import hmac
import json
import os
import re
from collections import deque
from datetime import datetime, timezone
from http.client import HTTPException, HTTPSConnection
from threading import Lock
from time import monotonic
from typing import NamedTuple
from urllib.parse import urlencode, urlsplit

from search.my_best import CHEAPEST, FILLER, PRICIEST, read_price

HOST = "api-gateway.coupang.com"
SEARCH_PATH = "/v2/providers/affiliate_open_api/apis/openapi/products/search"
REQUEST_TIMES: deque[float] = deque()
REQUEST_LOCK = Lock()


class CoupangError(Exception):
    """화면에 보여 줄 쿠팡 조회 오류."""


class Product(NamedTuple):
    id: str
    name: str
    price: int
    url: str


def available() -> bool:
    return bool(os.getenv("COUPANG_ACCESS_KEY") and os.getenv("COUPANG_SECRET_KEY"))


def keyword_for(question: str) -> str:
    """가격과 질문 표현을 빼고 사용자가 수정할 수 있는 검색어를 만든다."""
    _, _, keyword = read_price(question)
    for pattern in (FILLER, CHEAPEST, PRICIEST):
        keyword = pattern.sub(" ", keyword)
    keyword = re.sub(r"\s*(?:추천|검색|찾기)(?=[?!？。]*$)", "", keyword.strip())
    return " ".join(keyword.split()).rstrip("?!？。 ") or question.strip()


def search_url(keyword: str) -> str:
    return "https://www.coupang.com/np/search?" + urlencode({"q": keyword})


def reserve_request() -> None:
    """한 앱 프로세스에서 서로 다른 방문자의 요청도 합산한다."""
    with REQUEST_LOCK:
        now = monotonic()
        while REQUEST_TIMES and now - REQUEST_TIMES[0] >= 3600:
            REQUEST_TIMES.popleft()
        if len(REQUEST_TIMES) >= 10:
            raise CoupangError("쿠팡 API의 시간당 조회 한도에 도달했습니다.")
        REQUEST_TIMES.append(now)


def fetch(keyword: str) -> list[Product]:
    """파트너스 API의 상품명·가격·상품 링크를 읽는다."""
    access = os.getenv("COUPANG_ACCESS_KEY", "")
    secret = os.getenv("COUPANG_SECRET_KEY", "")
    if not access or not secret:
        raise CoupangError("쿠팡 파트너스 API 키를 설정해 주세요.")

    query = urlencode({"keyword": keyword, "limit": 10})
    signed_at = datetime.now(timezone.utc).strftime("%y%m%dT%H%M%SZ")
    message = f"{signed_at}GET{SEARCH_PATH}{query}"
    signature = hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()
    auth = f"CEA algorithm=HmacSHA256, access-key={access}, signed-date={signed_at}, signature={signature}"

    reserve_request()
    connection = HTTPSConnection(HOST, timeout=5)
    try:
        connection.request("GET", f"{SEARCH_PATH}?{query}", headers={"Authorization": auth})
        with connection.getresponse() as response:
            if response.status in (401, 403):
                raise CoupangError("쿠팡 API 키 또는 상품 검색 권한을 확인해 주세요.")
            if response.status == 429:
                raise CoupangError("쿠팡 API의 조회 한도에 도달했습니다.")
            if response.status != 200:
                raise CoupangError("쿠팡 상품을 조회하지 못했습니다.")
            payload = json.loads(response.read(1024 * 1024))
    except (OSError, HTTPException, ValueError) as error:
        raise CoupangError("쿠팡 상품을 조회하지 못했습니다.") from error
    finally:
        connection.close()

    if not isinstance(payload, dict) or str(payload.get("rCode")) != "0":
        raise CoupangError("쿠팡 API가 상품 검색 요청을 처리하지 못했습니다.")
    data = payload.get("data")
    rows = data.get("productData") if isinstance(data, dict) else None
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise CoupangError("쿠팡 API의 상품 응답 형식을 확인해 주세요.")
    return read_products(rows)


def read_products(rows: list) -> list[Product]:
    products = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        pid = str(row.get("productId", ""))
        name = row.get("productName")
        price = row.get("productPrice")
        url = row.get("productUrl")
        if not re.fullmatch(r"[0-9]+", pid) or not isinstance(name, str) or not name.strip():
            continue
        if type(price) is not int or price <= 0 or not isinstance(url, str):
            continue
        try:
            link = urlsplit(url)
            if link.scheme not in {"http", "https"} or link.hostname not in {"www.coupang.com", "link.coupang.com", "coupa.ng"}:
                continue
            if link.username or link.password or link.port not in {None, 443, 80}:
                continue
        except ValueError:
            continue
        products.setdefault(pid, Product(f"C{pid}", " ".join(name.split()), price, url))
    return list(products.values())


def matching_products(question: str, products: list[Product]) -> tuple[Product, ...]:
    low, high, text = read_price(question)
    matches = [product for product in products if low <= product.price <= high]
    if CHEAPEST.search(text) or PRICIEST.search(text):
        matches.sort(key=lambda product: product.price, reverse=not CHEAPEST.search(text))
    return tuple(matches[:3])
