"""LLM 기반 뉴스 중요도 평가 모듈"""

import os
import json
from typing import List, Dict
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

SCORING_PROMPT = """당신은 한국 테크 전문 뉴스 에디터입니다.
다음 뉴스의 중요도를 1-10점으로 평가하세요.

## 평가 기준

1. 한국 독자 관련성 (3점)
   - 삼성, SK, 현대, LG, 네이버, 카카오 등 한국 기업 언급
   - 한국 시장/정책 영향
   - 글로벌이지만 한국에 시사점이 큰 뉴스

2. 산업 영향도 (3점)
   - 신제품/신기술 발표 (특히 최초 공개)
   - 대규모 투자/인수합병
   - 정책/규제 변화
   - 시장 판도 변화

3. 시의성 (2점)
   - 속보성 (24시간 이내 발생)
   - 단독/최초 보도

4. 독자 관심도 (2점)
   - AI, 반도체, 로봇, 에너지 핵심 토픽
   - 화제성/트렌드

## 뉴스 정보
- 제목: {title}
- 출처: {source}
- 요약: {summary}
- 카테고리: {category}

## 출력 형식 (JSON만 출력)
{{
  "score": 8,
  "reason": "평가 이유를 한 줄로",
  "category": "적절한 카테고리",
  "keywords": ["키워드1", "키워드2", "키워드3"]
}}
"""


def evaluate_article(article: Dict) -> Dict:
    """단일 기사 중요도 평가"""
    prompt = SCORING_PROMPT.format(
        title=article.get('title', ''),
        source=article.get('source', ''),
        summary=article.get('summary', '')[:300],
        category=article.get('category', '')
    )

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "JSON 형식으로만 응답하세요."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            max_tokens=200
        )

        result_text = response.choices[0].message.content.strip()
        # JSON 파싱
        if result_text.startswith("```"):
            result_text = result_text.split("```")[1]
            if result_text.startswith("json"):
                result_text = result_text[4:]

        result = json.loads(result_text)
        return {
            **article,
            'score': result.get('score', 5),
            'reason': result.get('reason', ''),
            'keywords': result.get('keywords', []),
            'evaluated_category': result.get('category', article.get('category'))
        }

    except Exception as e:
        print(f"[ERROR] Evaluation failed for {article.get('title', 'Unknown')}: {e}")
        return {
            **article,
            'score': 5,
            'reason': '평가 실패',
            'keywords': [],
            'evaluated_category': article.get('category')
        }


def evaluate_articles(articles: List[Dict], top_n: int = 10) -> List[Dict]:
    """여러 기사 평가 후 상위 N개 반환"""
    print(f"[INFO] Evaluating {len(articles)} articles...")

    evaluated = []
    for i, article in enumerate(articles):
        print(f"  [{i+1}/{len(articles)}] {article.get('title', '')[:40]}...")
        result = evaluate_article(article)
        evaluated.append(result)

    # 점수 기준 정렬
    evaluated.sort(key=lambda x: x.get('score', 0), reverse=True)

    top_articles = evaluated[:top_n]
    print(f"[INFO] Top {len(top_articles)} articles selected")

    return top_articles


if __name__ == "__main__":
    # 테스트
    test_article = {
        'title': 'Samsung announces $10B investment in AI chips',
        'source': 'TechCrunch',
        'summary': 'Samsung Electronics announced a major investment in AI semiconductor manufacturing.',
        'category': '하드웨어'
    }
    result = evaluate_article(test_article)
    print(json.dumps(result, ensure_ascii=False, indent=2))
