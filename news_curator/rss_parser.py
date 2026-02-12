"""RSS 피드 파싱 모듈"""

import feedparser
import yaml
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional
import hashlib


def load_feeds_config() -> Dict:
    """feeds.yaml 설정 로드"""
    config_path = Path(__file__).parent / "feeds.yaml"
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def generate_article_id(url: str) -> str:
    """URL 기반 고유 ID 생성"""
    return hashlib.md5(url.encode()).hexdigest()[:12]


def parse_published_date(entry) -> Optional[datetime]:
    """RSS 엔트리에서 발행일 파싱"""
    date_fields = ['published_parsed', 'updated_parsed', 'created_parsed']

    for field in date_fields:
        if hasattr(entry, field) and getattr(entry, field):
            try:
                time_struct = getattr(entry, field)
                return datetime(*time_struct[:6])
            except:
                continue
    return None


def fetch_feed(feed_url: str, feed_name: str, category: str) -> List[Dict]:
    """단일 RSS 피드에서 기사 수집"""
    articles = []

    try:
        feed = feedparser.parse(feed_url)

        for entry in feed.entries:
            url = entry.get('link', '')
            if not url:
                continue

            title = entry.get('title', 'No Title')
            summary = entry.get('summary', entry.get('description', ''))[:500]
            published = parse_published_date(entry)

            articles.append({
                'id': generate_article_id(url),
                'url': url,
                'title': title,
                'summary': summary,
                'source': feed_name,
                'category': category,
                'published_at': published.isoformat() if published else None,
                'collected_at': datetime.now().isoformat()
            })

    except Exception as e:
        print(f"[ERROR] Failed to fetch {feed_name}: {e}")

    return articles


def fetch_all_feeds(hours: int = 24) -> List[Dict]:
    """모든 RSS 피드에서 기사 수집"""
    config = load_feeds_config()
    all_articles = []
    cutoff_time = datetime.now() - timedelta(hours=hours)

    print(f"[INFO] Fetching articles from {len(config['feeds'])} feeds...")

    for feed_info in config['feeds']:
        articles = fetch_feed(
            feed_url=feed_info['url'],
            feed_name=feed_info['name'],
            category=feed_info['category']
        )

        # 시간 필터링
        for article in articles:
            if article['published_at']:
                pub_time = datetime.fromisoformat(article['published_at'])
                if pub_time >= cutoff_time:
                    all_articles.append(article)
            else:
                # 발행일 없으면 일단 포함
                all_articles.append(article)

    print(f"[INFO] Collected {len(all_articles)} articles from last {hours} hours")
    return all_articles


if __name__ == "__main__":
    # 테스트
    articles = fetch_all_feeds(hours=24)
    for a in articles[:5]:
        print(f"- {a['source']}: {a['title'][:50]}...")
