import sqlite3
import os

# Check if database exists and what tables it has
db_path = 'backend/events.db'
schema_path = 'backend/schema.sql'

if os.path.exists(db_path):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [row[0] for row in cursor.fetchall()]
    print(f"Existing tables: {tables}")
    conn.close()
    
    if not tables or 'events' not in tables:
        print("\nDatabase exists but tables are missing. Initializing schema...")
        conn = sqlite3.connect(db_path)
        with open(schema_path, 'r') as f:
            schema_sql = f.read()
        conn.executescript(schema_sql)
        conn.commit()
        conn.close()
        print("Schema initialized successfully!")
    else:
        print("\nDatabase has required tables.")
else:
    print(f"Database file not found at {db_path}")
