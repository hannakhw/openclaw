"""텔레그램 봇 모듈 - 알림 및 승인 처리 (DB 기반 통합 큐)"""

import os
import json
import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Dict
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, Bot
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters
)
from dotenv import load_dotenv

from . import queue_manager
from . import db

load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

PROJECT_ROOT = Path(__file__).parent.parent
LOGS_DIR = PROJECT_ROOT / "logs"

# ── 로깅 설정 ──────────────────────────────────────

def setup_bot_logging() -> logging.Logger:
    """봇 전용 로거"""
    LOGS_DIR.mkdir(exist_ok=True)
    logger = logging.getLogger("telegram_bot")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        fmt = logging.Formatter("[%(asctime)s] %(levelname)s %(message)s", datefmt="%H:%M:%S")

        fh = logging.FileHandler(LOGS_DIR / "telegram_bot.log", encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)

        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        logger.addHandler(sh)
    return logger

logger = setup_bot_logging()


# ── 메시지 포맷 ──────────────────────────────────────

def format_article_message(articles: List[Dict]) -> str:
    """기사 목록을 텔레그램 메시지로 포맷"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = [
        f"📰 *테크 뉴스 브리핑*",
        f"🕐 {now}",
        "",
        "━" * 20,
        ""
    ]

    for i, article in enumerate(articles, 1):
        score = article.get('score', 0)
        if score >= 8:
            emoji = "🔴"
        elif score >= 6:
            emoji = "🟠"
        else:
            emoji = "🟡"

        lines.append(f"{i}️⃣ {emoji} *[{score}점]* {article.get('title', '')[:50]}")
        lines.append(f"   📌 {article.get('evaluated_category', article.get('category', ''))} | {article.get('source', '')}")

        keywords = article.get('keywords', [])[:3]
        if keywords:
            lines.append(f"   🔑 {', '.join(keywords)}")

        lines.append("")

    lines.append("━" * 20)
    lines.append("")
    lines.append("✅ 승인할 번호를 입력하세요 (예: 1,2,3)")
    lines.append("또는 아래 버튼을 사용하세요")

    return "\n".join(lines)


def create_keyboard(articles: List[Dict]) -> InlineKeyboardMarkup:
    """인라인 키보드 생성"""
    buttons = []

    row = []
    for i, article in enumerate(articles, 1):
        row.append(InlineKeyboardButton(f"{i}️⃣ 승인", callback_data=f"approve_{article['id']}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    buttons.append([
        InlineKeyboardButton("📋 전체 승인", callback_data="approve_all"),
        InlineKeyboardButton("🗑 전체 패스", callback_data="reject_all")
    ])

    return InlineKeyboardMarkup(buttons)


def format_xfast_message(articles: List[Dict]) -> str:
    """X-fast 기사 목록을 텔레그램 메시지로 포맷"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = [
        f"⚡ *X\\-fast 뉴스*",
        f"🕐 {now}",
        "",
        "━" * 20,
        ""
    ]

    for i, article in enumerate(articles, 1):
        score = article.get('score', 0)
        if score >= 8:
            emoji = "🔴"
        elif score >= 6:
            emoji = "🟠"
        else:
            emoji = "🟡"

        lines.append(f"{i}️⃣ {emoji} *[{score}점]* {article.get('title', '')[:50]}")
        lines.append(f"   📌 {article.get('evaluated_category', article.get('category', ''))} | {article.get('source', '')}")

        keywords = article.get('keywords', [])[:3]
        if keywords:
            lines.append(f"   🔑 {', '.join(keywords)}")

        lines.append("")

    lines.append("━" * 20)
    lines.append("")
    lines.append("✅ 승인할 번호를 입력하세요 (예: 1,2,3)")
    lines.append("또는 아래 버튼을 사용하세요")

    return "\n".join(lines)


def create_xfast_keyboard(articles: List[Dict]) -> InlineKeyboardMarkup:
    """X-fast 인라인 키보드 생성"""
    buttons = []

    row = []
    for i, article in enumerate(articles, 1):
        row.append(InlineKeyboardButton(f"{i}️⃣ 승인", callback_data=f"xf_approve_{article['id']}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    buttons.append([
        InlineKeyboardButton("📋 전체 승인", callback_data="xf_approve_all"),
        InlineKeyboardButton("🗑 전체 패스", callback_data="xf_reject_all")
    ])

    return InlineKeyboardMarkup(buttons)


# ── 독립 알림 함수 (CLI에서도 호출 가능) ─────────────────

async def send_news_alert(articles: List[Dict]):
    """뉴스 알림 발송 — bot_data 없이 telegram.Bot 인스턴스 직접 사용"""
    if not articles:
        logger.info("No articles to send")
        return

    bot = Bot(token=BOT_TOKEN)

    message = format_article_message(articles)
    keyboard = create_keyboard(articles)

    async with bot:
        await bot.send_message(
            chat_id=CHAT_ID,
            text=message,
            parse_mode='Markdown',
            reply_markup=keyboard
        )

    logger.info(f"Sent alert with {len(articles)} articles")


async def send_xfast_alert(articles: List[Dict]):
    """X-fast 뉴스 알림 발송 — telegram.Bot 인스턴스 직접 사용"""
    if not articles:
        logger.info("No X-fast articles to send")
        return

    bot = Bot(token=BOT_TOKEN)

    message = format_xfast_message(articles)
    keyboard = create_xfast_keyboard(articles)

    async with bot:
        await bot.send_message(
            chat_id=CHAT_ID,
            text=message,
            parse_mode='Markdown',
            reply_markup=keyboard
        )

    logger.info(f"Sent X-fast alert with {len(articles)} articles")


async def send_daily_summary(results: List[Dict], start_time: datetime, end_time: datetime):
    """일일 파이프라인 실행 결과 요약 텔레그램 발송"""
    if not BOT_TOKEN or not CHAT_ID:
        logger.warning("텔레그램 토큰/채팅ID 미설정, 요약 발송 건너뜀")
        return

    duration = end_time - start_time
    minutes = int(duration.total_seconds() // 60)
    seconds = int(duration.total_seconds() % 60)

    success = [r for r in results if r["status"] == "success"]
    failed = [r for r in results if r["status"] == "failed"]

    lines = [
        "📊 *일일 파이프라인 실행 완료*",
        f"🕐 {start_time.strftime('%Y-%m-%d %H:%M')} → {end_time.strftime('%H:%M')} ({minutes}분 {seconds}초)",
        "",
        f"✅ 성공: {len(success)}건  |  ❌ 실패: {len(failed)}건",
        "",
        "━" * 20,
    ]

    if success:
        lines.append("")
        lines.append("*성공 기사:*")
        for r in success:
            lines.append(f"  • {r['title']}")

    if failed:
        lines.append("")
        lines.append("*실패 기사:*")
        for r in failed:
            error_msg = (r.get("error") or "알 수 없는 오류")[:60]
            lines.append(f"  • {r['title']}")
            lines.append(f"    ⚠️ {error_msg}")

    lines.append("")
    lines.append("━" * 20)

    if not results:
        lines.append("처리된 기사가 없습니다.")

    message = "\n".join(lines)

    bot = Bot(token=BOT_TOKEN)
    async with bot:
        await bot.send_message(
            chat_id=CHAT_ID,
            text=message,
            parse_mode="Markdown",
        )


# === 봇 명령어 핸들러 ===

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """시작 명령어"""
    await update.message.reply_text(
        "🤖 뉴스 큐레이션 봇입니다.\n\n"
        "명령어:\n"
        "/queue - 승인 대기열 확인\n"
        "/clear - 대기열 비우기\n"
        "/run - 기사 작성 실행\n"
        "/status - 통합 상태 확인\n"
        "/promote <xfast_id> - X-fast 기사를 웹사이트로 승격"
    )


async def cmd_queue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """대기열 확인"""
    pending = queue_manager.get_pending('website')

    if not pending:
        await update.message.reply_text("📭 승인 대기열이 비어있습니다.")
        return

    lines = ["📋 *승인 대기열*", ""]
    for i, article in enumerate(pending, 1):
        lines.append(f"{i}. [{article.get('approval_score') or article.get('importance_score', 0)}점] {article.get('title', '')[:40]}...")
        lines.append("")

    lines.append(f"총 {len(pending)}건 대기 중")
    lines.append("/run 으로 기사 작성 시작")

    await update.message.reply_text("\n".join(lines), parse_mode='Markdown')


async def cmd_clear(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """대기열 비우기"""
    queue_manager.clear_pending('website')
    await update.message.reply_text("🗑 대기열을 비웠습니다.")


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """통합 상태 확인"""
    status = queue_manager.get_queue_status()
    ws = status.get('website', {})
    xf = status.get('xfast', {})

    await update.message.reply_text(
        f"📊 *통합 큐 상태*\n\n"
        f"*웹사이트 파이프라인:*\n"
        f"  대기: {ws.get('approved', 0)}건\n"
        f"  처리중: {ws.get('processing', 0)}건\n"
        f"  작성완료: {ws.get('written', 0)}건\n"
        f"  발행: {ws.get('published', 0)}건\n"
        f"  완료: {ws.get('completed', 0)}건\n\n"
        f"*X\\-fast 파이프라인:*\n"
        f"  대기: {xf.get('approved', 0)}건\n"
        f"  처리중: {xf.get('processing', 0)}건\n"
        f"  초안: {xf.get('drafted', 0)}건\n"
        f"  게시완료: {xf.get('posted', 0)}건",
        parse_mode='Markdown'
    )


async def cmd_run(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """기사 작성 실행 안내"""
    pending = queue_manager.get_pending('website')

    if not pending:
        await update.message.reply_text("📭 대기열이 비어있습니다.")
        return

    next_article = pending[0]
    await update.message.reply_text(
        f"📝 다음 기사를 작성합니다:\n\n"
        f"*{next_article.get('title', '')}*\n\n"
        f"Claude Code에서 다음 명령을 실행하세요:\n"
        f"`python3 -m news_curator.run_pipeline --next`",
        parse_mode='Markdown'
    )


async def cmd_promote(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/promote <xfast_id> — X-fast 기사를 웹사이트 파이프라인으로 승격"""
    if not context.args:
        await update.message.reply_text("사용법: /promote <xfast_id>")
        return

    xfast_id = context.args[0]
    new_id = queue_manager.promote_xfast_to_website(xfast_id)

    if new_id:
        await update.message.reply_text(
            f"✅ 웹사이트 파이프라인으로 승격됨\n"
            f"   새 ID: {new_id}\n"
            f"   `python3 -m news_curator.run_pipeline --next`",
            parse_mode='Markdown'
        )
    else:
        await update.message.reply_text(f"❌ X-fast ID '{xfast_id}'를 찾을 수 없습니다.")


# === 유틸: 인라인 키보드에서 article ID 추출 ===

def _extract_ids_from_keyboard(message, prefix: str = 'approve_') -> List[str]:
    """메시지의 인라인 키보드 버튼에서 article ID 목록 추출"""
    if not message or not message.reply_markup:
        return []
    ids = []
    for row in message.reply_markup.inline_keyboard:
        for button in row:
            cb = button.callback_data or ''
            if cb.startswith(prefix) and cb != f"{prefix}all":
                ids.append(cb[len(prefix):])
    return ids


def _approve_via_db(article_id: str, pipeline: str = 'website') -> bool:
    """DB에서 기사를 조회하여 승인 처리 (bot_data 불필요)"""
    if pipeline == 'website':
        article = db.get_article_full(article_id)
    else:
        article = db.xfast_get_article(article_id)

    if not article:
        return False

    article = dict(article)
    # DB 컬럼명 → add_to_queue가 기대하는 필드명 매핑
    if 'approval_score' in article and 'score' not in article:
        article['score'] = article['approval_score']
    if 'approval_keywords' in article and 'keywords' not in article:
        article['keywords'] = article['approval_keywords']
    if 'approval_reason' in article and 'reason' not in article:
        article['reason'] = article['approval_reason']

    return queue_manager.add_to_queue(article, pipeline)


# === 콜백 핸들러 (키보드 버튼 + DB 기반, bot_data 불필요) ===

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """인라인 버튼 콜백 처리"""
    query = update.callback_query

    try:
        await query.answer()
    except Exception:
        pass

    data = query.data

    # X-fast 콜백 처리
    if data.startswith("xf_"):
        if data == "xf_approve_all":
            article_ids = _extract_ids_from_keyboard(query.message, 'xf_approve_')
            count = sum(1 for aid in article_ids if _approve_via_db(aid, 'xfast'))
            logger.info(f"X-fast 전체 승인: {count}건")
            await query.edit_message_text(f"⚡ X-fast {count}건 전체 승인됨")
            return

        elif data == "xf_reject_all":
            await query.edit_message_text("🗑 X-fast 전체 패스됨")
            return

        elif data.startswith("xf_approve_"):
            article_id = data[len("xf_approve_"):]
            if _approve_via_db(article_id, 'xfast'):
                article = db.xfast_get_article(article_id)
                title = article.get('title', '')[:30] if article else article_id[:12]
                logger.info(f"X-fast 개별 승인: {title}")
                await query.edit_message_text(f"⚡ X-fast 승인됨: {title}...")
            else:
                await query.edit_message_text("⚠️ 이미 대기열에 있거나 기사를 찾을 수 없습니다.")
            return

    # 웹사이트 파이프라인 콜백
    if data == "approve_all":
        article_ids = _extract_ids_from_keyboard(query.message, 'approve_')
        count = sum(1 for aid in article_ids if _approve_via_db(aid, 'website'))
        logger.info(f"전체 승인: {count}건")
        await query.edit_message_text(
            f"✅ {count}건 전체 승인됨\n/queue 로 확인하세요"
        )

    elif data == "reject_all":
        await query.edit_message_text("🗑 전체 패스됨")

    elif data.startswith("approve_"):
        article_id = data[len("approve_"):]
        if _approve_via_db(article_id, 'website'):
            article = db.get_article_full(article_id)
            title = article.get('title', '')[:30] if article else article_id[:12]
            logger.info(f"개별 승인: {title}")
            await query.edit_message_text(
                f"✅ 승인됨: {title}...\n/queue 로 확인하세요"
            )
        else:
            await query.edit_message_text("⚠️ 이미 대기열에 있거나 기사를 찾을 수 없습니다.")


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """텍스트 메시지 처리 (번호 입력) — DB에서 collected 상태 기사 기준"""
    text = update.message.text.strip()

    try:
        numbers = [int(n.strip()) for n in text.replace(" ", ",").split(",") if n.strip()]
    except ValueError:
        return

    if not numbers:
        return

    # 최근 collected 상태 기사 목록 (번호 매핑용)
    collected = db.get_all_articles(status='collected', limit=20)
    if not collected:
        return

    approved = []
    for num in numbers:
        if 1 <= num <= len(collected):
            article = collected[num - 1]
            article_id = article['id']
            if _approve_via_db(article_id, 'website'):
                approved.append(article.get('title', '')[:30])

    if approved:
        await update.message.reply_text(
            f"✅ {len(approved)}건 승인됨:\n" +
            "\n".join(f"- {t}..." for t in approved) +
            "\n\n/queue 로 확인하세요"
        )


# === 봇 시작 시 기사 목록 로드 (post_init) ===

async def post_init(application: Application):
    """봇 시작 후 초기화"""
    logger.info("Bot initialized (DB-based approval, no bot_data needed)")


def run_bot():
    """봇 실행 (polling 모드)"""
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()

    # 핸들러 등록
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("queue", cmd_queue))
    app.add_handler(CommandHandler("clear", cmd_clear))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("run", cmd_run))
    app.add_handler(CommandHandler("promote", cmd_promote))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("Bot started. Press Ctrl+C to stop.")
    app.run_polling()


if __name__ == "__main__":
    run_bot()
