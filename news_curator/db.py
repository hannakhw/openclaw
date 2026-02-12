"""SQLite 기반 중복 체크 모듈"""

import sqlite3
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional

DB_PATH = Path(__file__).parent / "news_cache.db"


def get_connection():
    """DB 연결"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """DB 초기화"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS processed_news (
            id TEXT PRIMARY KEY,
            url TEXT UNIQUE NOT NULL,
            title TEXT,
            source TEXT,
            published_at TEXT,
            collected_at TEXT DEFAULT CURRENT_TIMESTAMP,
            importance_score INTEGER,
            status TEXT DEFAULT 'collected',
            category TEXT
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_url ON processed_news(url)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_collected_at ON processed_news(collected_at)")

    conn.commit()
    conn.close()


def is_duplicate(url: str) -> bool:
    """URL 중복 체크"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM processed_news WHERE url = ?", (url,))
    result = cursor.fetchone()
    conn.close()
    return result is not None


def filter_duplicates(articles: List[Dict]) -> List[Dict]:
    """중복 기사 필터링"""
    conn = get_connection()
    cursor = conn.cursor()

    new_articles = []
    for article in articles:
        cursor.execute("SELECT 1 FROM processed_news WHERE url = ?", (article['url'],))
        if not cursor.fetchone():
            new_articles.append(article)

    conn.close()
    return new_articles


def save_articles(articles: List[Dict]):
    """기사 목록 DB에 저장"""
    conn = get_connection()
    cursor = conn.cursor()

    for article in articles:
        try:
            cursor.execute("""
                INSERT OR IGNORE INTO processed_news
                (id, url, title, source, published_at, collected_at, importance_score, category)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                article.get('id'),
                article.get('url'),
                article.get('title'),
                article.get('source'),
                article.get('published_at'),
                article.get('collected_at', datetime.now().isoformat()),
                article.get('score'),
                article.get('category')
            ))
        except Exception as e:
            print(f"[ERROR] Failed to save article: {e}")

    conn.commit()
    conn.close()


def update_status(article_id: str, status: str):
    """기사 상태 업데이트"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE processed_news SET status = ? WHERE id = ?", (status, article_id))
    conn.commit()
    conn.close()


def get_stats() -> Dict:
    """DB 통계"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM processed_news")
    total = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM processed_news WHERE status = 'collected'")
    collected = cursor.fetchone()[0]

    conn.close()
    return {'total': total, 'collected': collected}


# 모듈 로드 시 DB 초기화
init_db()


if __name__ == "__main__":
    init_db()
    print(get_stats())
