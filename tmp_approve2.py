from news_curator.db import get_connection
import datetime

conn = get_connection()
cursor = conn.cursor()
now = datetime.datetime.now().isoformat()
cursor.execute("UPDATE xfast_posts SET status='approved', approved_at=? WHERE id LIKE '8b8a440eee0b%' AND status='scanned'", (now,))
print(f'Approved: {cursor.rowcount}')
conn.commit()
conn.close()
