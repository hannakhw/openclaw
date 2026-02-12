"""python -m news_curator 로 실행"""

import argparse
from .curator import run_with_notification
from .telegram_bot import run_bot


def main():
    parser = argparse.ArgumentParser(description="뉴스 큐레이션 시스템")
    parser.add_argument(
        "command",
        choices=["curate", "bot", "test"],
        help="실행할 명령 (curate: 뉴스 수집, bot: 텔레그램 봇 실행, test: 테스트)"
    )
    parser.add_argument("--hours", type=int, default=24, help="최근 N시간 뉴스 (기본: 24)")
    parser.add_argument("--top", type=int, default=10, help="상위 N개 선정 (기본: 10)")

    args = parser.parse_args()

    if args.command == "curate":
        run_with_notification(hours=args.hours, top_n=args.top)

    elif args.command == "bot":
        print("텔레그램 봇을 시작합니다...")
        print("Ctrl+C로 종료")
        run_bot()

    elif args.command == "test":
        print("테스트 모드...")
        from .rss_parser import fetch_all_feeds
        articles = fetch_all_feeds(hours=24)
        print(f"수집된 기사: {len(articles)}건")
        for a in articles[:3]:
            print(f"  - {a['source']}: {a['title'][:50]}...")


if __name__ == "__main__":
    main()
