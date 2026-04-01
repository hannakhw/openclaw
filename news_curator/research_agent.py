"""
취재 에이전트 - Deep Research를 통한 테크 인사이트 확보

SKILL.md 가이드라인:
- 배경-현상-전망을 아우르는 데이터 수집
- 최소 3개 이상의 신뢰할 수 있는 소스에서 교차 검증
- 수치(데이터), 인용구(Quotes), 관련 기업 등 구조화된 데이터 추출
- source_map.json 생성
"""

import os
import json
import requests
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from openai import OpenAI
from duckduckgo_search import DDGS

# 환경변수 로드
env_path = Path(__file__).parent.parent / ".env"
if env_path.exists():
    with open(env_path, 'r') as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                key, value = line.strip().split('=', 1)
                os.environ[key.strip()] = value.strip().split()[0]

client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

# 프로젝트 루트
PROJECT_ROOT = Path(__file__).parent.parent
RESEARCH_LOG_DIR = PROJECT_ROOT / "research_log"
RESEARCH_LOG_DIR.mkdir(exist_ok=True)

# 신뢰할 수 있는 매체 목록
TRUSTED_SOURCES = [
    "techcrunch.com",
    "theverge.com",
    "arstechnica.com",
    "venturebeat.com",
    "engadget.com",
    "reuters.com",
    "bloomberg.com",
    "wired.com",
    "technologyreview.com",
    "zdnet.com",
    "cnet.com",
    # 공식 블로그/뉴스룸
    "openai.com",
    "anthropic.com",
    "deepmind.com",
    "nvidia.com",
    "microsoft.com",
    "google.com",
    "apple.com",
    "amazon.com",
    "samsung.com",
]


def fetch_url_content(url: str) -> str:
    """URL에서 텍스트 콘텐츠 추출 (Jina Reader API)"""
    try:
        jina_url = f"https://r.jina.ai/{url}"
        headers = {"Accept": "text/markdown"}
        response = requests.get(jina_url, headers=headers, timeout=30)
        if response.status_code == 200:
            return response.text[:20000]
        return f"Failed to fetch: {response.status_code}"
    except Exception as e:
        return f"Error: {e}"


def search_trusted_sources(query: str, num_results: int = 5) -> List[Dict]:
    """신뢰할 수 있는 매체에서 관련 기사 검색"""
    results = []

    # 신뢰할 수 있는 사이트 직접 검색
    trusted_sites = [
        "site:techcrunch.com",
        "site:theverge.com",
        "site:arstechnica.com",
        "site:reuters.com",
        "site:bloomberg.com",
        "site:wired.com",
    ]

    try:
        with DDGS() as ddgs:
            # 1. 신뢰할 수 있는 사이트에서 먼저 검색
            for site in trusted_sites[:3]:
                site_query = f"{query} {site}"
                try:
                    site_results = list(ddgs.text(site_query, max_results=2))
                    for r in site_results:
                        url = r.get('href', r.get('link', ''))
                        results.append({
                            'title': r.get('title', ''),
                            'url': url,
                            'body': r.get('body', ''),
                            'is_trusted': True
                        })
                except:
                    pass

            # 2. 일반 검색 (영어 결과 우선)
            general_query = f"{query} news english"
            general_results = list(ddgs.text(general_query, max_results=num_results))

            for r in general_results:
                url = r.get('href', r.get('link', ''))
                # 중국/러시아 등 비영미권 사이트 제외
                if any(domain in url.lower() for domain in ['zhihu.com', 'baidu.com', 'weibo.com', 'qq.com']):
                    continue
                is_trusted = any(source in url.lower() for source in TRUSTED_SOURCES)
                results.append({
                    'title': r.get('title', ''),
                    'url': url,
                    'body': r.get('body', ''),
                    'is_trusted': is_trusted
                })

            # 중복 제거
            seen = set()
            unique_results = []
            for r in results:
                if r['url'] not in seen:
                    seen.add(r['url'])
                    unique_results.append(r)

            # 신뢰할 수 있는 소스 우선 정렬
            unique_results.sort(key=lambda x: x['is_trusted'], reverse=True)
            results = unique_results

    except Exception as e:
        print(f"[WARN] Search failed: {e}")

    return results[:num_results]


def search_background_info(topic: str) -> List[Dict]:
    """배경 정보 검색 - 해당 기술/기업의 역사, 맥락"""
    queries = [
        f"{topic} background history",
        f"{topic} explained overview",
        f"{topic} industry analysis"
    ]

    all_results = []
    for q in queries:
        results = search_trusted_sources(q, num_results=2)
        all_results.extend(results)

    return all_results


def search_current_situation(topic: str) -> List[Dict]:
    """현상 정보 검색 - 현재 상황, 최신 뉴스"""
    queries = [
        f"{topic} latest news 2025 2026",
        f"{topic} announcement update",
        f"{topic} current status"
    ]

    all_results = []
    for q in queries:
        results = search_trusted_sources(q, num_results=2)
        all_results.extend(results)

    return all_results


def search_outlook_info(topic: str) -> List[Dict]:
    """전망 정보 검색 - 미래 예측, 시사점"""
    queries = [
        f"{topic} future outlook prediction",
        f"{topic} impact implications",
        f"{topic} analyst opinion forecast"
    ]

    all_results = []
    for q in queries:
        results = search_trusted_sources(q, num_results=2)
        all_results.extend(results)

    return all_results


def fetch_additional_sources(search_results: List[Dict], max_sources: int = 3) -> List[Dict]:
    """추가 소스에서 상세 내용 수집"""
    detailed_sources = []

    trusted_results = [r for r in search_results if r.get('is_trusted', False)][:max_sources]

    # 신뢰할 수 있는 소스가 부족하면 일반 소스도 포함
    if len(trusted_results) < max_sources:
        other_results = [r for r in search_results if not r.get('is_trusted', False)]
        trusted_results.extend(other_results[:max_sources - len(trusted_results)])

    for result in trusted_results:
        url = result.get('url', '')
        if not url:
            continue

        print(f"    → 소스 수집: {url[:60]}...")
        content = fetch_url_content(url)

        detailed_sources.append({
            'url': url,
            'title': result.get('title', ''),
            'content': content[:8000],
            'is_trusted': result.get('is_trusted', False)
        })

    return detailed_sources


def extract_structured_data(original_content: str, additional_sources: List[Dict], article_info: Dict) -> Dict:
    """LLM으로 구조화된 데이터 추출 - 배경/현상/전망 + 수치/인용구/기업"""

    # 추가 소스 텍스트 구성
    sources_text = ""
    for i, source in enumerate(additional_sources, 1):
        sources_text += f"""
### 추가 소스 {i}: {source.get('title', '')}
URL: {source.get('url', '')}
신뢰도: {'높음 (검증된 매체)' if source.get('is_trusted') else '보통'}
내용:
{source.get('content', '')[:3000]}
---
"""

    prompt = f"""당신은 테크 전문 취재 기자입니다. 다음 원문과 추가 소스들을 분석하여 심층 취재 데이터를 추출하세요.

## 원문
{original_content[:6000]}

## 추가 수집 소스
{sources_text}

## 추출 요구사항

### 1. 배경-현상-전망 구조
- background: 이 뉴스의 배경, 맥락, 역사적 흐름
- current_situation: 현재 발표/사건의 핵심 내용
- outlook: 향후 전망, 시사점, 업계 영향

### 2. 구조화된 데이터
- data_points: 수치 데이터 (금액, 퍼센트, 날짜, 용량 등) - 출처 포함
- quotes: 인용구 (발언자, 발언 내용, 출처)
- entities: 관련 기업/기관/인물
- key_facts: 핵심 팩트 (검증된 사실들)

### 3. 교차 검증
- cross_validation: 소스 간 수치나 정보 차이가 있다면 명시

## 출력 형식 (JSON)
{{
    "background": "배경 설명 (3-5문장)",
    "current_situation": "현재 상황/발표 내용 (5-7문장)",
    "outlook": "전망 및 시사점 (3-5문장)",
    "data_points": [
        {{"value": "수치", "context": "맥락", "source": "출처"}}
    ],
    "quotes": [
        {{"speaker": "발언자", "position": "직책", "quote": "발언 내용", "source": "출처"}}
    ],
    "entities": [
        {{"name": "기업/기관명", "role": "관련성", "details": "세부사항"}}
    ],
    "key_facts": ["검증된 팩트 1", "검증된 팩트 2"],
    "cross_validation": "소스 간 차이점 (있다면)",
    "sources_used": ["사용된 소스 URL들"]
}}
"""

    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": "JSON 형식으로만 응답하세요. 한국어로 작성하세요."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            max_tokens=3000
        )

        result_text = response.choices[0].message.content.strip()
        if result_text.startswith("```"):
            result_text = result_text.split("```")[1]
            if result_text.startswith("json"):
                result_text = result_text[4:]

        return json.loads(result_text)

    except Exception as e:
        print(f"[ERROR] Data extraction failed: {e}")
        return {
            "background": "",
            "current_situation": "",
            "outlook": "",
            "data_points": [],
            "quotes": [],
            "entities": [],
            "key_facts": [],
            "cross_validation": "",
            "sources_used": []
        }


def save_source_map(article_id: str, research_result: Dict):
    """source_map.json 저장"""
    source_map = {
        "article_id": article_id,
        "researched_at": datetime.now().isoformat(),
        "primary_source": research_result.get("article_info", {}).get("url", ""),
        "additional_sources": [
            {
                "url": s.get("url", ""),
                "title": s.get("title", ""),
                "is_trusted": s.get("is_trusted", False)
            }
            for s in research_result.get("additional_sources", [])
        ],
        "extracted_data": research_result.get("extracted_info", {}),
        "source_count": len(research_result.get("additional_sources", [])) + 1
    }

    source_map_path = RESEARCH_LOG_DIR / "source_map.json"

    # 기존 source_map 로드 또는 새로 생성
    if source_map_path.exists():
        with open(source_map_path, 'r', encoding='utf-8') as f:
            existing = json.load(f)
            if not isinstance(existing, list):
                existing = [existing]
    else:
        existing = []

    existing.append(source_map)

    with open(source_map_path, 'w', encoding='utf-8') as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)


def research(article_info: Dict) -> Dict:
    """
    심층 취재 실행 (SKILL.md 가이드라인 준수)

    Args:
        article_info: 큐레이션에서 넘어온 기사 정보
            - url, title, source, category, keywords 등

    Returns:
        취재 결과 (배경-현상-전망 구조, 구조화된 데이터 포함)
    """
    print(f"\n{'='*60}")
    print(f"[취재 에이전트] Deep Research 시작")
    print(f"{'='*60}")
    print(f"제목: {article_info.get('title', '')[:50]}...")
    print(f"URL: {article_info.get('url', '')}")

    url = article_info.get('url', '')
    title = article_info.get('title', '')
    keywords = article_info.get('keywords', [])

    # 검색 토픽 구성
    topic = f"{title} {' '.join(keywords[:3])}"

    # 1. 원문 수집
    print(f"\n[1/5] 원문 수집 중...")
    original_content = fetch_url_content(url)
    print(f"  → 원문 수집 완료: {len(original_content)}자")

    # 2. 배경 정보 검색
    print(f"\n[2/5] 배경 정보 검색 중...")
    background_results = search_background_info(topic)
    print(f"  → {len(background_results)}건 검색됨")

    # 3. 현황 정보 검색
    print(f"\n[3/5] 현황 정보 검색 중...")
    current_results = search_current_situation(topic)
    print(f"  → {len(current_results)}건 검색됨")

    # 4. 전망 정보 검색
    print(f"\n[4/5] 전망 정보 검색 중...")
    outlook_results = search_outlook_info(topic)
    print(f"  → {len(outlook_results)}건 검색됨")

    # 모든 검색 결과 통합
    all_search_results = background_results + current_results + outlook_results

    # 중복 제거
    seen_urls = set()
    unique_results = []
    for r in all_search_results:
        if r['url'] not in seen_urls:
            seen_urls.add(r['url'])
            unique_results.append(r)

    print(f"\n  총 {len(unique_results)}개 고유 소스 발견")
    trusted_count = sum(1 for r in unique_results if r.get('is_trusted', False))
    print(f"  신뢰할 수 있는 소스: {trusted_count}개")

    # 5. 추가 소스 상세 수집 (최소 3개)
    print(f"\n[5/5] 추가 소스 상세 수집 중 (최소 3개)...")
    additional_sources = fetch_additional_sources(unique_results, max_sources=4)
    print(f"  → {len(additional_sources)}개 소스 상세 수집 완료")

    # 6. 구조화된 데이터 추출
    print(f"\n[6/6] 데이터 구조화 및 교차 검증 중...")
    extracted_info = extract_structured_data(original_content, additional_sources, article_info)
    print(f"  → 데이터 추출 완료")
    print(f"     - 수치 데이터: {len(extracted_info.get('data_points', []))}개")
    print(f"     - 인용구: {len(extracted_info.get('quotes', []))}개")
    print(f"     - 관련 기업/기관: {len(extracted_info.get('entities', []))}개")

    # 결과 조합
    research_result = {
        "article_info": article_info,
        "original_content": original_content,
        "additional_sources": additional_sources,
        "search_results_count": len(unique_results),
        "trusted_sources_count": trusted_count,
        "extracted_info": extracted_info,
        "researched_at": datetime.now().isoformat()
    }

    # 로그 저장
    article_id = article_info.get('id', 'unknown')
    log_file = RESEARCH_LOG_DIR / f"{article_id}_research.json"
    with open(log_file, 'w', encoding='utf-8') as f:
        json.dump(research_result, f, ensure_ascii=False, indent=2)

    # source_map.json 저장
    save_source_map(article_id, research_result)

    print(f"\n{'='*60}")
    print(f"[취재 완료]")
    print(f"  - 원문 + {len(additional_sources)}개 추가 소스 수집")
    print(f"  - 로그: {log_file.name}")
    print(f"{'='*60}")

    return research_result


if __name__ == "__main__":
    # 테스트
    test_article = {
        "id": "test001",
        "url": "https://www.anthropic.com/news/covering-electricity-price-increases",
        "title": "Anthropic electricity price coverage",
        "keywords": ["Anthropic", "AI", "data center", "electricity"]
    }
    result = research(test_article)
    print("\n추출된 데이터:")
    print(json.dumps(result.get('extracted_info', {}), ensure_ascii=False, indent=2))
