"""X (Twitter) 포스트 드래프트 및 게시 모듈"""

import os
from typing import Dict, Optional, List
from dotenv import load_dotenv

load_dotenv()

# X API 인증 정보
X_API_KEY = os.getenv("X_API_KEY")
X_API_SECRET = os.getenv("X_API_SECRET")
X_ACCESS_TOKEN = os.getenv("X_ACCESS_TOKEN")
X_ACCESS_TOKEN_SECRET = os.getenv("X_ACCESS_TOKEN_SECRET")

# t.co 단축 URL은 항상 23자
TCO_URL_LENGTH = 23
X_MAX_LENGTH = 280


def validate_x_post_length(post_text: str) -> tuple:
    """X 포스트 길이 계산 (글자수 제한 없음, 참고용 카운트만 반환)

    Returns:
        (is_valid: bool, char_count: int) — 항상 True + 글자 수
    """
    char_count = len(post_text)
    return (True, char_count)


def save_x_draft(article_id: str, post_text: str):
    """DB에 X 포스트 초안 저장"""
    from . import db
    db.update_article_x_draft(article_id, post_text)


def get_x_draft(article_id: str) -> Optional[str]:
    """DB에서 X 포스트 초안 읽기"""
    from . import db
    article = db.get_article_full(article_id)
    if article:
        return article.get("x_post_text")
    return None


def post_to_x(post_text: str) -> Dict:
    """X API v2로 트윗 게시 (OAuth 1.0a)

    Returns:
        {"success": True, "tweet_id": "..."} 또는
        {"success": False, "error": "..."}
    """
    if not all([X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET]):
        return {
            "success": False,
            "error": ".env에 X API 키가 설정되지 않았습니다. "
                     "X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET를 확인하세요."
        }

    try:
        from requests_oauthlib import OAuth1Session
    except ImportError:
        return {
            "success": False,
            "error": "requests-oauthlib 패키지가 필요합니다: pip install requests-oauthlib"
        }

    oauth = OAuth1Session(
        X_API_KEY,
        client_secret=X_API_SECRET,
        resource_owner_key=X_ACCESS_TOKEN,
        resource_owner_secret=X_ACCESS_TOKEN_SECRET,
    )

    try:
        response = oauth.post(
            "https://api.x.com/2/tweets",
            json={"text": post_text},
        )

        if response.status_code == 201:
            data = response.json()
            tweet_id = data.get("data", {}).get("id", "")
            return {"success": True, "tweet_id": tweet_id}
        elif response.status_code == 401:
            return {"success": False, "error": "인증 실패 (401). .env의 X API 키를 확인하세요."}
        elif response.status_code == 402:
            return {"success": False, "error": "API 크레딧 소진 (402). X 무료 플랜 월 한도를 초과했습니다. 크레딧 리셋 후 재시도하세요."}
        elif response.status_code == 403:
            return {"success": False, "error": "권한 부족 (403). X 앱의 쓰기 권한을 확인하고 Access Token을 재생성하세요."}
        elif response.status_code == 429:
            return {"success": False, "error": "요청 한도 초과 (429). 잠시 후 재시도하세요."}
        else:
            return {"success": False, "error": f"X API 오류 ({response.status_code}): {response.text[:200]}"}

    except Exception as e:
        return {"success": False, "error": f"X API 요청 실패: {e}"}
