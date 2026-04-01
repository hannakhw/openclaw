"""통합 큐 관리 모듈 — DB(SQLite) 기반

JSON 파일 큐(approved_queue.json, xfast_queue.json)를 폐기하고
DB(processed_news, xfast_posts)의 status 컬럼을 유일한 큐로 사용한다.

상태 흐름:
  website: collected → approved → processing → written → published → completed
  xfast:   scanned  → approved → processing → drafted → posted
"""

import json
from pathlib import Path
from datetime import datetime, timedelta
from typing import List, Dict, Optional

from . import db

PROJECT_ROOT = Path(__file__).parent.parent


# ── 통합 큐 API ──────────────────────────────────────

def add_to_queue(article: Dict, pipeline: str = 'website') -> bool:
    """기사를 대기열에 추가 (URL 기반 양쪽 테이블 중복 체크)

    Returns:
        True if added, False if duplicate
    """
    url = article.get('url', '')
    article_id = article.get('id', '')

    if not url and not article_id:
        return False

    conn = db.get_connection()
    cursor = conn.cursor()

    # 양쪽 테이블 중복 체크
    if url:
        cursor.execute("SELECT 1 FROM processed_news WHERE url = ?", (url,))
        pn_row = cursor.fetchone()
        cursor.execute("SELECT 1 FROM xfast_posts WHERE url = ?", (url,))
        xf_row = cursor.fetchone()

        if pipeline == 'website' and pn_row:
            # 이미 processed_news에 있으면 approved로 업데이트만
            cursor.execute(
                "SELECT status FROM processed_news WHERE url = ?", (url,)
            )
            status_row = cursor.fetchone()
            if status_row and status_row[0] in ('approved', 'processing', 'written', 'published', 'completed'):
                conn.close()
                return False
        elif pipeline == 'xfast' and xf_row:
            cursor.execute(
                "SELECT status FROM xfast_posts WHERE url = ?", (url,)
            )
            status_row = cursor.fetchone()
            if status_row and status_row[0] in ('approved', 'processing', 'drafted', 'posted'):
                conn.close()
                return False

    conn.close()

    now = datetime.now().isoformat()

    if pipeline == 'website':
        # ensure_article_exists + approved 상태 전환
        db.ensure_article_exists(article_id, {
            'url': url,
            'title': article.get('title', ''),
            'source': article.get('source', ''),
            'category': article.get('evaluated_category', article.get('category', '')),
            'status': 'collected',
        })
        # DB 컬럼명(approval_score 등) → score 필드 fallback
        score = article.get('score') or article.get('approval_score')
        reason = article.get('reason') or article.get('approval_reason', '')
        keywords = article.get('keywords') or article.get('approval_keywords', [])
        db.update_article_approval(article_id, {
            'approved_at': now,
            'score': score,
            'reason': reason,
            'keywords': keywords,
            'evaluated_category': article.get('evaluated_category', article.get('category', '')),
        })
        # queue_type 마킹
        conn = db.get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE processed_news SET queue_type = 'website' WHERE id = ?",
            (article_id,)
        )
        conn.commit()
        conn.close()

    elif pipeline == 'xfast':
        # xfast_posts 테이블에서 approved 처리
        db.xfast_update_approved(article_id)

    return True


def get_pending(pipeline: str = 'website') -> List[Dict]:
    """대기 중인(approved) 기사 목록"""
    if pipeline == 'website':
        return db.get_all_articles(status='approved', limit=50)
    else:
        return db.xfast_get_articles(status='approved', limit=50)


def get_next_pending(pipeline: str = 'website') -> Optional[Dict]:
    """다음 처리할 기사 가져오기 (approved → processing, atomic)

    Returns:
        article dict or None
    """
    conn = db.get_connection()
    cursor = conn.cursor()

    if pipeline == 'website':
        cursor.execute("""
            SELECT id FROM processed_news
            WHERE status = 'approved'
            ORDER BY approved_at ASC
            LIMIT 1
        """)
        row = cursor.fetchone()
        if not row:
            conn.close()
            return None

        article_id = row[0]
        now = datetime.now().isoformat()
        cursor.execute("""
            UPDATE processed_news
            SET status = 'processing', processing_started_at = ?
            WHERE id = ? AND status = 'approved'
        """, (now, article_id))
        conn.commit()

        if cursor.rowcount == 0:
            conn.close()
            return None

        conn.close()
        return db.get_article_full(article_id)

    else:  # xfast
        cursor.execute("""
            SELECT id FROM xfast_posts
            WHERE status = 'approved'
            ORDER BY approved_at ASC
            LIMIT 1
        """)
        row = cursor.fetchone()
        if not row:
            conn.close()
            return None

        article_id = row[0]
        cursor.execute("""
            UPDATE xfast_posts
            SET status = 'processing'
            WHERE id = ? AND status = 'approved'
        """, (article_id,))
        conn.commit()

        if cursor.rowcount == 0:
            conn.close()
            return None

        conn.close()
        return db.xfast_get_article(article_id)


def mark_completed(article_id: str, pipeline: str = 'website') -> bool:
    """완료 처리"""
    if pipeline == 'website':
        db.mark_article_completed(article_id)
        return True
    else:
        # xfast는 posted 상태가 최종
        article = db.xfast_get_article(article_id)
        if article and article.get('status') in ('processing', 'drafted', 'posted'):
            conn = db.get_connection()
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE xfast_posts SET status = 'posted', x_posted_at = ?
                WHERE id = ?
            """, (datetime.now().isoformat(), article['id']))
            conn.commit()
            conn.close()
            return True
        return False


def get_queue_status(pipeline: str = None) -> Dict:
    """통합 큐 상태 조회

    Args:
        pipeline: 'website', 'xfast', or None (both)
    """
    conn = db.get_connection()
    cursor = conn.cursor()

    result = {}

    if pipeline in (None, 'website'):
        cursor.execute("""
            SELECT status, COUNT(*) FROM processed_news
            WHERE status IN ('approved', 'processing', 'written', 'published', 'completed')
            GROUP BY status
        """)
        website_stats = {row[0]: row[1] for row in cursor.fetchall()}
        result['website'] = {
            'approved': website_stats.get('approved', 0),
            'processing': website_stats.get('processing', 0),
            'written': website_stats.get('written', 0),
            'published': website_stats.get('published', 0),
            'completed': website_stats.get('completed', 0),
        }

    if pipeline in (None, 'xfast'):
        cursor.execute("""
            SELECT status, COUNT(*) FROM xfast_posts
            WHERE status IN ('approved', 'processing', 'drafted', 'posted')
            GROUP BY status
        """)
        xfast_stats = {row[0]: row[1] for row in cursor.fetchall()}
        result['xfast'] = {
            'approved': xfast_stats.get('approved', 0),
            'processing': xfast_stats.get('processing', 0),
            'drafted': xfast_stats.get('drafted', 0),
            'posted': xfast_stats.get('posted', 0),
        }

    conn.close()
    return result


def clear_pending(pipeline: str = 'website'):
    """approved → collected 되돌림 (대기열 비우기)"""
    conn = db.get_connection()
    cursor = conn.cursor()

    if pipeline == 'website':
        cursor.execute("""
            UPDATE processed_news SET status = 'collected'
            WHERE status = 'approved'
        """)
    else:
        cursor.execute("""
            UPDATE xfast_posts SET status = 'scanned'
            WHERE status = 'approved'
        """)

    conn.commit()
    conn.close()


def promote_xfast_to_website(xfast_id: str) -> Optional[str]:
    """X-fast 기사를 웹사이트 파이프라인으로 승격

    Returns:
        new article_id in processed_news, or None on failure
    """
    xf_article = db.xfast_get_article(xfast_id)
    if not xf_article:
        return None

    import hashlib
    new_id = hashlib.md5(
        (xf_article['url'] + '_promoted').encode()
    ).hexdigest()[:12]

    # processed_news에 추가
    db.ensure_article_exists(new_id, {
        'url': xf_article['url'],
        'title': xf_article.get('title', ''),
        'source': xf_article.get('source', ''),
        'category': xf_article.get('category', ''),
        'status': 'collected',
    })

    # approved 상태로 전환
    keywords = xf_article.get('keywords', [])
    if isinstance(keywords, str):
        try:
            keywords = json.loads(keywords)
        except (json.JSONDecodeError, TypeError):
            keywords = []

    db.update_article_approval(new_id, {
        'score': xf_article.get('importance_score', 0),
        'reason': f"X-fast에서 승격 (원본 ID: {xf_article['id'][:12]})",
        'keywords': keywords,
        'evaluated_category': xf_article.get('category', ''),
    })

    # xfast_origin_id, queue_type 마킹
    conn = db.get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE processed_news SET queue_type = 'website', xfast_origin_id = ?
        WHERE id = ?
    """, (xf_article['id'], new_id))

    # xfast_posts에 promoted 표시
    cursor.execute("""
        UPDATE xfast_posts SET promoted_to_website = ?
        WHERE id = ?
    """, (new_id, xf_article['id']))

    conn.commit()
    conn.close()

    return new_id


def recover_stale_processing(timeout_minutes: int = 60) -> int:
    """오래된 processing 상태를 approved로 복구

    Returns:
        recovered count
    """
    cutoff = (datetime.now() - timedelta(minutes=timeout_minutes)).isoformat()
    conn = db.get_connection()
    cursor = conn.cursor()

    # website
    cursor.execute("""
        UPDATE processed_news SET status = 'approved', processing_started_at = NULL
        WHERE status = 'processing' AND processing_started_at < ?
    """, (cutoff,))
    website_recovered = cursor.rowcount

    # xfast
    cursor.execute("""
        UPDATE xfast_posts SET status = 'approved'
        WHERE status = 'processing' AND approved_at < ?
    """, (cutoff,))
    xfast_recovered = cursor.rowcount

    conn.commit()
    conn.close()

    return website_recovered + xfast_recovered


def migrate_json_queues():
    """기존 JSON 큐 파일 → DB 1회성 마이그레이션

    approved_queue.json → processed_news (approved)
    xfast_queue.json → xfast_posts (approved)
    """
    migrated = {'website': 0, 'xfast': 0}

    # 1. approved_queue.json
    aq_file = PROJECT_ROOT / "approved_queue.json"
    if aq_file.exists():
        try:
            with open(aq_file, 'r', encoding='utf-8') as f:
                queue_data = json.load(f)

            for article in queue_data.get('pending', []):
                if add_to_queue(article, 'website'):
                    migrated['website'] += 1

            # 백업
            backup = aq_file.with_suffix('.json.bak')
            aq_file.rename(backup)
            print(f"  approved_queue.json → .bak ({migrated['website']}건 이관)")
        except Exception as e:
            print(f"  [WARN] approved_queue.json 마이그레이션 실패: {e}")

    # 2. xfast_queue.json
    xq_file = PROJECT_ROOT / "xfast_queue.json"
    if xq_file.exists():
        try:
            with open(xq_file, 'r', encoding='utf-8') as f:
                queue_data = json.load(f)

            for article in queue_data.get('pending', []):
                article_id = article.get('id', '')
                # xfast_posts에 레코드가 있는지 확인
                existing = db.xfast_get_article(article_id)
                if existing:
                    if add_to_queue(article, 'xfast'):
                        migrated['xfast'] += 1
                else:
                    # DB에 없으면 먼저 저장
                    db.xfast_save_articles([article])
                    if add_to_queue(article, 'xfast'):
                        migrated['xfast'] += 1

            backup = xq_file.with_suffix('.json.bak')
            xq_file.rename(backup)
            print(f"  xfast_queue.json → .bak ({migrated['xfast']}건 이관)")
        except Exception as e:
            print(f"  [WARN] xfast_queue.json 마이그레이션 실패: {e}")

    # 3. current_articles.json 삭제
    for f in ['current_articles.json', 'xfast_current_articles.json']:
        fp = PROJECT_ROOT / f
        if fp.exists():
            fp.unlink()
            print(f"  {f} 삭제됨")

    return migrated


# ── 하위 호환 래퍼 (deprecated, 기존 코드 호환용) ─────────

def add_to_pending(article: Dict) -> bool:
    """[deprecated] add_to_queue(article, 'website') 래퍼"""
    return add_to_queue(article, 'website')


def get_pending_legacy() -> List[Dict]:
    """[deprecated] get_pending('website') 래퍼"""
    return get_pending('website')


def remove_from_pending(article_id: str) -> bool:
    """[deprecated] DB 기반에서는 불필요 — completed로 처리"""
    mark_completed(article_id, 'website')
    return True


if __name__ == "__main__":
    print(get_queue_status())
