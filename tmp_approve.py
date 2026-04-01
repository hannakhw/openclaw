from news_curator.db import get_connection
import datetime

conn = get_connection()
cursor = conn.cursor()

# Approve 3 most relevant articles from today's scan
ids_to_approve = [
    '6d9ea0f2f905',  # Nvidia networking multibillion
    '05f43a7588ee',  # H200s China Groq
    '77024fef8463',  # Nvidia Vera CPU
    '4e25d5261dfc',  # Gemini Google Workspace
    '5f293561e51f',  # GM-LG EV batteries
    '8b8a440eee0b',  # Toyota solar farm
    '2c569bd114e1',  # FBI location data
]

now = datetime.datetime.now().isoformat()
count = 0
for aid in ids_to_approve:
    cursor.execute("UPDATE xfast_posts SET status='approved', approved_at=? WHERE id LIKE ? AND status='scanned'", (now, f'{aid}%'))
    if cursor.rowcount > 0:
        count += 1
        print(f'Approved: {aid}')

conn.commit()
print(f'Total approved: {count}')
conn.close()
