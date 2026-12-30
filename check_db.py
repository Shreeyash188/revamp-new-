import psycopg2, os
from dotenv import load_dotenv
load_dotenv()

db_url = os.getenv('DATABASE_URL').replace('postgresql+asyncpg://', 'postgresql://')
conn = psycopg2.connect(db_url)
cur = conn.cursor()
cur.execute("UPDATE repositories SET last_scan_commit_sha = NULL, last_commit_sha = NULL WHERE owner='Mitesh0710' AND name='WebGoat'")
conn.commit()
print('Done:', cur.rowcount)
conn.close()