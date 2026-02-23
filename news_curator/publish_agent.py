"""배포 에이전트 - WordPress에 기사 업로드"""

import os
import json
import requests
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional
from dotenv import load_dotenv
import markdown

load_dotenv()

# WordPress API 설정
HOMEPAGE_API_URL = os.getenv("HOMEPAGE_API_URL")
HOMEPAGE_API_KEY = os.getenv("HOMEPAGE_API_KEY")

# 프로젝트 루트
PROJECT_ROOT = Path(__file__).parent.parent
DEPLOYMENT_REPORT = PROJECT_ROOT / "deployment_report.txt"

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


def md_to_html(md_content: str) -> str:
    """마크다운을 HTML로 변환"""
    return markdown.markdown(md_content, extensions=['tables', 'fenced_code'])


def publish_to_wordpress(article_result: Dict) -> Optional[Dict]:
    """
    WordPress에 기사 업로드

    Args:
        article_result: 기사작성 에이전트의 결과물

    Returns:
        업로드 결과
    """
    print(f"\n[배포 에이전트] 시작...")

    if not HOMEPAGE_API_URL or not HOMEPAGE_API_KEY:
        print("[ERROR] WordPress API 설정이 없습니다.")
        return None

    article_data = article_result.get('article_data', {})
    metadata = article_result.get('metadata', {})

    # 본문 HTML 변환
    body_md = article_data.get('body', '')
    lead = article_data.get('lead', '')
    full_content = f"<p><strong>{lead}</strong></p>\n\n{md_to_html(body_md)}"

    # 카테고리 ID 변환
    category_name = metadata.get('category', '소프트웨어')
    category_id = CATEGORY_MAP.get(category_name, 86)  # 기본값: 소프트웨어

    # 페이로드 구성
    payload = {
        "external_id": metadata.get('created_at', datetime.now().isoformat()),
        "title": article_data.get('title', ''),
        "body": full_content,
        "category_id": category_id,
        "tags": metadata.get('tags', []),
        "related_keywords": metadata.get('related_keywords', []),
        "status": "draft",  # 항상 초안으로 저장
        "excerpt": metadata.get('excerpt', metadata.get('요약', ''))
    }

    # API 호출
    endpoint = f"{HOMEPAGE_API_URL}/custom-api/v1/create-post"
    headers = {
        "Content-Type": "application/json",
        "X-API-Key": HOMEPAGE_API_KEY
    }

    print(f"  [1/2] WordPress API 호출 중...")
    print(f"  → Endpoint: {endpoint}")

    try:
        response = requests.post(
            endpoint,
            json=payload,
            headers=headers,
            timeout=30
        )

        if response.status_code in [200, 201]:
            result = response.json()
            print(f"  → 업로드 성공!")

            # 배포 리포트 기록
            report_entry = f"""
[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]
제목: {article_data.get('title', '')}
카테고리: {category_name}
상태: draft
응답: {response.status_code}
---
"""
            with open(DEPLOYMENT_REPORT, 'a', encoding='utf-8') as f:
                f.write(report_entry)

            return {
                "success": True,
                "status_code": response.status_code,
                "response": result,
                "title": article_data.get('title', '')
            }
        else:
            print(f"  → 업로드 실패: {response.status_code}")
            print(f"  → 응답: {response.text[:500]}")
            return {
                "success": False,
                "status_code": response.status_code,
                "error": response.text
            }

    except Exception as e:
        print(f"[ERROR] WordPress 업로드 실패: {e}")
        return {
            "success": False,
            "error": str(e)
        }


if __name__ == "__main__":
    # 테스트
    test_article = {
        "article_data": {
            "title": "테스트 기사 제목",
            "lead": "이것은 테스트 리드입니다.",
            "body": "## 본문\n\n테스트 본문 내용입니다."
        },
        "metadata": {
            "category": "인공지능",
            "tags": ["AI", "테스트"],
            "related_keywords": ["인공지능"],
            "excerpt": "테스트 요약"
        }
    }
    result = publish_to_wordpress(test_article)
    print(json.dumps(result, ensure_ascii=False, indent=2))
