"""메인 뉴스 큐레이션 로직"""

import asyncio
from datetime import datetime
from typing import List, Dict

from .rss_parser import fetch_all_feeds
from .db import filter_duplicates, save_articles
from .scorer import evaluate_articles
from .telegram_bot import send_news_alert


def curate_news(hours: int = 24, top_n: int = 10) -> List[Dict]:
    """
    뉴스 큐레이션 실행

    1. RSS에서 뉴스 수집
    2. 중복 필터링
    3. LLM으로 중요도 평가
    4. 상위 N개 선정
    5. DB에 저장
    6. 텔레그램 알림

    Args:
        hours: 최근 N시간 내 뉴스만 수집
        top_n: 상위 N개 기사 선정

    Returns:
        선정된 기사 목록
    """
    print("=" * 50)
    print(f"[{datetime.now()}] 뉴스 큐레이션 시작")
    print("=" * 50)

    # 1. RSS에서 뉴스 수집
    print("\n[STEP 1] RSS 피드에서 뉴스 수집...")
    all_articles = fetch_all_feeds(hours=hours)
    print(f"  → {len(all_articles)}건 수집됨")

    if not all_articles:
        print("[WARN] 수집된 기사가 없습니다.")
        return []

    # 2. 중복 필터링
    print("\n[STEP 2] 중복 기사 필터링...")
    new_articles = filter_duplicates(all_articles)
    print(f"  → {len(new_articles)}건 신규 (중복 {len(all_articles) - len(new_articles)}건 제외)")

    if not new_articles:
        print("[WARN] 새로운 기사가 없습니다.")
        return []

    # 3. LLM으로 중요도 평가
    print(f"\n[STEP 3] 중요도 평가 (최대 {min(len(new_articles), 30)}건)...")
    # 너무 많으면 30개만 평가 (API 비용 절감)
    articles_to_evaluate = new_articles[:30]
    top_articles = evaluate_articles(articles_to_evaluate, top_n=top_n)

    # 4. DB에 저장
    print("\n[STEP 4] DB에 저장...")
    save_articles(top_articles)
    print(f"  → {len(top_articles)}건 저장됨")

    # 5. 결과 출력
    print("\n[RESULT] 선정된 기사:")
    print("-" * 50)
    for i, article in enumerate(top_articles, 1):
        print(f"{i}. [{article.get('score', 0)}점] {article.get('title', '')[:50]}")
        print(f"   출처: {article.get('source', '')} | 카테고리: {article.get('evaluated_category', '')}")
        print()

    return top_articles


def run_with_notification(hours: int = 24, top_n: int = 10):
    """큐레이션 실행 + 텔레그램 알림"""
    top_articles = curate_news(hours=hours, top_n=top_n)

    if top_articles:
        print("\n[STEP 5] 텔레그램 알림 발송...")
        asyncio.run(send_news_alert(top_articles))
        print("  → 알림 발송 완료")
    else:
        print("\n[INFO] 발송할 기사가 없습니다.")

    print("\n" + "=" * 50)
    print(f"[{datetime.now()}] 큐레이션 완료")
    print("=" * 50)


if __name__ == "__main__":
    run_with_notification()
