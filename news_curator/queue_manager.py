"""승인 큐 관리 모듈"""

import json
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional
from . import db

QUEUE_FILE = Path(__file__).parent.parent / "approved_queue.json"


def load_queue() -> Dict:
    """큐 파일 로드"""
    if not QUEUE_FILE.exists():
        return {"pending": [], "processing": [], "completed": []}

    with open(QUEUE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_queue(queue: Dict):
    """큐 파일 저장"""
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(queue, f, ensure_ascii=False, indent=2)


def add_to_pending(article: Dict) -> bool:
    """기사를 대기열에 추가"""
    queue = load_queue()

    # 중복 체크 (pending + processing + completed)
    existing_ids = [a['id'] for a in queue['pending']]
    existing_ids += [a['id'] for a in queue['processing']]
    existing_ids += [a['id'] for a in queue['completed']]

    if article['id'] in existing_ids:
        return False

    article['approved_at'] = datetime.now().isoformat()
    article['note'] = ''
    queue['pending'].append(article)
    save_queue(queue)

    # DB 동기화: 승인 정보 기록
    try:
        db.update_article_approval(article['id'], {
            'approved_at': article['approved_at'],
            'score': article.get('score'),
            'reason': article.get('reason', ''),
            'keywords': article.get('keywords', []),
            'evaluated_category': article.get('evaluated_category', article.get('category', '')),
        })
    except Exception as e:
        print(f"[WARN] DB 승인 동기화 실패: {e}")

    return True


def get_pending() -> List[Dict]:
    """대기 중인 기사 목록"""
    queue = load_queue()
    return queue.get('pending', [])


def get_next_pending() -> Optional[Dict]:
    """다음 처리할 기사 가져오기 (pending -> processing)"""
    queue = load_queue()

    if not queue['pending']:
        return None

    article = queue['pending'].pop(0)
    article['started_at'] = datetime.now().isoformat()
    queue['processing'].append(article)
    save_queue(queue)

    return article


def mark_completed(article_id: str, result_url: str = None):
    """기사 처리 완료 표시"""
    queue = load_queue()

    for i, article in enumerate(queue['processing']):
        if article['id'] == article_id:
            article['completed_at'] = datetime.now().isoformat()
            article['result_url'] = result_url
            queue['completed'].append(article)
            queue['processing'].pop(i)
            save_queue(queue)

            # DB 동기화: 완료 처리
            try:
                db.mark_article_completed(article_id)
            except Exception as e:
                print(f"[WARN] DB 완료 동기화 실패: {e}")

            return True

    return False


def remove_from_pending(article_id: str) -> bool:
    """대기열에서 기사 제거"""
    queue = load_queue()

    for i, article in enumerate(queue['pending']):
        if article['id'] == article_id:
            queue['pending'].pop(i)
            save_queue(queue)
            return True

    return False


def clear_pending():
    """대기열 비우기"""
    queue = load_queue()
    queue['pending'] = []
    save_queue(queue)


def get_queue_status() -> Dict:
    """큐 상태 요약"""
    queue = load_queue()
    return {
        'pending_count': len(queue['pending']),
        'processing_count': len(queue['processing']),
        'completed_count': len(queue['completed'])
    }


if __name__ == "__main__":
    # 테스트
    print(get_queue_status())
