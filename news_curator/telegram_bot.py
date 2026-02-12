"""텔레그램 봇 모듈 - 알림 및 승인 처리"""

import os
import asyncio
from datetime import datetime
from typing import List, Dict
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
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

load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# 임시 저장소: 현재 표시된 기사 목록
current_articles = {}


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

        # 점수별 이모지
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

    # 개별 승인 버튼 (2열로 배치)
    row = []
    for i, article in enumerate(articles, 1):
        row.append(InlineKeyboardButton(f"{i}️⃣ 승인", callback_data=f"approve_{article['id']}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    # 전체 승인/패스 버튼
    buttons.append([
        InlineKeyboardButton("📋 전체 승인", callback_data="approve_all"),
        InlineKeyboardButton("🗑 전체 패스", callback_data="reject_all")
    ])

    return InlineKeyboardMarkup(buttons)


async def send_news_alert(articles: List[Dict]):
    """뉴스 알림 발송"""
    global current_articles

    if not articles:
        print("[INFO] No articles to send")
        return

    # 현재 기사 목록 저장
    current_articles = {a['id']: a for a in articles}

    app = Application.builder().token(BOT_TOKEN).build()

    message = format_article_message(articles)
    keyboard = create_keyboard(articles)

    async with app:
        await app.bot.send_message(
            chat_id=CHAT_ID,
            text=message,
            parse_mode='Markdown',
            reply_markup=keyboard
        )

    print(f"[INFO] Sent alert with {len(articles)} articles")


# === 봇 명령어 핸들러 ===

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """시작 명령어"""
    await update.message.reply_text(
        "🤖 뉴스 큐레이션 봇입니다.\n\n"
        "명령어:\n"
        "/queue - 승인 대기열 확인\n"
        "/clear - 대기열 비우기\n"
        "/run - 기사 작성 실행\n"
        "/status - 상태 확인"
    )


async def cmd_queue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """대기열 확인"""
    pending = queue_manager.get_pending()

    if not pending:
        await update.message.reply_text("📭 승인 대기열이 비어있습니다.")
        return

    lines = ["📋 *승인 대기열*", ""]
    for i, article in enumerate(pending, 1):
        lines.append(f"{i}. [{article.get('score', 0)}점] {article.get('title', '')[:40]}...")
        lines.append(f"   🔗 {article.get('url', '')[:50]}...")
        lines.append("")

    lines.append(f"총 {len(pending)}건 대기 중")
    lines.append("/run 으로 기사 작성 시작")

    await update.message.reply_text("\n".join(lines), parse_mode='Markdown')


async def cmd_clear(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """대기열 비우기"""
    queue_manager.clear_pending()
    await update.message.reply_text("🗑 대기열을 비웠습니다.")


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """상태 확인"""
    status = queue_manager.get_queue_status()
    await update.message.reply_text(
        f"📊 *큐 상태*\n\n"
        f"대기: {status['pending_count']}건\n"
        f"처리중: {status['processing_count']}건\n"
        f"완료: {status['completed_count']}건",
        parse_mode='Markdown'
    )


async def cmd_run(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """기사 작성 실행 안내"""
    pending = queue_manager.get_pending()

    if not pending:
        await update.message.reply_text("📭 대기열이 비어있습니다.")
        return

    next_article = pending[0]
    await update.message.reply_text(
        f"📝 다음 기사를 작성합니다:\n\n"
        f"*{next_article.get('title', '')}*\n"
        f"🔗 {next_article.get('url', '')}\n\n"
        f"Claude Code에서 다음 명령을 실행하세요:\n"
        f"`python -m news_curator.run_pipeline`",
        parse_mode='Markdown'
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """인라인 버튼 콜백 처리"""
    global current_articles

    query = update.callback_query
    await query.answer()

    data = query.data

    if data == "approve_all":
        # 전체 승인
        count = 0
        for article_id, article in current_articles.items():
            if queue_manager.add_to_pending(article):
                count += 1

        await query.edit_message_text(
            f"✅ {count}건 전체 승인됨\n/queue 로 확인하세요"
        )

    elif data == "reject_all":
        # 전체 패스
        current_articles.clear()
        await query.edit_message_text("🗑 전체 패스됨")

    elif data.startswith("approve_"):
        # 개별 승인
        article_id = data.replace("approve_", "")
        if article_id in current_articles:
            article = current_articles[article_id]
            if queue_manager.add_to_pending(article):
                await query.edit_message_text(
                    f"✅ 승인됨: {article.get('title', '')[:30]}...\n"
                    f"/queue 로 확인하세요"
                )
            else:
                await query.edit_message_text("⚠️ 이미 대기열에 있습니다.")
        else:
            await query.edit_message_text("⚠️ 기사를 찾을 수 없습니다.")


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """텍스트 메시지 처리 (번호 입력)"""
    global current_articles

    text = update.message.text.strip()

    # 숫자 또는 쉼표로 구분된 숫자인지 확인
    try:
        numbers = [int(n.strip()) for n in text.replace(" ", ",").split(",") if n.strip()]
    except ValueError:
        return  # 숫자가 아니면 무시

    if not numbers or not current_articles:
        return

    articles_list = list(current_articles.values())
    approved = []

    for num in numbers:
        if 1 <= num <= len(articles_list):
            article = articles_list[num - 1]
            if queue_manager.add_to_pending(article):
                approved.append(article.get('title', '')[:30])

    if approved:
        await update.message.reply_text(
            f"✅ {len(approved)}건 승인됨:\n" +
            "\n".join(f"- {t}..." for t in approved) +
            "\n\n/queue 로 확인하세요"
        )


def run_bot():
    """봇 실행 (polling 모드)"""
    app = Application.builder().token(BOT_TOKEN).build()

    # 핸들러 등록
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("queue", cmd_queue))
    app.add_handler(CommandHandler("clear", cmd_clear))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("run", cmd_run))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("[INFO] Bot started. Press Ctrl+C to stop.")
    app.run_polling()


if __name__ == "__main__":
    run_bot()
