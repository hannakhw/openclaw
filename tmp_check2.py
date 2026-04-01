from news_curator.db import get_connection
conn = get_connection()
conn.row_factory = None
cursor = conn.cursor()
cursor.execute("SELECT id, title, status FROM xfast_posts WHERE title LIKE '%Toyota%' OR title LIKE '%solar%'")
for r in cursor.fetchall():
    print(f'{r[0]} | {r[2]} | {r[1][:60]}')

# Also check remaining scanned
cursor.execute("SELECT id, title, status FROM xfast_posts WHERE status='scanned'")
for r in cursor.fetchall():
    print(f'{r[0]} | {r[2]} | {r[1][:60]}')
conn.close()
