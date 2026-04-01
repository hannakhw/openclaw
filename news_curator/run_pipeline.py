"""
파이프라인 CLI

사용법:
1. python -m news_curator.run_pipeline --next
   → 대기열에서 다음 기사 정보 출력 (Claude Code가 취재할 URL)

2. python -m news_curator.run_pipeline --publish <파일경로>
   → 작성된 기사를 WordPress에 업로드

3. python -m news_curator.run_pipeline --complete <article_id>
   → 기사 처리 완료 표시

4. python -m news_curator.run_pipeline --db
   → 기사 DB 목록 조회

5. python -m news_curator.run_pipeline --db --id <article_id>
   → 기사 DB 상세 조회

6. python -m news_curator.run_pipeline --migrate
   → 기존 데이터(articles/, research_log/) DB 마이그레이션

7. python -m news_curator.run_pipeline --search "AI 에너지"
   → 의미 기반 기사 검색 (ChromaDB)

8. python -m news_curator.run_pipeline --similar <article_id>
   → 유사 기사 검색

9. python -m news_curator.run_pipeline --index
   → 전체 기사 벡터 인덱싱 (최초 1회 또는 재구축)

10. python -m news_curator.run_pipeline --x-preview <article_id>
   → X 포스트 초안 미리보기

11. python -m news_curator.run_pipeline --x-post <article_id>
   → X에 실제 게시
"""

import argparse
import json
import hashlib
import os
import re
import glob as glob_mod
from pathlib import Path
from datetime import datetime
from . import queue_manager
from . import db
from . import x_fast_pipeline
from .publish_agent import publish_to_wordpress

PROJECT_ROOT = Path(__file__).parent.parent


def show_queue():
    """현재 대기열 표시"""
    pending = queue_manager.get_pending('website')

    if not pending:
        print("📭 대기열이 비어있습니다.")
        return

    print("\n📋 승인 대기열")
    print("-" * 60)

    for i, article in enumerate(pending, 1):
        score = article.get('approval_score') or article.get('importance_score', 0)
        print(f"{i}. [{score}점] {article.get('title', '')[:50]}...")
        print(f"   🔗 {article.get('url', '')}")
        print(f"   📌 {article.get('source', '')} | {article.get('evaluated_category', article.get('category', ''))}")
        keywords = article.get('approval_keywords', [])
        if isinstance(keywords, str):
            try:
                keywords = json.loads(keywords)
            except (json.JSONDecodeError, TypeError):
                keywords = []
        if keywords:
            print(f"   🔑 {', '.join(keywords[:5])}")
        print()

    print(f"총 {len(pending)}건 대기 중")
    print("\n다음 기사 취재: python3 -m news_curator.run_pipeline --next")


def get_next_article():
    """대기열에서 다음 기사 가져오기 (Claude Code 취재용)"""
    article = queue_manager.get_next_pending('website')

    if not article:
        print("📭 대기열이 비어있습니다.")
        return None

    print("\n" + "=" * 60)
    print("📰 다음 취재 대상")
    print("=" * 60)
    print(f"\n제목: {article.get('title', '')}")
    print(f"URL: {article.get('url', '')}")
    print(f"출처: {article.get('source', '')}")
    print(f"카테고리: {article.get('evaluated_category', article.get('category', ''))}")
    score = article.get('approval_score') or article.get('importance_score', 0)
    print(f"중요도: {score}점")
    keywords = article.get('approval_keywords', [])
    if isinstance(keywords, str):
        try:
            keywords = json.loads(keywords)
        except (json.JSONDecodeError, TypeError):
            keywords = []
    if isinstance(keywords, list):
        print(f"키워드: {', '.join(keywords)}")
    print(f"선정 사유: {article.get('approval_reason', '')}")
    print(f"\nID: {article.get('id', '')}")
    print("\n" + "=" * 60)
    print("\n위 URL을 바탕으로 취재 및 기사 작성을 진행하세요.")
    print("기사 작성 후: python3 -m news_curator.run_pipeline --publish <파일경로>")
    print("=" * 60)

    return article


def publish_article(file_path: str):
    """작성된 기사를 WordPress에 업로드"""
    path = Path(file_path)

    if not path.exists():
        print(f"❌ 파일을 찾을 수 없습니다: {file_path}")
        return

    # MD 파일 읽기
    with open(path, 'r', encoding='utf-8') as f:
        md_content = f.read()

    # JSON 메타데이터 파일 찾기
    json_path = path.with_suffix('.json')
    if json_path.exists():
        with open(json_path, 'r', encoding='utf-8') as f:
            metadata = json.load(f)
    else:
        # 메타데이터 없으면 기본값
        metadata = {
            "title": path.stem,
            "category": "인공지능",
            "tags": [],
            "excerpt": ""
        }

    # 제목 추출 (첫 번째 # 라인)
    title = metadata.get('title', '')
    if not title:
        for line in md_content.split('\n'):
            if line.startswith('# '):
                title = line[2:].strip()
                break

    # 리드 추출 (> 로 시작하는 라인)
    lead = ""
    for line in md_content.split('\n'):
        if line.startswith('> '):
            lead = line[2:].strip()
            break

    # 본문 추출 (제목과 리드 제외)
    body_lines = []
    skip_header = True
    for line in md_content.split('\n'):
        if skip_header and (line.startswith('# ') or line.startswith('> ') or not line.strip()):
            continue
        skip_header = False
        body_lines.append(line)
    body = '\n'.join(body_lines)

    # publish_agent 호출용 데이터 구성
    article_result = {
        "article_data": {
            "title": title,
            "lead": lead,
            "body": body
        },
        "metadata": metadata
    }

    print(f"\n📤 WordPress 업로드 중...")
    print(f"   제목: {title}")
    print(f"   카테고리: {metadata.get('category', '인공지능')}")

    result = publish_to_wordpress(article_result)

    # DB 동기화: 기사 작성 정보 기록
    md_rel = str(path.relative_to(PROJECT_ROOT)) if path.is_relative_to(PROJECT_ROOT) else str(path)
    json_rel = str(json_path.relative_to(PROJECT_ROOT)) if json_path.exists() and json_path.is_relative_to(PROJECT_ROOT) else str(json_path)

    # article_id 추론 (큐에서 매칭 또는 파일명 기반 해시)
    article_id = _find_article_id_for_file(path)
    if article_id:
        try:
            db.update_article_written(article_id, md_rel, json_rel)
        except Exception as e:
            print(f"  [WARN] DB 기사 작성 동기화 실패: {e}")

    if result and result.get('success'):
        print(f"\n✅ 업로드 완료 (draft)")
        if article_id:
            try:
                db.update_article_published(article_id)
            except Exception as e:
                print(f"  [WARN] DB 발행 동기화 실패: {e}")

        # X 포스트 안내 (Claude가 기사를 읽고 직접 작성)
        if article_id:
            print(f"\n🐦 X 포스트: 기사 본문을 읽고 직접 작성하세요 (CLAUDE.md Section 5 참조)")
            print(f"   미리보기: python3 -m news_curator.run_pipeline --x-preview {article_id[:12]}")
            print(f"   게시:     python3 -m news_curator.run_pipeline --x-post {article_id[:12]}")
    else:
        print(f"\n❌ 업로드 실패")
        if result:
            print(f"   오류: {result.get('error', 'Unknown error')}")


def _find_article_id_for_file(md_path: Path) -> str:
    """MD 파일에 매칭되는 article_id를 DB에서 찾기"""
    # 1. DB에서 md_path로 검색
    conn = db.get_connection()
    cursor = conn.cursor()
    rel_path = str(md_path.relative_to(PROJECT_ROOT)) if md_path.is_relative_to(PROJECT_ROOT) else str(md_path)
    cursor.execute("SELECT id FROM processed_news WHERE md_path = ?", (rel_path,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return row[0]

    # 2. 제목으로 퍼지 매칭
    stem = md_path.stem
    # 파일명에서 날짜 제거: 2026-02-23-제목 → 제목
    title_part = re.sub(r'^\d{4}-\d{2}-\d{2}-', '', stem).replace('-', ' ').replace('_', ' ')
    if title_part:
        conn = db.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM processed_news WHERE title LIKE ? LIMIT 1", (f'%{title_part[:20]}%',))
        row = cursor.fetchone()
        conn.close()
        if row:
            return row[0]

    return ""


def complete_article(article_id: str):
    """기사 처리 완료 표시"""
    queue_manager.mark_completed(article_id, 'website')
    print(f"✅ 기사 완료 처리됨: {article_id}")


def show_queue_status():
    """통합 큐 상태 표시"""
    status = queue_manager.get_queue_status()
    ws = status.get('website', {})
    xf = status.get('xfast', {})

    print("\n📊 통합 큐 상태")
    print("=" * 50)
    print(f"\n웹사이트 파이프라인:")
    print(f"  대기(approved):  {ws.get('approved', 0)}건")
    print(f"  처리중:          {ws.get('processing', 0)}건")
    print(f"  작성완료:        {ws.get('written', 0)}건")
    print(f"  발행:            {ws.get('published', 0)}건")
    print(f"  완료:            {ws.get('completed', 0)}건")

    print(f"\nX-fast 파이프라인:")
    print(f"  대기(approved):  {xf.get('approved', 0)}건")
    print(f"  처리중:          {xf.get('processing', 0)}건")
    print(f"  초안(drafted):   {xf.get('drafted', 0)}건")
    print(f"  게시완료:        {xf.get('posted', 0)}건")


def promote_article(xfast_id: str):
    """X-fast 기사를 웹사이트 파이프라인으로 승격"""
    new_id = queue_manager.promote_xfast_to_website(xfast_id)
    if new_id:
        print(f"✅ 웹사이트 파이프라인으로 승격됨")
        print(f"   새 ID: {new_id}")
        print(f"   python3 -m news_curator.run_pipeline --next")
    else:
        print(f"❌ X-fast ID '{xfast_id}'를 찾을 수 없습니다.")


# ── X 포스트 CLI ─────────────────────────────────

def x_preview_article(article_id: str):
    """X 포스트 초안 미리보기"""
    # 부분 ID 지원
    conn = db.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, title, x_post_text FROM processed_news WHERE id LIKE ?", (f'{article_id}%',))
    matches = cursor.fetchall()
    conn.close()

    if not matches:
        print(f"❌ ID '{article_id}'에 매칭되는 기사가 없습니다.")
        return
    if len(matches) > 1:
        print(f"⚠️  ID '{article_id}'에 여러 기사가 매칭됩니다:")
        for m in matches:
            print(f"  - {m[0]}")
        return

    full_id, title, x_text = matches[0]

    if not x_text:
        print(f"❌ X 포스트 초안이 없습니다: {title}")
        print(f"   기사 본문을 읽고 X 포스트를 작성한 뒤 save_x_draft()로 저장하세요.")
        print(f"   (CLAUDE.md Section 5 참조)")
        return

    char_count = len(x_text)
    print(f"\n🐦 X 포스트 미리보기")
    print(f"   기사: {title}")
    print(f"   글자 수: {char_count}자")
    print(f"{'━' * 50}")
    print(x_text)
    print(f"{'━' * 50}")
    print(f"\n게시: python3 -m news_curator.run_pipeline --x-post {full_id[:12]}")


def x_post_article(article_id: str):
    """X에 실제 게시"""
    from .x_poster import post_to_x

    # 부분 ID 지원
    conn = db.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, title, x_post_text, x_post_id FROM processed_news WHERE id LIKE ?", (f'{article_id}%',))
    matches = cursor.fetchall()
    conn.close()

    if not matches:
        print(f"❌ ID '{article_id}'에 매칭되는 기사가 없습니다.")
        return
    if len(matches) > 1:
        print(f"⚠️  ID '{article_id}'에 여러 기사가 매칭됩니다:")
        for m in matches:
            print(f"  - {m[0]}")
        return

    full_id, title, x_text, existing_tweet_id = matches[0]

    if existing_tweet_id:
        print(f"⚠️  이미 게시된 기사입니다.")
        print(f"   Tweet ID: {existing_tweet_id}")
        print(f"   URL: https://x.com/i/status/{existing_tweet_id}")
        return

    if not x_text:
        print(f"❌ X 포스트 초안이 없습니다: {title}")
        print(f"   기사 본문을 읽고 X 포스트를 작성한 뒤 save_x_draft()로 저장하세요.")
        print(f"   (CLAUDE.md Section 5 참조)")
        return

    print(f"\n🐦 X 게시 중...")
    print(f"   기사: {title}")
    print(f"{'─' * 40}")
    print(x_text)
    print(f"{'─' * 40}")

    result = post_to_x(x_text)

    if result.get('success'):
        tweet_id = result['tweet_id']
        db.update_article_x_posted(full_id, tweet_id)
        print(f"\n✅ X 게시 완료!")
        print(f"   Tweet ID: {tweet_id}")
        print(f"   URL: https://x.com/i/status/{tweet_id}")
    else:
        print(f"\n❌ X 게시 실패: {result.get('error', 'Unknown error')}")


# ── DB 조회 CLI ────────────────────────────────────

def show_db(article_id: str = None, status: str = None, limit: int = 50):
    """기사 DB 조회"""
    if article_id:
        _show_db_detail(article_id)
    else:
        _show_db_list(status, limit)


def _show_db_list(status: str = None, limit: int = 50):
    """기사 DB 목록 출력"""
    articles = db.get_all_articles(status=status, limit=limit)

    if not articles:
        print("📭 DB에 기사가 없습니다.")
        return

    # 상태별 통계
    conn = db.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT status, COUNT(*) FROM processed_news GROUP BY status")
    stats = {row[0]: row[1] for row in cursor.fetchall()}
    cursor.execute("SELECT COUNT(*) FROM processed_news")
    total = cursor.fetchone()[0]
    conn.close()

    stats_line = " | ".join(f"{s}: {c}" for s, c in sorted(stats.items()))
    print(f"\n📊 기사 DB  (총 {total}건)")
    print(f"   {stats_line}")
    print("-" * 90)
    print(f"{'상태':<12} {'날짜':<12} {'점수':>4}  {'제목':<40} {'출처':<10}")
    print("-" * 90)

    for a in articles:
        status_val = a.get('status', '')[:10]
        date_val = (a.get('collected_at') or '')[:10]
        score_val = a.get('approval_score') or a.get('importance_score') or ''
        title_val = (a.get('title') or '')[:38]
        source_val = (a.get('source') or '')[:10]
        print(f"{status_val:<12} {date_val:<12} {str(score_val):>4}  {title_val:<40} {source_val:<10}")

    if len(articles) == limit:
        print(f"\n  (최대 {limit}건 표시. --limit N 으로 변경 가능)")

    print(f"\n상세 조회: python3 -m news_curator.run_pipeline --db --id <ID 앞 12자>")


def _show_db_detail(article_id: str):
    """기사 DB 상세 출력"""
    # 부분 ID 검색 지원
    conn = db.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM processed_news WHERE id LIKE ?", (f'{article_id}%',))
    matches = cursor.fetchall()
    conn.close()

    if not matches:
        print(f"❌ ID '{article_id}'에 매칭되는 기사가 없습니다.")
        return
    if len(matches) > 1:
        print(f"⚠️  ID '{article_id}'에 여러 기사가 매칭됩니다:")
        for m in matches:
            print(f"  - {m[0]}")
        return

    full_id = matches[0][0]
    article = db.get_article_full(full_id)

    if not article:
        print(f"❌ 기사를 찾을 수 없습니다: {full_id}")
        return

    print(f"\n📰 기사 상세: {full_id}")
    print("━" * 50)
    print(f"제목:     {article.get('title', '')}")
    print(f"원본URL:  {article.get('url', '')}")
    print(f"출처:     {article.get('source', '')}")
    print(f"카테고리: {article.get('evaluated_category') or article.get('category', '')}")
    print(f"상태:     {article.get('status', '')}")

    print(f"\n📅 타임라인:")
    if article.get('collected_at'):
        print(f"  수집:     {article['collected_at'][:16]}")
    if article.get('approved_at'):
        score = article.get('approval_score', '')
        print(f"  승인:     {article['approved_at'][:16]} ({score}점)")
    if article.get('approval_reason'):
        print(f"  사유:     {article['approval_reason'][:60]}")
    if article.get('research_log_path'):
        print(f"  취재완료: {article['research_log_path']}")
    if article.get('md_path'):
        print(f"  기사작성: {article['md_path']}")
    if article.get('wp_status'):
        print(f"  발행:     {article['wp_status']}")
    if article.get('completed_at'):
        print(f"  완료:     {article['completed_at'][:16]}")

    # X 포스트 정보
    if article.get('x_post_text') or article.get('x_post_id'):
        print(f"\n🐦 X 포스트:")
        if article.get('x_post_id'):
            print(f"  게시됨:   {article.get('x_posted_at', '')[:16]}")
            print(f"  Tweet ID: {article['x_post_id']}")
            print(f"  URL:      https://x.com/i/status/{article['x_post_id']}")
        elif article.get('x_post_text'):
            print(f"  상태:     초안 (미게시)")
            print(f"  글자 수:  {len(article['x_post_text'])}/280")
            print(f"  {'─' * 40}")
            print(f"  {article['x_post_text']}")
            print(f"  {'─' * 40}")

    if article.get('approval_keywords'):
        kw = article['approval_keywords']
        if isinstance(kw, list):
            print(f"\n🔑 키워드: {', '.join(kw)}")

    sources = article.get('sources', [])
    if sources:
        print(f"\n📎 출처 ({len(sources)}건):")
        for src in sources:
            stype = "[원문]" if src.get('source_type') == 'original' else "[추가]"
            print(f"  {stype} {src.get('source_title', src.get('source_url', ''))}")


# ── 마이그레이션 ──────────────────────────────────

def migrate_existing_data():
    """기존 articles/ 및 research_log/ 데이터를 DB에 마이그레이션"""
    print("🔄 기존 데이터 마이그레이션 시작...")

    articles_dir = PROJECT_ROOT / "articles"
    research_dir = PROJECT_ROOT / "research_log"

    migrated_articles = 0
    migrated_research = 0
    migrated_sources = 0

    # 1단계: articles/*.json 스캔 → DB에 기사 정보 업데이트
    print("\n[1/3] articles/ 폴더 스캔 중...")
    json_files = sorted(articles_dir.glob("*.json")) if articles_dir.exists() else []

    for jf in json_files:
        md_file = jf.with_suffix('.md')
        if not md_file.exists():
            continue

        try:
            with open(jf, 'r', encoding='utf-8') as f:
                meta = json.load(f)
        except (json.JSONDecodeError, Exception):
            continue

        # MD 파일에서 제목 추출
        title = ""
        try:
            with open(md_file, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.startswith('# '):
                        title = line[2:].strip()
                        break
        except Exception:
            pass

        if not title:
            title = jf.stem

        # article_id 결정: DB에서 제목 매칭 시도
        article_id = _find_existing_article_id(title)

        if not article_id:
            # DB에 없으면 파일명 기반 해시로 생성
            article_id = hashlib.md5(jf.stem.encode()).hexdigest()[:12]

        md_rel = str(md_file.relative_to(PROJECT_ROOT))
        json_rel = str(jf.relative_to(PROJECT_ROOT))

        # ensure_article_exists로 레코드 보장
        db.ensure_article_exists(article_id, {
            'url': '',
            'title': title,
            'source': '',
            'category': meta.get('category', ''),
            'status': 'written',
        })

        db.update_article_written(article_id, md_rel, json_rel)
        migrated_articles += 1

    print(f"  → {migrated_articles}건 기사 파일 연결 완료")

    # 2단계: research_log/*.json 스캔 → DB에 취재 로그 연결
    print("\n[2/3] research_log/ 폴더 스캔 중...")
    research_files = sorted(research_dir.glob("*.json")) if research_dir.exists() else []

    for rf in research_files:
        if rf.name == "source_map.json":
            continue

        try:
            with open(rf, 'r', encoding='utf-8') as f:
                research = json.load(f)
        except (json.JSONDecodeError, Exception):
            continue

        # 리서치 로그에서 주제 추출
        topic = research.get('topic', '')
        if not topic:
            continue

        # DB에서 제목 매칭
        article_id = _find_existing_article_id(topic)
        if not article_id:
            # 파일명에서 추측
            article_id = _match_research_to_article(rf.stem, topic)

        if article_id:
            log_rel = str(rf.relative_to(PROJECT_ROOT))
            db.update_article_research(article_id, log_rel)
            migrated_research += 1

            # 출처 정보 저장
            sources = research.get('sources', [])
            source_list = _parse_sources(sources)
            if source_list:
                db.save_article_sources(article_id, source_list)
                migrated_sources += len(source_list)

    print(f"  → {migrated_research}건 리서치 로그 연결 완료")
    print(f"  → {migrated_sources}건 출처 정보 저장 완료")

    # 3단계: source_map.json 처리 (초기 리서치 로그 형식)
    source_map_path = research_dir / "source_map.json"
    if source_map_path.exists():
        print("\n[3/3] source_map.json 처리 중...")
        try:
            with open(source_map_path, 'r', encoding='utf-8') as f:
                source_map = json.load(f)
            if isinstance(source_map, list):
                for entry in source_map:
                    topic = entry.get('topic', '')
                    article_id = _find_existing_article_id(topic)
                    if article_id:
                        sources = entry.get('sources', [])
                        source_list = _parse_sources(sources)
                        if source_list:
                            db.save_article_sources(article_id, source_list)
                print(f"  → source_map.json 처리 완료")
        except Exception as e:
            print(f"  → source_map.json 처리 실패: {e}")
    else:
        print("\n[3/3] source_map.json 없음, 건너뜀")

    # 최종 통계
    stats = db.get_stats()
    print(f"\n✅ 마이그레이션 완료!")
    print(f"   DB 총 기사: {stats['total']}건")
    print(f"   기사파일 연결: {migrated_articles}건")
    print(f"   리서치 연결: {migrated_research}건")
    print(f"   출처 저장: {migrated_sources}건")


def _find_existing_article_id(title: str) -> str:
    """제목으로 DB에서 article_id 검색"""
    if not title:
        return ""

    conn = db.get_connection()
    cursor = conn.cursor()

    # 정확 매칭
    cursor.execute("SELECT id FROM processed_news WHERE title = ?", (title,))
    row = cursor.fetchone()
    if row:
        conn.close()
        return row[0]

    # 부분 매칭: 제목의 첫 15자
    short_title = title[:15]
    if short_title:
        cursor.execute("SELECT id FROM processed_news WHERE title LIKE ?", (f'%{short_title}%',))
        row = cursor.fetchone()
        if row:
            conn.close()
            return row[0]

    conn.close()
    return ""


def _match_research_to_article(research_stem: str, topic: str) -> str:
    """리서치 파일명/주제에서 article_id 추론"""
    # articles/ 폴더에서 비슷한 이름의 파일을 찾기
    articles_dir = PROJECT_ROOT / "articles"
    if not articles_dir.exists():
        return ""

    # 리서치 파일 stem에서 키워드 추출
    keywords = research_stem.replace('_research', '').replace('_', ' ').split()

    conn = db.get_connection()
    cursor = conn.cursor()

    for kw in keywords[:3]:
        if len(kw) < 3:
            continue
        cursor.execute("SELECT id FROM processed_news WHERE title LIKE ? LIMIT 1", (f'%{kw}%',))
        row = cursor.fetchone()
        if row:
            conn.close()
            return row[0]

    conn.close()
    return ""


def _parse_sources(sources) -> list:
    """리서치 로그의 출처 정보를 통일된 형식으로 변환"""
    result = []

    if not sources:
        return result

    for i, src in enumerate(sources):
        if isinstance(src, str):
            # "https://url (설명)" 형식
            url = src.split(' ')[0] if ' ' in src else src
            # 괄호 안의 설명 추출
            title_match = re.search(r'\((.+?)\)', src)
            title = title_match.group(1) if title_match else ''
            stype = 'original' if i == 0 else 'additional'
            result.append({'url': url, 'title': title, 'type': stype})
        elif isinstance(src, dict):
            result.append({
                'url': src.get('url', ''),
                'title': src.get('title', ''),
                'type': 'original' if i == 0 else 'additional'
            })

    return result


# ── 벡터 검색 CLI ─────────────────────────────────

def vector_search(query: str, n: int = 5):
    """의미 기반 기사 검색"""
    try:
        from . import vector_db
    except ImportError as e:
        print(f"❌ 벡터 검색 패키지가 설치되지 않았습니다: {e}")
        print("   pip install chromadb sentence-transformers")
        return

    stats = vector_db.get_index_stats()
    if stats["indexed"] == 0:
        print("⚠️  인덱싱된 기사가 없습니다. 먼저 --index를 실행하세요.")
        return

    print(f"\n🔍 의미 검색: \"{query}\"")
    print(f"   (인덱싱 {stats['indexed']}건 중 검색)")
    print("-" * 70)

    results = vector_db.search(query, n=n)
    if not results:
        print("검색 결과가 없습니다.")
        return

    for i, r in enumerate(results, 1):
        sim = f"{r['similarity']:.2%}" if r['similarity'] is not None else "N/A"
        print(f"{i}. [{sim}] {r['title'][:50]}")
        print(f"   상태: {r['status']}  |  카테고리: {r['category']}  |  날짜: {r['collected_at']}")
        print(f"   ID: {r['article_id']}")
        print()


def vector_similar(article_id: str, n: int = 5):
    """유사 기사 검색"""
    try:
        from . import vector_db
    except ImportError as e:
        print(f"❌ 벡터 검색 패키지가 설치되지 않았습니다: {e}")
        print("   pip install chromadb sentence-transformers")
        return

    # 부분 ID 지원
    conn = db.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, title FROM processed_news WHERE id LIKE ?", (f'{article_id}%',))
    matches = cursor.fetchall()
    conn.close()

    if not matches:
        print(f"❌ ID '{article_id}'에 매칭되는 기사가 없습니다.")
        return
    if len(matches) > 1:
        print(f"⚠️  ID '{article_id}'에 여러 기사가 매칭됩니다:")
        for m in matches:
            print(f"  - {m[0]}: {m[1]}")
        return

    full_id = matches[0][0]
    title = matches[0][1]

    print(f"\n🔗 유사 기사 검색: {title[:50]}")
    print(f"   기준 ID: {full_id}")
    print("-" * 70)

    results = vector_db.find_similar(full_id, n=n)
    if not results:
        print("유사 기사가 없습니다.")
        return

    for i, r in enumerate(results, 1):
        sim = f"{r['similarity']:.2%}" if r['similarity'] is not None else "N/A"
        print(f"{i}. [{sim}] {r['title'][:50]}")
        print(f"   상태: {r['status']}  |  카테고리: {r['category']}  |  날짜: {r['collected_at']}")
        print(f"   ID: {r['article_id']}")
        print()


def vector_index():
    """전체 기사 벡터 인덱싱"""
    try:
        from . import vector_db
    except ImportError as e:
        print(f"❌ 벡터 검색 패키지가 설치되지 않았습니다: {e}")
        print("   pip install chromadb sentence-transformers")
        return

    print("🔄 전체 기사 벡터 인덱싱 시작...")
    print("   (최초 실행 시 모델 다운로드에 수 분 소요될 수 있습니다)")

    result = vector_db.index_all()

    print(f"\n✅ 인덱싱 완료!")
    print(f"   전체 기사: {result['total']}건")
    print(f"   인덱싱 성공: {result['indexed']}건")
    print(f"   건너뜀: {result['skipped']}건")

    stats = vector_db.get_index_stats()
    print(f"   ChromaDB 총 벡터: {stats['indexed']}건")


def main():
    parser = argparse.ArgumentParser(description="뉴스 파이프라인")
    parser.add_argument("--show", action="store_true", help="대기열 표시")
    parser.add_argument("--next", action="store_true", help="다음 기사 가져오기 (취재용)")
    parser.add_argument("--publish", type=str, metavar="FILE", help="기사 파일 WordPress 업로드")
    parser.add_argument("--complete", type=str, metavar="ID", help="기사 처리 완료 표시")
    parser.add_argument("--db", action="store_true", help="기사 DB 조회")
    parser.add_argument("--id", type=str, metavar="ID", help="기사 DB 상세 조회 (--db와 함께 사용)")
    parser.add_argument("--status", type=str, metavar="STATUS", help="상태 필터 (--db와 함께 사용)")
    parser.add_argument("--limit", type=int, default=50, help="목록 표시 개수 (--db와 함께 사용)")
    parser.add_argument("--migrate", action="store_true", help="기존 데이터 DB 마이그레이션")
    parser.add_argument("--search", type=str, metavar="QUERY", help="의미 기반 기사 검색 (ChromaDB)")
    parser.add_argument("--similar", type=str, metavar="ID", help="유사 기사 검색")
    parser.add_argument("--index", action="store_true", help="전체 기사 벡터 인덱싱")
    parser.add_argument("--x-preview", type=str, metavar="ID", help="X 포스트 초안 미리보기")
    parser.add_argument("--x-post", type=str, metavar="ID", help="X에 실제 게시")

    # X-fast 파이프라인
    parser.add_argument("--xf-scan", action="store_true", help="X-fast: RSS 스캔 + 텔레그램 알림")
    parser.add_argument("--xf-show", action="store_true", help="X-fast: 대기열 확인")
    parser.add_argument("--xf-next", action="store_true", help="X-fast: 다음 기사 가져오기")
    parser.add_argument("--xf-preview", type=str, metavar="ID", help="X-fast: 초안 미리보기")
    parser.add_argument("--xf-post", type=str, metavar="ID", help="X-fast: X에 게시")
    parser.add_argument("--xf-complete", type=str, metavar="ID", help="X-fast: 완료 처리")
    parser.add_argument("--hours", type=int, default=12, help="스캔 시간 범위 (기본 12)")
    parser.add_argument("--top", type=int, default=10, help="상위 N개 (기본 10)")

    # 통합 큐
    parser.add_argument("--queue-status", action="store_true", help="통합 큐 상태 (웹사이트 + X-fast)")
    parser.add_argument("--promote", type=str, metavar="XFAST_ID", help="X-fast → 웹사이트 파이프라인 승격")

    args = parser.parse_args()

    # 통합 큐 명령
    if args.queue_status:
        show_queue_status()
        return
    elif args.promote:
        promote_article(args.promote)
        return

    # X-fast 파이프라인 디스패치
    if args.xf_scan:
        x_fast_pipeline.xfast_scan(hours=args.hours, top_n=args.top)
    elif args.xf_show:
        x_fast_pipeline.xfast_show()
    elif args.xf_next:
        x_fast_pipeline.xfast_next()
    elif args.xf_preview:
        x_fast_pipeline.xfast_preview(args.xf_preview)
    elif args.xf_post:
        x_fast_pipeline.xfast_post(args.xf_post)
    elif args.xf_complete:
        x_fast_pipeline.xfast_complete(args.xf_complete)
    # 기존 파이프라인 디스패치
    elif args.x_preview:
        x_preview_article(args.x_preview)
    elif args.x_post:
        x_post_article(args.x_post)
    elif args.index:
        vector_index()
    elif args.search:
        vector_search(args.search, n=args.limit)
    elif args.similar:
        vector_similar(args.similar, n=args.limit)
    elif args.migrate:
        migrate_existing_data()
    elif args.db:
        show_db(article_id=args.id, status=args.status, limit=args.limit)
    elif args.next:
        get_next_article()
    elif args.publish:
        publish_article(args.publish)
    elif args.complete:
        complete_article(args.complete)
    else:
        show_queue()


if __name__ == "__main__":
    main()
