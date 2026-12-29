"""데이터베이스 연결. 검색 파일에서 `from db.connect import connect`로 쓴다.

데이터베이스는 파일 하나(data/shop.db)다. 따로 켤 서버가 없다.
벡터 검색은 SQLite 확장 sqlite-vec 가 맡는다.
"""

import sqlite3
from pathlib import Path

import sqlite_vec

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "shop.db"


def connect() -> sqlite3.Connection:
    """data/shop.db 를 열고 sqlite-vec 를 켠다."""
    # 화면(streamlit)은 여러 스레드에서 검색하므로 check_same_thread 를 끈다
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    return conn
