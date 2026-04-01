from news_curator.db import get_connection
import datetime

conn = get_connection()
cursor = conn.cursor()
now = datetime.datetime.now().isoformat()

# Toyota is already in processing, just need to approve fresh ones
ids = [
    '7c9e26a4dc68',  # Jensen Huang $1 trillion AI hardware
    'cbdfbd8ffacc',  # Hyundai Kia NVIDIA partnership
    'f7d806f4ec2c',  # Micron HBM4 for Nvidia Vera
]
for aid in ids:
    cursor.execute("UPDATE xfast_posts SET status='approved', approved_at=? WHERE id=? AND status='scanned'", (now, aid))
    if cursor.rowcount > 0:
        print(f'Approved: {aid}')

conn.commit()
conn.close()
