"""
하이브리드 뉴스 파이프라인 — 3단계 분리 실행

Phase 1: RSS 수집 + 스코어링 + 승인
Phase 2: Claude Code 심층 취재 + 기사 작성 (외부에서 실행)
Phase 3: written 상태 기사 일괄 배포

Usage:
    # Phase 1-A: 수집 + 자동 승인 (6AM 자동 모드)
    python3 -m news_curator.daily_pipeline --collect

    # Phase 1-B: 수집 + 텔레그램 알림 (수동 모드)
    python3 -m news_curator.daily_pipeline --collect --notify

    # Phase 3: 일괄 배포
    python3 -m news_curator.daily_pipeline --publish-all
"""

import os
import sys
import json
import argparse
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional

from dotenv import load_dotenv

load_dotenv()

from .rss_parser import fetch_all_feeds
from .db import (
    filter_duplicates, save_articles, update_article_approval,
    update_article_published, mark_article_completed,
    ensure_article_exists, get_all_articles, get_article_full,
)
from .scorer import evaluate_articles
from .publish_agent import publish_to_wordpress
from .x_poster import get_x_draft, post_to_x, save_x_draft
from . import queue_manager

PROJECT_ROOT = Path(__file__).parent.parent
LOGS_DIR = PROJECT_ROOT / "logs"
TOP_N = 5


def setup_logging() -> logging.Logger:
    """이중 로깅 설정: 파일 + stdout"""
    LOGS_DIR.mkdir(exist_ok=True)

    today = datetime.now().strftime("%Y-%m-%d")
    log_file = LOGS_DIR / f"daily_pipeline_{today}.log"

    logger = logging.getLogger("daily_pipeline")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter("[%(asctime)s] %(levelname)s %(message)s", datefmt="%H:%M:%S")

    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(sh)

    return logger


# ── 단계별 함수 ──────────────────────────────────────

def step_collect_and_score(logger: logging.Logger) -> List[Dict]:
    """RSS 수집 + 중복 필터 + 스코어링 -> 상위 N개 반환"""
    logger.info("=" * 50)
    logger.info("[STEP 1] RSS 수집 시작")

    all_articles = fetch_all_feeds(hours=24)
    logger.info(f"  수집된 기사: {len(all_articles)}건")

    if not all_articles:
        raise RuntimeError("RSS에서 수집된 기사가 없습니다.")

    new_articles = filter_duplicates(all_articles)
    logger.info(f"  신규 기사: {len(new_articles)}건 (중복 {len(all_articles) - len(new_articles)}건 제외)")

    if not new_articles:
        raise RuntimeError("모든 기사가 중복입니다. 새로운 기사가 없습니다.")

    logger.info(f"[STEP 2] 스코어링 (상위 {TOP_N}개 선정)")
    articles_to_evaluate = new_articles[:30]
    top_articles = evaluate_articles(articles_to_evaluate, top_n=TOP_N)
    logger.info(f"  선정된 기사: {len(top_articles)}건")

    for i, a in enumerate(top_articles, 1):
        logger.info(f"  {i}. [{a.get('score', 0)}점] {a.get('title', '')[:50]}")

    return top_articles


def step_auto_approve(articles: List[Dict], logger: logging.Logger):
    """자동 승인: DB 저장 + 큐 등록 (텔레그램 승인 생략)"""
    logger.info("[STEP 3] 자동 승인 처리")

    save_articles(articles)

    for article in articles:
        article_id = article["id"]
        ensure_article_exists(article_id, {
            "url": article.get("url", ""),
            "title": article.get("title", ""),
            "source": article.get("source", ""),
            "category": article.get("evaluated_category", article.get("category", "")),
        })
        update_article_approval(article_id, {
            "score": article.get("score", 0),
            "reason": article.get("reason", "자동 파이프라인 선정"),
            "keywords": article.get("keywords", []),
            "evaluated_category": article.get("evaluated_category", ""),
        })
        queue_manager.add_to_queue(article, 'website')
        logger.info(f"  승인: {article.get('title', '')[:40]}")


def step_publish_article(article_result: Dict, article_id: str, logger: logging.Logger) -> Optional[Dict]:
    """WordPress 업로드 (draft)"""
    title = article_result.get("article_data", {}).get("title", "")
    logger.info(f"  [발행] {title[:40]}")

    wp_result = publish_to_wordpress(article_result)

    if wp_result and wp_result.get("success"):
        update_article_published(article_id)
        logger.info("  [발행 완료] WordPress draft 업로드 성공")
        return wp_result
    else:
        error = wp_result.get("error", "Unknown") if wp_result else "No response"
        logger.warning(f"  [발행 실패] {error}")
        return wp_result


def step_x_post(article_result: Dict, wp_result: Optional[Dict], article_id: str, logger: logging.Logger) -> Optional[Dict]:
    """X 포스팅 — Claude가 작성한 초안이 DB에 있을 때만 게시"""
    x_text = get_x_draft(article_id)

    if not x_text:
        logger.info("  [X] Claude 작성 초안 없음, X 포스팅 건너뜀")
        return None

    x_result = post_to_x(x_text)

    if x_result.get("success"):
        from . import db as db_mod
        db_mod.update_article_x_posted(article_id, x_result["tweet_id"])
        logger.info(f"  [X 완료] Tweet ID: {x_result['tweet_id']}")
    else:
        logger.warning(f"  [X 실패] {x_result.get('error', 'Unknown')}")

    return x_result


def step_complete_article(article_id: str, logger: logging.Logger):
    """기사 완료 처리"""
    mark_article_completed(article_id)
    queue_manager.mark_completed(article_id, 'website')
    logger.info(f"  [완료] {article_id[:12]}")


# ── 유틸리티 ──────────────────────────────────────────

def _load_article_result_from_files(md_path: str, json_path: str) -> Optional[Dict]:
    """MD + JSON 파일에서 publish_to_wordpress()가 기대하는 article_result 딕셔너리를 재구성

    지원하는 MD 포맷:
      A) # 제목 → > 리드 → 본문
      B) > 리드 → 본문 (제목 없음)
      C) > 리드 → # 제목 → 본문
      D) # 제목 → ## 리드 → - 불릿 → --- → 본문
    """
    md_full = PROJECT_ROOT / md_path
    json_full = PROJECT_ROOT / json_path

    if not md_full.exists():
        return None

    md_content = md_full.read_text(encoding="utf-8")
    lines = md_content.splitlines()

    # 1차 스캔: 제목(H1)과 리드(> 블록 또는 ## 리드 불릿) 위치 파악
    title = ""
    lead_parts = []
    body_start_idx = 0
    in_lead_section = False  # ## 리드 섹션 내부 여부

    i = 0
    while i < len(lines):
        stripped = lines[i].strip()

        # H1 제목 (## 가 아닌 # 만)
        if not title and stripped.startswith("# ") and not stripped.startswith("## "):
            title = stripped.lstrip("# ").strip()
            i += 1
            continue

        # > 블록 인용 (리드)
        if stripped.startswith("> "):
            lead_parts.append(stripped.lstrip("> ").strip())
            i += 1
            continue

        # ## 리드 섹션 시작
        if stripped == "## 리드" or stripped.startswith("## 리드"):
            in_lead_section = True
            i += 1
            continue

        # ## 리드 섹션 내부의 불릿 포인트
        if in_lead_section and stripped.startswith("- "):
            lead_parts.append(stripped.lstrip("- ").strip())
            i += 1
            continue

        # 구분선 --- 또는 새 ## 섹션 → 헤더 영역 종료
        if stripped == "---":
            i += 1
            # 리드 섹션 종료
            in_lead_section = False
            break

        if stripped.startswith("## ") and not in_lead_section and (title or lead_parts):
            # 첫 본문 섹션 시작 → 헤더 영역 종료
            break

        # 빈 줄은 건너뜀 (헤더 영역 내)
        if not stripped:
            i += 1
            continue

        # 헤더 영역이 아닌 일반 텍스트 → 본문 시작
        if title or lead_parts:
            break

        i += 1

    body_start_idx = i
    lead = " ".join(lead_parts).strip()
    body = "\n".join(lines[body_start_idx:]).strip()

    # JSON 메타데이터 로드
    metadata = {}
    if json_full.exists():
        try:
            metadata = json.loads(json_full.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass

    return {
        "article_data": {
            "title": title,
            "lead": lead,
            "body": body,
        },
        "metadata": {
            "title": title,
            "category": metadata.get("category", "소프트웨어"),
            "tags": metadata.get("tags", []),
            "related_keywords": metadata.get("related_keywords", []),
            "excerpt": metadata.get("excerpt", metadata.get("요약", "")),
        },
    }


def _send_error_telegram(message: str, logger: logging.Logger):
    """에러 발생 시 텔레그램 알림"""
    try:
        import asyncio
        from telegram import Bot
        bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = os.getenv("TELEGRAM_CHAT_ID")
        if bot_token and chat_id:
            async def _send():
                bot = Bot(token=bot_token)
                await bot.send_message(
                    chat_id=chat_id,
                    text=f"🚨 *일일 파이프라인 오류*\n\n{message}",
                    parse_mode="Markdown",
                )
            asyncio.run(_send())
    except Exception as e:
        logger.error(f"에러 텔레그램 발송 실패: {e}")


# ── Phase 실행 함수 ──────────────────────────────────

def run_collect(notify: bool = False):
    """Phase 1: RSS 수집 + 스코어링 + 승인(자동) 또는 텔레그램 알림"""
    logger = setup_logging()
    start_time = datetime.now()
    logger.info("=" * 60)
    logger.info(f"[Phase 1] 수집 시작: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"  모드: {'텔레그램 알림' if notify else '자동 승인'}")
    logger.info("=" * 60)

    try:
        top_articles = step_collect_and_score(logger)
    except Exception as e:
        logger.error(f"RSS 수집/스코어링 실패: {e}")
        _send_error_telegram(f"파이프라인 수집 단계 실패: {e}", logger)
        sys.exit(1)

    if notify:
        # 수동 모드: 텔레그램 알림 발송, 사용자가 수동 승인
        logger.info("[Phase 1-B] 텔레그램 알림 발송")
        try:
            import asyncio
            from .telegram_bot import send_news_alert
            save_articles(top_articles)
            # 스코어링 메타데이터도 DB에 저장 (텔레그램 승인 시 DB fallback에 필요)
            for article in top_articles:
                article_id = article["id"]
                ensure_article_exists(article_id, {
                    "url": article.get("url", ""),
                    "title": article.get("title", ""),
                    "source": article.get("source", ""),
                    "category": article.get("evaluated_category", article.get("category", "")),
                    "summary": article.get("summary", ""),
                })
            asyncio.run(send_news_alert(top_articles))
            logger.info(f"  텔레그램 알림 발송 완료 ({len(top_articles)}건)")
        except Exception as e:
            logger.error(f"텔레그램 알림 발송 실패: {e}")
            _send_error_telegram(f"텔레그램 알림 발송 실패: {e}", logger)
            sys.exit(1)
    else:
        # 자동 모드: DB 저장 + 자동 승인 + 큐 등록
        try:
            step_auto_approve(top_articles, logger)
        except Exception as e:
            logger.error(f"자동 승인 실패: {e}")
            _send_error_telegram(f"자동 승인 실패: {e}", logger)
            sys.exit(1)

    elapsed = datetime.now() - start_time
    logger.info(f"[Phase 1] 완료 (소요: {elapsed})")
    logger.info(f"  승인된 기사 {len(top_articles)}건")

    # stdout에 승인된 기사 목록 출력 (Claude Code가 파싱 가능)
    for a in top_articles:
        print(f"APPROVED: {a.get('id', '')} | {a.get('title', '')[:60]}")


def run_publish_all():
    """Phase 3: written 상태 기사 일괄 배포 (WordPress + X + 완료 처리)"""
    logger = setup_logging()
    start_time = datetime.now()
    logger.info("=" * 60)
    logger.info(f"[Phase 3] 일괄 배포 시작: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 60)

    # DB에서 written 상태 기사 조회
    written_articles = get_all_articles(status="written", limit=20)

    if not written_articles:
        logger.info("  배포할 기사가 없습니다 (written 상태 0건)")
        return

    logger.info(f"  배포 대상: {len(written_articles)}건")

    results = []

    for i, article_row in enumerate(written_articles):
        article_id = article_row["id"]
        title = article_row.get("title", "")[:50]
        result_entry = {"title": title, "article_id": article_id, "status": "success", "error": None}

        logger.info(f"\n{'─' * 50}")
        logger.info(f"기사 {i + 1}/{len(written_articles)}: {title}")
        logger.info(f"{'─' * 50}")

        try:
            # DB에서 상세 정보 조회
            full_article = get_article_full(article_id)
            if not full_article:
                raise RuntimeError(f"DB에서 기사를 찾을 수 없음: {article_id}")

            md_path = full_article.get("md_path", "")
            json_path = full_article.get("json_path", "")

            if not md_path:
                raise RuntimeError(f"MD 파일 경로 없음: {article_id}")

            # MD/JSON 파일에서 article_result 재구성
            article_result = _load_article_result_from_files(md_path, json_path or "")
            if not article_result:
                raise RuntimeError(f"MD 파일 로드 실패: {md_path}")

            # MD에 H1 제목이 없으면 DB 제목으로 fallback
            db_title = full_article.get("title", "")
            if not article_result["article_data"]["title"] and db_title:
                article_result["article_data"]["title"] = db_title
                article_result["metadata"]["title"] = db_title

            # WordPress 업로드
            wp_result = step_publish_article(article_result, article_id, logger)

            # X 포스팅
            try:
                step_x_post(article_result, wp_result, article_id, logger)
            except Exception as xe:
                logger.warning(f"  X 포스팅 실패 (무시): {xe}")

            # 완료 처리
            step_complete_article(article_id, logger)

        except Exception as e:
            result_entry["status"] = "failed"
            result_entry["error"] = str(e)
            logger.error(f"  기사 배포 실패: {e}")

        results.append(result_entry)

    # 텔레그램 요약 발송
    end_time = datetime.now()
    logger.info(f"\n{'=' * 60}")
    logger.info(f"[Phase 3] 완료: {end_time.strftime('%H:%M:%S')}")
    logger.info(f"소요시간: {end_time - start_time}")

    success_count = sum(1 for r in results if r["status"] == "success")
    fail_count = sum(1 for r in results if r["status"] == "failed")
    logger.info(f"결과: 성공 {success_count}건, 실패 {fail_count}건")

    try:
        import asyncio
        from .telegram_bot import send_daily_summary
        asyncio.run(send_daily_summary(results, start_time, end_time))
        logger.info("텔레그램 요약 발송 완료")
    except Exception as e:
        logger.error(f"텔레그램 요약 발송 실패: {e}")


# ── CLI 진입점 ────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="뉴스 파이프라인 (3단계 분리 실행)")
    parser.add_argument("--collect", action="store_true", help="Phase 1: RSS 수집 + 스코어링 + 승인")
    parser.add_argument("--notify", action="store_true", help="--collect와 함께 사용: 자동 승인 대신 텔레그램 알림 발송")
    parser.add_argument("--publish-all", action="store_true", help="Phase 3: written 상태 기사 일괄 배포")

    args = parser.parse_args()

    if args.collect:
        run_collect(notify=args.notify)
    elif args.publish_all:
        run_publish_all()
    else:
        parser.print_help()
        print("\n사용 예시:")
        print("  python3 -m news_curator.daily_pipeline --collect          # 자동 승인")
        print("  python3 -m news_curator.daily_pipeline --collect --notify # 텔레그램 알림")
        print("  python3 -m news_curator.daily_pipeline --publish-all      # 일괄 배포")
        sys.exit(1)


if __name__ == "__main__":
    main()
