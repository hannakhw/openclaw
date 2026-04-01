from news_curator.db import get_connection
conn = get_connection()
conn.row_factory = None
cursor = conn.cursor()
cursor.execute("SELECT id, title, published_at, status FROM xfast_posts WHERE status='in_progress'")
for r in cursor.fetchall():
    print(f'{r[0][:12]} | pub:{r[2]} | {r[3]} | {r[1][:60]}')

# Also check the 03/18 approved articles
cursor.execute("SELECT id, title, published_at, status FROM xfast_posts WHERE published_at > '2026-03-18' AND status IN ('approved','in_progress','scanned')")
for r in cursor.fetchall():
    print(f'{r[0][:12]} | pub:{r[2]} | {r[3]} | {r[1][:60]}')
conn.close()
