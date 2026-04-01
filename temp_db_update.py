from news_curator import db
import hashlib

# 1. 메인 DB에 기사 레코드 생성
conn = db.get_connection()
xf = conn.execute('SELECT * FROM xfast_posts WHERE id=?', ('565765e38025',)).fetchone()
url = xf['url']
title = 'MS·엔비디아, AI로 원전 건설 앞당긴다'
new_id = hashlib.md5((title + url).encode()).hexdigest()[:12]
conn.close()

db.ensure_article_exists(new_id, {
    "url": url,
    "title": title,
    "source": "Tom's Hardware",
    "score": 6,
    "category": "에너지",
    "status": "approved"
})

# 2. 기사 작성 완료 (MD/JSON 경로)
db.update_article_written(
    new_id,
    "articles/2026-03-26-MS-엔비디아-AI-원전건설-가속-파트너십.md",
    "articles/2026-03-26-MS-엔비디아-AI-원전건설-가속-파트너십.json"
)

# 3. 출처 저장
db.save_article_sources(new_id, [
    {"url": "https://www.tomshardware.com/tech-industry/microsoft-and-nvidia-launch-ai-tools-to-speed-up-nuclear-power-plant-permitting-and-construction", "title": "Tom's Hardware", "type": "original"},
    {"url": "https://www.microsoft.com/en-us/industry/blog/energy-and-resources/2026/03/24/ai-for-nuclear-energy-powering-an-intelligent-resilient-future/", "title": "Microsoft Blog", "type": "primary"},
    {"url": "https://www.theregister.com/2026/03/25/microsoft_nvidia_ai_nuclear/", "title": "The Register", "type": "additional"},
    {"url": "https://interestingengineering.com/energy/microsoft-nvidia-unite-to-create-digital-ecosystem-for-accelerating-nuclear-reactor-deployment", "title": "Interesting Engineering", "type": "additional"},
    {"url": "https://www.axios.com/2026/03/24/microsoft-nvidia-ai-nuclear-energy-plants", "title": "Axios", "type": "additional"},
])

# 4. Published 상태 업데이트
db.update_article_published(new_id)

# xfast_origin_id 연결
conn = db.get_connection()
conn.execute("UPDATE processed_news SET xfast_origin_id=? WHERE id=?", ('565765e38025', new_id))
conn.execute("UPDATE xfast_posts SET promoted_to_website=? WHERE id='565765e38025'", (new_id,))
conn.commit()
conn.close()

print(f"Article ID: {new_id}")
print("DB update complete")

art = db.get_article_full(new_id)
print(f"Status: {art['status']}, MD: {art['md_path']}, JSON: {art['json_path']}")
