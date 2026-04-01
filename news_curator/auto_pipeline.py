"""
자동 파이프라인 - RSS 수집 → 평가 → 기사 작성 → 발행 → X 포스트 → 텔레그램 알림
사람 개입 없이 전체 파이프라인을 자동 실행한다.

Usage:
    python3 -m news_curator.auto_pipeline [--top N] [--dry-run]
"""

import os
import re
import json
import asyncio
import argparse
import requests
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional
from dotenv import load_dotenv
from openai import OpenAI

from . import db, queue_manager
from .rss_parser import fetch_all_feeds
from .scorer import evaluate_articles
from .publish_agent import publish_to_wordpress
from .x_poster import save_x_draft, validate_x_post_length, post_to_x
from .telegram_bot import send_daily_summary

load_dotenv()

PROJECT_ROOT = Path(__file__).parent.parent
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

ARTICLE_SYSTEM_PROMPT = """당신은 한국 테크 전문 뉴스 기자입니다. 아래 가이드라인에 따라 기사를 작성하세요.

## 문체/톤
- 전문 테크 뉴스 보도 톤. 능동태 위주.
- 문장의 끝은 반드시 "-이다", "-하다"로 작성.
- 영문 약어는 한글로 (예: OpenAI → 오픈AI).
- 고유명사는 한글 먼저, 괄호에 영문 병기.
- 금액은 달러 표기 후 괄호 안에 환율 1,450원 기준 원화 환산.

## 기사 구조 (Markdown)
1. # 제목 (20~25자, 임팩트 있게)
2. > 리드 (핵심 3줄 요약, 들여쓰기 인용구)
3. 본문 최소 5단락 (각 300~400자 이상):
   - 도입 → 상세 분석 1, 2, 3 → 전망/시사점(한국 독자 관점)
4. 마크다운 Table로 핵심 요약표 삽입
5. 최소 5개 수치(데이터)와 관계자 인용구를 포함

## 출력 형식
기사 본문만 마크다운으로 출력. 다른 설명 불필요."""

X_POST_SYSTEM_PROMPT = """테크 저널리스트의 X(트위터) 포스트를 작성하세요.

규칙:
- 최대 155자 (URL과 줄바꿈 제외)
- 핵심 수치 1개 이상 포함
- 인사이트 또는 시사점 1문장
- 해시태그 2~3개를 마지막에 배치
- 이모지 최대 1~2개, 절제해서 사용
- 간결체 ("-이다", "-하다")
- "자세히 보기" 등 CTA 금지

포스트 텍스트만 출력. 다른 설명 불필요."""

METADATA_SYSTEM_PROMPT = """기사 본문을 읽고 JSON 메타데이터를 생성하세요.
카테고리는 [하드웨어, 소프트웨어, 인공지능, 모빌리티, 엔터테인먼트, 바이오헬스, 에너지, 스타트업, R&D, 정책] 중 하나.

JSON만 출력:
{
  "related_keywords": ["키워드1", "키워드2"],
  "tags": ["태그1", "태그2"],
  "category": "인공지능",
  "excerpt": "3줄 이내 요약문"
}"""


def fetch_article_text(url: str) -> str:
    """URL에서 기사 텍스트 추출"""
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()

        # 간단한 HTML → 텍스트 변환
        from html.parser import HTMLParser

        class TextExtractor(HTMLParser):
            def __init__(self):
                super().__init__()
                self.texts = []
                self.skip = False

            def handle_starttag(self, tag, attrs):
                if tag in ('script', 'style', 'nav', 'header', 'footer'):
                    self.skip = True

            def handle_endtag(self, tag):
                if tag in ('script', 'style', 'nav', 'header', 'footer'):
                    self.skip = False

            def handle_data(self, data):
                if not self.skip:
                    text = data.strip()
                    if text:
                        self.texts.append(text)

        parser = TextExtractor()
        parser.feed(resp.text)
        full_text = '\n'.join(parser.texts)

        # 최대 4000자로 제한 (GPT 컨텍스트 절약)
        return full_text[:4000]

    except Exception as e:
        print(f"  [WARN] URL 텍스트 추출 실패: {e}")
        return ""


def generate_article(article_info: Dict, source_text: str) -> Optional[Dict]:
    """GPT-4o로 기사 생성"""
    title = article_info.get('title', '')
    source = article_info.get('source', '')
    summary = article_info.get('summary', '')
    keywords = article_info.get('keywords', [])

    user_prompt = f"""다음 뉴스를 바탕으로 한국어 테크 기사를 작성하세요.

제목: {title}
출처: {source}
요약: {summary}
키워드: {', '.join(keywords)}

원문 텍스트:
{source_text[:3000]}

위 내용을 바탕으로 한국 독자를 위한 심층 기사를 작성하세요."""

    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": ARTICLE_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.7,
            max_tokens=3000
        )
        article_md = response.choices[0].message.content.strip()

        # 메타데이터 생성
        meta_response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": METADATA_SYSTEM_PROMPT},
                {"role": "user", "content": article_md[:2000]}
            ],
            temperature=0.3,
            max_tokens=300
        )
        meta_text = meta_response.choices[0].message.content.strip()
        if meta_text.startswith("```"):
            meta_text = meta_text.split("```")[1]
            if meta_text.startswith("json"):
                meta_text = meta_text[4:]
        metadata = json.loads(meta_text)

        return {"md": article_md, "metadata": metadata}

    except Exception as e:
        print(f"  [ERROR] 기사 생성 실패: {e}")
        return None


def generate_x_post(article_md: str) -> str:
    """GPT-4o-mini로 X 포스트 생성"""
    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": X_POST_SYSTEM_PROMPT},
                {"role": "user", "content": f"다음 기사를 X 포스트로 작성하세요:\n\n{article_md[:2000]}"}
            ],
            temperature=0.7,
            max_tokens=200
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        print(f"  [WARN] X 포스트 생성 실패: {e}")
        return ""


def extract_title_from_md(md_content: str) -> str:
    """MD에서 제목 추출"""
    for line in md_content.split('\n'):
        if line.startswith('# '):
            return line[2:].strip()
    return ""


def sanitize_filename(title: str) -> str:
    """파일명 안전 변환"""
    # 특수문자 제거, 공백→하이픈
    clean = re.sub(r'[^\w가-힣\s-]', '', title)
    clean = re.sub(r'\s+', '-', clean.strip())
    return clean[:50]


def run_auto_pipeline(top_n: int = 5, dry_run: bool = False):
    """전체 자동 파이프라인 실행"""
    start_time = datetime.now()
    results = []
    today = datetime.now().strftime("%Y-%m-%d")

    print(f"\n{'='*60}")
    print(f"🤖 자동 파이프라인 시작 ({start_time.strftime('%Y-%m-%d %H:%M:%S')})")
    print(f"{'='*60}")

    # 1. RSS 수집
    print(f"\n[1/6] RSS 피드 수집 중...")
    articles = fetch_all_feeds(hours=12)
    print(f"  → {len(articles)}건 수집")

    if not articles:
        print("  ❌ 수집된 기사 없음. 종료.")
        return

    # 중복 제거
    new_articles = []
    for a in articles:
        existing = db.get_article_full(a['id'])
        if not existing or existing.get('status') == 'collected':
            new_articles.append(a)
    print(f"  → 중복 제외 {len(new_articles)}건")

    # 2. LLM 평가
    print(f"\n[2/6] 기사 평가 중 (GPT-4o-mini)...")
    top_articles = evaluate_articles(new_articles, top_n=top_n)
    print(f"  → 상위 {len(top_articles)}건 선정")

    for i, a in enumerate(top_articles, 1):
        print(f"    {i}. [{a['score']}점] {a['title'][:50]}")

    # 3. 대기열 등록 + DB 등록
    print(f"\n[3/6] 대기열 등록...")
    queue_manager.clear_pending('website')
    for a in top_articles:
        db.ensure_article_exists(a['id'], {
            'url': a['url'],
            'title': a['title'],
            'source': a['source'],
            'category': a.get('evaluated_category', a.get('category', '')),
            'summary': a.get('summary', ''),
            'published_at': a.get('published_at', ''),
            'collected_at': a.get('collected_at', ''),
            'status': 'collected',
        })
        queue_manager.add_to_queue(a, 'website')
    print(f"  → {len(top_articles)}건 등록")

    if dry_run:
        print("\n🏁 [DRY RUN] 여기서 종료. 기사 작성/발행은 건너뜀.")
        return

    # 4. 기사 작성 + 발행
    print(f"\n[4/6] 기사 작성 및 발행...")
    for i, article in enumerate(top_articles, 1):
        article_id = article['id']
        print(f"\n  --- [{i}/{len(top_articles)}] {article['title'][:40]}... ---")

        # 원문 수집
        print(f"  원문 수집 중...")
        source_text = fetch_article_text(article['url'])
        if not source_text:
            source_text = f"제목: {article['title']}\n요약: {article.get('summary', '')}"

        # GPT-4o로 기사 생성
        print(f"  기사 생성 중 (GPT-4o)...")
        result = generate_article(article, source_text)
        if not result:
            results.append({"title": article['title'], "article_id": article_id,
                            "status": "failed", "error": "기사 생성 실패"})
            continue

        article_md = result["md"]
        metadata = result["metadata"]

        # 파일 저장
        title_for_file = extract_title_from_md(article_md) or sanitize_filename(article['title'])
        filename = f"{today}-{sanitize_filename(title_for_file)}"
        md_path = PROJECT_ROOT / "articles" / f"{filename}.md"
        json_path = PROJECT_ROOT / "articles" / f"{filename}.json"

        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(article_md)
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
        print(f"  파일 저장: {md_path.name}")

        # DB 업데이트
        md_rel = str(md_path.relative_to(PROJECT_ROOT))
        json_rel = str(json_path.relative_to(PROJECT_ROOT))
        db.update_article_written(article_id, md_rel, json_rel)

        # WordPress 발행
        print(f"  WordPress 업로드 중...")
        wp_result = publish_to_wordpress({
            "article_data": {
                "title": extract_title_from_md(article_md),
                "lead": "",
                "body": article_md
            },
            "metadata": metadata
        })

        if wp_result and wp_result.get('success'):
            db.update_article_published(article_id)
            print(f"  ✅ 발행 완료 (draft)")
        else:
            print(f"  ❌ 발행 실패")
            results.append({"title": article['title'], "article_id": article_id,
                            "status": "failed", "error": "WordPress 업로드 실패"})
            continue

        # 5. X 포스트
        print(f"  X 포스트 생성 중...")
        x_text = generate_x_post(article_md)
        if x_text:
            is_valid, char_count = validate_x_post_length(x_text)
            if is_valid:
                save_x_draft(article_id, x_text)
                x_result = post_to_x(x_text)
                if x_result.get('success'):
                    db.update_article_x_posted(article_id, x_result['tweet_id'])
                    print(f"  ✅ X 게시 완료 (ID: {x_result['tweet_id']})")
                else:
                    print(f"  ⚠️ X 게시 실패: {x_result.get('error', '')[:50]}")
            else:
                print(f"  ⚠️ X 포스트 길이 초과 ({char_count}/280)")

        # 완료 처리
        db.mark_article_completed(article_id)
        queue_manager.mark_completed(article_id, 'website')

        results.append({"title": article['title'], "article_id": article_id, "status": "success", "error": None})
        print(f"  ✅ 완료!")

    # 6. 텔레그램 요약 발송
    end_time = datetime.now()
    print(f"\n[6/6] 텔레그램 요약 발송...")
    try:
        asyncio.run(send_daily_summary(results, start_time, end_time))
        print(f"  ✅ 텔레그램 발송 완료")
    except Exception as e:
        print(f"  ⚠️ 텔레그램 발송 실패: {e}")

    # 최종 리포트
    success = [r for r in results if r['status'] == 'success']
    failed = [r for r in results if r['status'] == 'failed']
    duration = end_time - start_time

    print(f"\n{'='*60}")
    print(f"🏁 파이프라인 완료 ({duration.total_seconds():.0f}초)")
    print(f"   성공: {len(success)}건 | 실패: {len(failed)}건")
    print(f"{'='*60}")


def main():
    parser = argparse.ArgumentParser(description="자동 뉴스 파이프라인")
    parser.add_argument("--top", type=int, default=5, help="상위 N개 기사 선정 (기본: 5)")
    parser.add_argument("--dry-run", action="store_true", help="수집·평가만 실행 (기사 작성 건너뜀)")
    args = parser.parse_args()

    run_auto_pipeline(top_n=args.top, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
