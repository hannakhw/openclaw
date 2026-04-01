"""
기사작성 에이전트 - 취재 결과로 심층 기사 작성

SKILL.md 가이드라인:
- 구조: 도입 - 배경 - 상세 분석 1, 2, 3 - 전망 및 시사점
- 각 문단 300자 이상
- 인용구, 수치 자료 최대한 활용
- 기사체 (-이다, -하다)
"""

import os
import json
from datetime import datetime
from pathlib import Path
from typing import Dict
from openai import OpenAI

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
ARTICLES_DIR = PROJECT_ROOT / "articles"
ARTICLES_DIR.mkdir(exist_ok=True)

# 카테고리 매핑
CATEGORY_MAP = {
    '하드웨어': 85,
    '소프트웨어': 86,
    '인공지능': 87,
    '모빌리티': 88,
    '엔터테인먼트': 89,
    '바이오헬스': 90,
    '에너지': 91,
    '스타트업': 92,
    'R&D': 93,
    '정책': 94
}


def format_research_data(research_result: Dict) -> str:
    """취재 결과를 기사 작성용 포맷으로 변환"""

    article_info = research_result.get('article_info', {})
    extracted = research_result.get('extracted_info', {})
    additional_sources = research_result.get('additional_sources', [])

    # 수치 데이터 포맷
    data_points_text = ""
    for dp in extracted.get('data_points', []):
        data_points_text += f"- {dp.get('value', '')}: {dp.get('context', '')} (출처: {dp.get('source', '')})\n"

    # 인용구 포맷
    quotes_text = ""
    for q in extracted.get('quotes', []):
        quotes_text += f"- \"{q.get('quote', '')}\" - {q.get('speaker', '')} ({q.get('position', '')}, 출처: {q.get('source', '')})\n"

    # 관련 기업 포맷
    entities_text = ""
    for e in extracted.get('entities', []):
        entities_text += f"- {e.get('name', '')}: {e.get('role', '')} - {e.get('details', '')}\n"

    # 추가 소스 목록
    sources_text = ""
    for s in additional_sources:
        sources_text += f"- {s.get('title', '')}: {s.get('url', '')} {'[신뢰]' if s.get('is_trusted') else ''}\n"

    return f"""
## 원본 정보
- 제목: {article_info.get('title', '')}
- 출처: {article_info.get('source', '')}
- URL: {article_info.get('url', '')}
- 카테고리: {article_info.get('category', '')}

## 배경
{extracted.get('background', '')}

## 현재 상황/핵심 내용
{extracted.get('current_situation', '')}

## 전망 및 시사점
{extracted.get('outlook', '')}

## 수치 데이터 (반드시 기사에 포함할 것)
{data_points_text if data_points_text else '- 없음'}

## 인용구 (반드시 기사에 포함할 것)
{quotes_text if quotes_text else '- 없음'}

## 관련 기업/기관
{entities_text if entities_text else '- 없음'}

## 핵심 팩트
{chr(10).join('- ' + f for f in extracted.get('key_facts', []))}

## 교차 검증 결과
{extracted.get('cross_validation', '특이사항 없음')}

## 참고 소스 ({len(additional_sources) + 1}개)
- 원문: {article_info.get('url', '')}
{sources_text}
"""


WRITING_PROMPT = """당신은 10년 차 테크 전문기자입니다. 다음 취재 자료를 바탕으로 전문적이고 가독성 높은 심층 기사를 작성하세요.

## 취재 자료
{research_data}

## 기사 작성 가이드라인

### 구조 (필수)
1. **제목** (20-25자): 독자의 클릭을 유도하는 임팩트 있는 제목
2. **리드** (3줄): 핵심 내용 요약
3. **본문** (최소 5개 단락, 각 400자 이상):
   - 1단락: 도입 - 새로운 소식 전달 (무엇이, 언제, 어디서)
   - 2단락: 상세 내용 - 구체적인 발표/사건 내용
   - 3단락: 배경 - 왜 이런 일이 일어났는지, 업계 맥락
   - 4단락: 분석 - 의미와 영향, 다른 기업들과 비교
   - 5단락: 전망 - 향후 예상, 한국 독자를 위한 시사점

### 필수 포함 사항
- 취재 자료의 **수치 데이터** 최소 5개 이상 인용 (출처 명시)
- 취재 자료의 **인용구** 최대한 모두 포함
- 관련 기업/기관 언급

### 스타일 규칙
- 문장 끝은 반드시 '-이다, -하다, -였다' 등 기사체로 작성
- 수동태보다 능동태 위주
- 너무 긴 문장은 자르고 쉽게 작성
- 영어 단어는 한글로 변환 (OpenAI → 오픈AI, Anthropic → 앤스로픽)
- 고유명사는 한글(영문) 병기 (예: 앤스로픽(Anthropic))
- 달러 금액은 원화 환산 포함 (환율 1450원 기준)
  예: 500억 달러(약 72조 5000억 원)

### 핵심 요약 표
기사 중간에 독자가 핵심을 빠르게 파악할 수 있도록 마크다운 표를 삽입할 것

## 출력 형식 (JSON)
{{
    "title": "기사 제목 (20-25자)",
    "lead": "리드 3줄 요약",
    "body": "본문 (마크다운 형식, 각 단락 ### 소제목 포함)",
    "category": "카테고리명",
    "tags": ["태그1", "태그2", "태그3"],
    "related_keywords": ["키워드1", "키워드2"],
    "excerpt": "SEO용 메타 설명 (2-3문장)",
    "sources_count": 사용된_소스_수
}}
"""


def write_article(research_result: Dict) -> Dict:
    """
    기사 작성 (SKILL.md 가이드라인 준수)

    Args:
        research_result: 취재 에이전트의 결과물 (배경-현상-전망 구조)

    Returns:
        작성된 기사 정보
    """
    print(f"\n{'='*60}")
    print(f"[기사작성 에이전트] 시작")
    print(f"{'='*60}")

    article_info = research_result.get('article_info', {})
    extracted_info = research_result.get('extracted_info', {})

    # 취재 자료 포맷팅
    research_data = format_research_data(research_result)

    prompt = WRITING_PROMPT.format(research_data=research_data)

    print(f"\n[1/3] 기사 생성 중...")
    print(f"  - 수치 데이터: {len(extracted_info.get('data_points', []))}개 활용 예정")
    print(f"  - 인용구: {len(extracted_info.get('quotes', []))}개 활용 예정")

    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": "당신은 한국의 테크 전문 기자입니다. JSON 형식으로 응답하세요."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=5000
        )

        result_text = response.choices[0].message.content.strip()
        if result_text.startswith("```"):
            result_text = result_text.split("```")[1]
            if result_text.startswith("json"):
                result_text = result_text[4:]

        article_data = json.loads(result_text)
        print(f"  → 기사 생성 완료")

    except Exception as e:
        print(f"[ERROR] Article generation failed: {e}")
        return None

    # 파일 저장
    print(f"\n[2/3] 파일 저장 중...")

    today = datetime.now().strftime("%Y-%m-%d")
    safe_title = article_data.get('title', 'untitled')[:30]
    for char in [' ', ',', '?', '!', '/', '\\', ':', '"', "'", '<', '>', '|']:
        safe_title = safe_title.replace(char, '-')

    # 마크다운 파일
    md_filename = f"{today}-{safe_title}.md"

    # 사용된 소스 목록 생성
    sources_list = f"- 원문: {article_info.get('url', '')}\n"
    for s in research_result.get('additional_sources', []):
        sources_list += f"- {s.get('title', '')}: {s.get('url', '')}\n"

    md_content = f"""# {article_data.get('title', '')}

> {article_data.get('lead', '')}

{article_data.get('body', '')}

---

### 참고 자료
{sources_list}
"""

    md_path = ARTICLES_DIR / md_filename
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(md_content)

    # 메타데이터 JSON
    json_filename = f"{today}-{safe_title}.json"
    metadata = {
        "title": article_data.get('title', ''),
        "category": article_data.get('category', article_info.get('category', '인공지능')),
        "tags": article_data.get('tags', []),
        "related_keywords": article_data.get('related_keywords', []),
        "excerpt": article_data.get('excerpt', ''),
        "source_url": article_info.get('url', ''),
        "source_name": article_info.get('source', ''),
        "sources_count": article_data.get('sources_count', len(research_result.get('additional_sources', [])) + 1),
        "created_at": datetime.now().isoformat()
    }

    json_path = ARTICLES_DIR / json_filename
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)

    print(f"  → 저장 완료: {md_filename}")

    print(f"\n[3/3] 결과 요약")
    print(f"  - 제목: {article_data.get('title', '')}")
    print(f"  - 카테고리: {metadata.get('category', '')}")
    print(f"  - 태그: {', '.join(metadata.get('tags', []))}")
    print(f"  - 참고 소스: {metadata.get('sources_count', 1)}개")

    return {
        "article_data": article_data,
        "metadata": metadata,
        "md_path": str(md_path),
        "json_path": str(json_path),
        "md_filename": md_filename
    }


if __name__ == "__main__":
    # 테스트
    test_research = {
        "article_info": {
            "id": "test001",
            "title": "Test Article",
            "source": "TechCrunch",
            "url": "https://example.com",
            "category": "인공지능"
        },
        "extracted_info": {
            "background": "배경 설명...",
            "current_situation": "현재 상황...",
            "outlook": "전망...",
            "data_points": [{"value": "100억 달러", "context": "투자 규모", "source": "공식 발표"}],
            "quotes": [{"speaker": "CEO", "position": "대표", "quote": "혁신적인 발표입니다", "source": "기자회견"}],
            "entities": [{"name": "회사A", "role": "주요 기업", "details": "업계 1위"}],
            "key_facts": ["팩트1", "팩트2"]
        },
        "additional_sources": []
    }
    result = write_article(test_research)
    if result:
        print(f"\n생성된 파일: {result['md_path']}")
