"""X-fast 파이프라인 — 외신 뉴스를 빠르게 X 포스트로 전환하는 경량 파이프라인"""

import json
import asyncio
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional

from . import db
from . import queue_manager
from .rss_parser import fetch_all_feeds
from .scorer import evaluate_articles
from .x_poster import validate_x_post_length, post_to_x


# ── 파이프라인 함수 ──────────────────────────────────

def xfast_scan(hours: int = 12, top_n: int = 10):
    """RSS 수집 → 중복 필터 → LLM 평가 → 텔레그램 알림"""
    print(f"\n⚡ X-fast 스캔 시작 (최근 {hours}시간, 상위 {top_n}개)")
    print("=" * 60)

    # 1. RSS 수집
    all_articles = fetch_all_feeds(hours=hours)
    if not all_articles:
        print("📭 수집된 기사가 없습니다.")
        return []

    # 2. 중복 필터
    new_articles = db.xfast_filter_duplicates(all_articles)
    print(f"[INFO] 중복 제거 후: {len(new_articles)}건 (전체 {len(all_articles)}건)")

    if not new_articles:
        print("📭 새로운 기사가 없습니다.")
        return []

    # 3. LLM 평가
    top_articles = evaluate_articles(new_articles, top_n=top_n)

    # 4. DB 저장
    db.xfast_save_articles(top_articles)
    print(f"[INFO] DB 저장 완료: {len(top_articles)}건")

    # 5. 텔레그램 알림
    try:
        from .telegram_bot import send_xfast_alert
        asyncio.run(send_xfast_alert(top_articles))
    except Exception as e:
        print(f"[WARN] 텔레그램 알림 실패: {e}")

    print(f"\n✅ X-fast 스캔 완료: {len(top_articles)}건 전송됨")
    return top_articles


def xfast_show():
    """X-fast 대기열 표시"""
    pending = queue_manager.get_pending('xfast')
    status = queue_manager.get_queue_status('xfast')
    xf = status.get('xfast', {})

    print(f"\n⚡ X-fast 대기열")
    print(f"   대기: {xf.get('approved', 0)}건 | 처리중: {xf.get('processing', 0)}건 | 완료: {xf.get('posted', 0)}건")
    print("-" * 60)

    if not pending:
        print("📭 대기열이 비어있습니다.")
        return

    for i, article in enumerate(pending, 1):
        print(f"{i}. [{article.get('score', 0)}점] {article.get('title', '')[:50]}...")
        print(f"   🔗 {article.get('url', '')}")
        print(f"   📌 {article.get('source', '')} | {article.get('evaluated_category', article.get('category', ''))}")
        if article.get('keywords'):
            kw = article['keywords']
            if isinstance(kw, str):
                try:
                    kw = json.loads(kw)
                except (json.JSONDecodeError, TypeError):
                    kw = []
            print(f"   🔑 {', '.join(kw[:5])}")
        print()

    print(f"\n다음 기사: python3 -m news_curator.run_pipeline --xf-next")


def xfast_next():
    """다음 기사 가져오기"""
    article = queue_manager.get_next_pending('xfast')

    if not article:
        print("📭 X-fast 대기열이 비어있습니다.")
        return None

    print("\n" + "=" * 60)
    print("⚡ X-fast 다음 기사")
    print("=" * 60)
    print(f"\n제목: {article.get('title', '')}")
    print(f"URL: {article.get('url', '')}")
    print(f"출처: {article.get('source', '')}")
    print(f"카테고리: {article.get('evaluated_category', article.get('category', ''))}")
    print(f"중요도: {article.get('score', 0)}점")

    keywords = article.get('keywords', [])
    if isinstance(keywords, str):
        try:
            keywords = json.loads(keywords)
        except (json.JSONDecodeError, TypeError):
            keywords = []
    print(f"키워드: {', '.join(keywords)}")
    print(f"선정 사유: {article.get('reason', '')}")
    print(f"\nID: {article.get('id', '')}")
    print("\n" + "=" * 60)
    print("\n위 URL을 WebFetch로 읽고 X 포스트를 작성하세요.")
    print("x_writing_guide.md를 참고하여 작성한 뒤:")
    print("  1. xfast_save_draft(article_id, post_text)로 저장")
    print("  2. python3 -m news_curator.run_pipeline --xf-preview <ID>")
    print("  3. python3 -m news_curator.run_pipeline --xf-post <ID>")
    print("=" * 60)

    return article


def xfast_save_draft(article_id: str, post_text: str):
    """X-fast 포스트 초안 저장"""
    _, char_count = validate_x_post_length(post_text)
    db.xfast_update_drafted(article_id, post_text)
    print(f"✅ X-fast 초안 저장 완료 ({char_count}자)")


def xfast_preview(article_id: str):
    """X-fast 초안 미리보기"""
    article = db.xfast_get_article(article_id)

    if not article:
        print(f"❌ ID '{article_id}'에 매칭되는 X-fast 기사가 없습니다.")
        return

    x_text = article.get('x_post_text')
    if not x_text:
        print(f"❌ X 포스트 초안이 없습니다: {article.get('title', '')}")
        print(f"   원문을 읽고 X 포스트를 작성한 뒤 xfast_save_draft()로 저장하세요.")
        return

    _, char_count = validate_x_post_length(x_text)

    print(f"\n⚡ X-fast 포스트 미리보기")
    print(f"   기사: {article.get('title', '')}")
    print(f"   글자 수: {char_count}자")
    print(f"{'━' * 50}")
    print(x_text)
    print(f"{'━' * 50}")
    print(f"\n게시: python3 -m news_curator.run_pipeline --xf-post {article['id'][:12]}")


def xfast_post(article_id: str):
    """X에 실제 게시"""
    article = db.xfast_get_article(article_id)

    if not article:
        print(f"❌ ID '{article_id}'에 매칭되는 X-fast 기사가 없습니다.")
        return

    if article.get('x_post_id'):
        print(f"⚠️  이미 게시된 기사입니다.")
        print(f"   Tweet ID: {article['x_post_id']}")
        print(f"   URL: https://x.com/i/status/{article['x_post_id']}")
        return

    x_text = article.get('x_post_text')
    if not x_text:
        print(f"❌ X 포스트 초안이 없습니다: {article.get('title', '')}")
        return

    print(f"\n⚡ X-fast 게시 중...")
    print(f"   기사: {article.get('title', '')}")
    print(f"{'─' * 40}")
    print(x_text)
    print(f"{'─' * 40}")

    result = post_to_x(x_text)

    if result.get('success'):
        tweet_id = result['tweet_id']
        db.xfast_update_posted(article['id'], tweet_id)
        queue_manager.mark_completed(article['id'], 'xfast')
        print(f"\n✅ X-fast 게시 완료!")
        print(f"   Tweet ID: {tweet_id}")
        print(f"   URL: https://x.com/i/status/{tweet_id}")
    else:
        print(f"\n❌ X 게시 실패: {result.get('error', 'Unknown error')}")


def xfast_complete(article_id: str):
    """X-fast 완료 처리"""
    article = db.xfast_get_article(article_id)
    if not article:
        print(f"❌ ID '{article_id}'에 매칭되는 X-fast 기사가 없습니다.")
        return

    if queue_manager.mark_completed(article['id'], 'xfast'):
        print(f"✅ X-fast 완료 처리됨: {article.get('title', '')[:40]}")
    else:
        print(f"ℹ️  이미 완료되었거나 처리 중이 아닌 기사입니다.")
