"""SQLite 기반 기사 통합 DB 모듈"""

import sqlite3
import json
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional

DB_PATH = Path(__file__).parent / "news_cache.db"


def get_connection():
    """DB 연결 (WAL 모드 + busy_timeout)"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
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

    # 스키마 확장 (기존 DB 호환)
    _migrate_schema()

    # X-fast 테이블 초기화
    init_xfast_db()


def _migrate_schema():
    """기존 테이블에 새 컬럼 추가 (없는 경우만)"""
    conn = get_connection()
    cursor = conn.cursor()

    new_columns = [
        ("approved_at", "TEXT"),
        ("approval_score", "INTEGER"),
        ("approval_reason", "TEXT"),
        ("approval_keywords", "TEXT"),
        ("evaluated_category", "TEXT"),
        ("research_log_path", "TEXT"),
        ("md_path", "TEXT"),
        ("json_path", "TEXT"),
        ("wp_status", "TEXT"),
        ("completed_at", "TEXT"),
        ("x_post_text", "TEXT"),
        ("x_post_id", "TEXT"),
        ("x_posted_at", "TEXT"),
        ("queue_type", "TEXT"),
        ("processing_started_at", "TEXT"),
        ("xfast_origin_id", "TEXT"),
    ]

    for col_name, col_type in new_columns:
        try:
            cursor.execute(f"ALTER TABLE processed_news ADD COLUMN {col_name} {col_type}")
        except sqlite3.OperationalError:
            pass  # 이미 존재하는 컬럼

    # article_sources 테이블
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS article_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            article_id TEXT NOT NULL,
            source_url TEXT,
            source_title TEXT,
            source_type TEXT DEFAULT 'additional',
            FOREIGN KEY (article_id) REFERENCES processed_news(id)
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_article_sources_aid ON article_sources(article_id)")

    # 중복 출처 정리 후 유니크 인덱스 생성
    try:
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_article_sources_uniq ON article_sources(article_id, source_url)")
    except sqlite3.IntegrityError:
        # 기존 중복 데이터가 있으면 정리 후 재시도
        cursor.execute("""
            DELETE FROM article_sources WHERE id NOT IN (
                SELECT MIN(id) FROM article_sources GROUP BY article_id, source_url
            )
        """)
        conn.commit()
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_article_sources_uniq ON article_sources(article_id, source_url)")

    conn.commit()
    conn.close()


# ── 기존 함수 (호환 유지) ─────────────────────────────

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


# ── 라이프사이클 업데이트 함수 ─────────────────────────

def update_article_approval(article_id: str, approved_data: Dict):
    """승인 시 정보 업데이트"""
    conn = get_connection()
    cursor = conn.cursor()

    keywords_json = json.dumps(approved_data.get('keywords', []), ensure_ascii=False)
    cursor.execute("""
        UPDATE processed_news SET
            status = 'approved',
            approved_at = ?,
            approval_score = ?,
            approval_reason = ?,
            approval_keywords = ?,
            evaluated_category = ?
        WHERE id = ?
    """, (
        approved_data.get('approved_at', datetime.now().isoformat()),
        approved_data.get('score'),
        approved_data.get('reason', ''),
        keywords_json,
        approved_data.get('evaluated_category', approved_data.get('category', '')),
        article_id
    ))

    conn.commit()
    conn.close()


def update_article_research(article_id: str, log_path: str):
    """취재 완료 시 리서치 로그 경로 업데이트"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE processed_news SET
            status = CASE WHEN status IN ('collected', 'approved') THEN 'researched' ELSE status END,
            research_log_path = ?
        WHERE id = ?
    """, (log_path, article_id))
    conn.commit()
    conn.close()


def update_article_written(article_id: str, md_path: str, json_path: str):
    """기사 작성 완료 시 파일 경로 업데이트"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE processed_news SET
            status = CASE WHEN status != 'published' THEN 'written' ELSE status END,
            md_path = ?,
            json_path = ?
        WHERE id = ?
    """, (md_path, json_path, article_id))
    conn.commit()
    conn.close()

    # ChromaDB 벡터 인덱싱 (optional)
    try:
        from . import vector_db
        vector_db.index_article(article_id)
    except Exception:
        pass  # chromadb 미설치 또는 인덱싱 실패 시 무시


def update_article_published(article_id: str):
    """WordPress 업로드 완료"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE processed_news SET
            status = 'published',
            wp_status = 'draft'
        WHERE id = ?
    """, (article_id,))
    conn.commit()
    conn.close()


def mark_article_completed(article_id: str):
    """최종 완료 처리"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE processed_news SET
            status = 'completed',
            completed_at = ?
        WHERE id = ?
    """, (datetime.now().isoformat(), article_id))
    conn.commit()
    conn.close()


# ── X 포스트 관리 ──────────────────────────────────

def update_article_x_draft(article_id: str, post_text: str):
    """X 포스트 초안 저장"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE processed_news SET x_post_text = ? WHERE id = ?
    """, (post_text, article_id))
    conn.commit()
    conn.close()


def update_article_x_posted(article_id: str, tweet_id: str):
    """X 게시 완료 기록"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE processed_news SET
            x_post_id = ?,
            x_posted_at = ?
        WHERE id = ?
    """, (tweet_id, datetime.now().isoformat(), article_id))
    conn.commit()
    conn.close()


# ── 출처 저장/조회 ──────────────────────────────────

def save_article_sources(article_id: str, sources_list: List[Dict]):
    """기사 출처 목록 저장"""
    conn = get_connection()
    cursor = conn.cursor()

    for src in sources_list:
        cursor.execute("""
            INSERT OR IGNORE INTO article_sources (article_id, source_url, source_title, source_type)
            VALUES (?, ?, ?, ?)
        """, (
            article_id,
            src.get('url', ''),
            src.get('title', ''),
            src.get('type', 'additional')
        ))

    conn.commit()
    conn.close()


def get_article_sources(article_id: str) -> List[Dict]:
    """기사 출처 목록 조회"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT source_url, source_title, source_type FROM article_sources WHERE article_id = ?", (article_id,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── 기사 존재 보장 ───────────────────────────────────

def ensure_article_exists(article_id: str, article_data: Dict):
    """기사 레코드가 없으면 생성 (Claude Code가 직접 만든 기사용)"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM processed_news WHERE id = ?", (article_id,))
    if not cursor.fetchone():
        # URL이 비어있으면 고유한 placeholder 사용 (UNIQUE 제약 회피)
        url = article_data.get('url', '') or f'_migrated_{article_id}'
        try:
            cursor.execute("""
                INSERT INTO processed_news (id, url, title, source, collected_at, importance_score, category, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                article_id,
                url,
                article_data.get('title', ''),
                article_data.get('source', ''),
                article_data.get('collected_at', datetime.now().isoformat()),
                article_data.get('score', 0),
                article_data.get('category', ''),
                article_data.get('status', 'collected')
            ))
            conn.commit()
        except Exception:
            pass  # 이미 존재하면 무시
    conn.close()


# ── 조회 함수 ─────────────────────────────────────

def get_article_full(article_id: str) -> Optional[Dict]:
    """단건 상세 조회"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM processed_news WHERE id = ?", (article_id,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return None

    article = dict(row)
    article['sources'] = get_article_sources(article_id)

    # approval_keywords JSON 파싱
    if article.get('approval_keywords'):
        try:
            article['approval_keywords'] = json.loads(article['approval_keywords'])
        except (json.JSONDecodeError, TypeError):
            pass

    return article


def get_all_articles(status: Optional[str] = None, limit: int = 50) -> List[Dict]:
    """목록 조회"""
    conn = get_connection()
    cursor = conn.cursor()

    if status:
        cursor.execute("""
            SELECT id, title, source, status, collected_at, approved_at, importance_score,
                   approval_score, evaluated_category, md_path, wp_status, completed_at
            FROM processed_news
            WHERE status = ?
            ORDER BY collected_at DESC
            LIMIT ?
        """, (status, limit))
    else:
        cursor.execute("""
            SELECT id, title, source, status, collected_at, approved_at, importance_score,
                   approval_score, evaluated_category, md_path, wp_status, completed_at
            FROM processed_news
            ORDER BY collected_at DESC
            LIMIT ?
        """, (limit,))

    rows = cursor.fetchall()
    conn.close()

    results = []
    for row in rows:
        article = dict(row)
        results.append(article)

    return results


def search_articles(keyword: str, limit: int = 20) -> List[Dict]:
    """키워드로 기사 검색"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, title, source, status, collected_at, approval_score, evaluated_category
        FROM processed_news
        WHERE title LIKE ? OR approval_keywords LIKE ?
        ORDER BY collected_at DESC
        LIMIT ?
    """, (f'%{keyword}%', f'%{keyword}%', limit))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── X-fast 파이프라인 DB ─────────────────────────────

def init_xfast_db():
    """X-fast 전용 테이블 생성"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS xfast_posts (
            id TEXT PRIMARY KEY,
            url TEXT UNIQUE NOT NULL,
            title TEXT,
            summary TEXT,
            source TEXT,
            published_at TEXT,
            collected_at TEXT DEFAULT CURRENT_TIMESTAMP,
            importance_score INTEGER,
            keywords TEXT,
            category TEXT,
            reason TEXT,
            status TEXT DEFAULT 'scanned',
            approved_at TEXT,
            x_post_text TEXT,
            x_post_id TEXT,
            x_posted_at TEXT
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_xfast_url ON xfast_posts(url)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_xfast_status ON xfast_posts(status)")

    # promoted_to_website 컬럼 추가 (기존 DB 호환)
    try:
        cursor.execute("ALTER TABLE xfast_posts ADD COLUMN promoted_to_website TEXT")
    except sqlite3.OperationalError:
        pass

    conn.commit()
    conn.close()


def xfast_is_duplicate(url: str) -> bool:
    """X-fast URL 중복 체크 (두 테이블 모두 확인)"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM xfast_posts WHERE url = ?", (url,))
    if cursor.fetchone():
        conn.close()
        return True
    cursor.execute("SELECT 1 FROM processed_news WHERE url = ?", (url,))
    result = cursor.fetchone()
    conn.close()
    return result is not None


def xfast_filter_duplicates(articles: List[Dict]) -> List[Dict]:
    """X-fast 중복 필터링 (xfast_posts + processed_news 양쪽 체크)"""
    conn = get_connection()
    cursor = conn.cursor()

    new_articles = []
    for article in articles:
        url = article.get('url', '')
        cursor.execute("SELECT 1 FROM xfast_posts WHERE url = ?", (url,))
        if cursor.fetchone():
            continue
        cursor.execute("SELECT 1 FROM processed_news WHERE url = ?", (url,))
        if cursor.fetchone():
            continue
        new_articles.append(article)

    conn.close()
    return new_articles


def xfast_save_articles(articles: List[Dict]):
    """X-fast 스캔 결과 저장"""
    conn = get_connection()
    cursor = conn.cursor()

    for article in articles:
        keywords_json = json.dumps(article.get('keywords', []), ensure_ascii=False)
        try:
            cursor.execute("""
                INSERT OR IGNORE INTO xfast_posts
                (id, url, title, summary, source, published_at, collected_at,
                 importance_score, keywords, category, reason, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'scanned')
            """, (
                article.get('id'),
                article.get('url'),
                article.get('title'),
                article.get('summary', ''),
                article.get('source'),
                article.get('published_at'),
                article.get('collected_at', datetime.now().isoformat()),
                article.get('score'),
                keywords_json,
                article.get('evaluated_category', article.get('category', '')),
                article.get('reason', ''),
            ))
        except Exception as e:
            print(f"[ERROR] xfast_save_articles: {e}")

    conn.commit()
    conn.close()


def xfast_update_approved(article_id: str):
    """X-fast 승인 처리"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE xfast_posts SET status = 'approved', approved_at = ? WHERE id = ?
    """, (datetime.now().isoformat(), article_id))
    conn.commit()
    conn.close()


def xfast_update_drafted(article_id: str, post_text: str):
    """X-fast 초안 저장"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE xfast_posts SET status = 'drafted', x_post_text = ? WHERE id = ?
    """, (post_text, article_id))
    conn.commit()
    conn.close()


def xfast_update_posted(article_id: str, tweet_id: str):
    """X-fast 게시 완료"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE xfast_posts SET status = 'posted', x_post_id = ?, x_posted_at = ? WHERE id = ?
    """, (tweet_id, datetime.now().isoformat(), article_id))
    conn.commit()
    conn.close()


def xfast_get_article(article_id: str) -> Optional[Dict]:
    """X-fast 단건 조회 (부분 ID 지원)"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM xfast_posts WHERE id LIKE ?", (f'{article_id}%',))
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        return None
    if len(rows) > 1:
        return None  # 여러 건 매칭 시 None

    article = dict(rows[0])
    if article.get('keywords'):
        try:
            article['keywords'] = json.loads(article['keywords'])
        except (json.JSONDecodeError, TypeError):
            pass
    return article


def xfast_get_articles(status: Optional[str] = None, limit: int = 50) -> List[Dict]:
    """X-fast 목록 조회"""
    conn = get_connection()
    cursor = conn.cursor()

    if status:
        cursor.execute("""
            SELECT * FROM xfast_posts WHERE status = ?
            ORDER BY collected_at DESC LIMIT ?
        """, (status, limit))
    else:
        cursor.execute("""
            SELECT * FROM xfast_posts
            ORDER BY collected_at DESC LIMIT ?
        """, (limit,))

    rows = cursor.fetchall()
    conn.close()

    results = []
    for row in rows:
        article = dict(row)
        if article.get('keywords'):
            try:
                article['keywords'] = json.loads(article['keywords'])
            except (json.JSONDecodeError, TypeError):
                pass
        results.append(article)
    return results


# 모듈 로드 시 DB 초기화
init_db()


if __name__ == "__main__":
    init_db()
    print(get_stats())
