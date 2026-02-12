"""승인된 기사로 파이프라인 실행"""

import os
import sys
from pathlib import Path

# 프로젝트 루트 추가
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from news_curator import queue_manager


def run_next_article():
    """대기열의 다음 기사로 파이프라인 실행"""
    article = queue_manager.get_next_pending()

    if not article:
        print("📭 대기열이 비어있습니다.")
        return None

    print("=" * 50)
    print("📝 기사 작성 시작")
    print("=" * 50)
    print(f"제목: {article.get('title', '')}")
    print(f"URL: {article.get('url', '')}")
    print(f"출처: {article.get('source', '')}")
    print(f"카테고리: {article.get('evaluated_category', article.get('category', ''))}")
    print(f"중요도: {article.get('score', 0)}점")
    print(f"사유: {article.get('reason', '')}")
    print("=" * 50)

    # 여기서 기존 파이프라인 연결
    # 현재는 URL과 정보를 출력만 함
    # 실제로는 취재 에이전트 호출

    return article


def show_queue():
    """현재 대기열 표시"""
    pending = queue_manager.get_pending()

    if not pending:
        print("📭 대기열이 비어있습니다.")
        return

    print("\n📋 승인 대기열")
    print("-" * 50)

    for i, article in enumerate(pending, 1):
        print(f"{i}. [{article.get('score', 0)}점] {article.get('title', '')[:45]}...")
        print(f"   🔗 {article.get('url', '')}")
        print()

    print(f"총 {len(pending)}건 대기 중")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="뉴스 파이프라인 실행")
    parser.add_argument("--show", action="store_true", help="대기열 표시")
    parser.add_argument("--run", action="store_true", help="다음 기사 실행")
    parser.add_argument("--run-all", action="store_true", help="전체 기사 실행")

    args = parser.parse_args()

    if args.show:
        show_queue()
    elif args.run:
        article = run_next_article()
        if article:
            print("\n위 URL을 취재 에이전트에 전달하세요.")
    elif args.run_all:
        while True:
            article = run_next_article()
            if not article:
                break
            print("\n" + "-" * 50 + "\n")
    else:
        show_queue()
