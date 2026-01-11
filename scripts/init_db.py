import sqlite3
import os
import sys

# Get project root directory
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(project_root)

# Check if database exists and what tables it has
db_path = 'backend/scheduling.db'
schema_path = 'backend/schema.sql'

if os.path.exists(db_path):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [row[0] for row in cursor.fetchall()]
    print(f"Existing tables: {tables}")
    
    # Check if new tables exist
    new_tables = ['score_history', 'goals']
    missing_tables = [t for t in new_tables if t not in tables]
    
    if missing_tables:
        print(f"\nMissing tables: {missing_tables}")
        print("Adding new tables...")
        with open(schema_path, 'r') as f:
            schema_sql = f.read()
        conn.executescript(schema_sql)
        conn.commit()
        print("New tables added successfully!")
    else:
        print("\nAll required tables exist.")
    
    conn.close()
    
else:
    print(f"Database file not found at {db_path}")
    print("Creating new database...")
    conn = sqlite3.connect(db_path)
    with open(schema_path, 'r') as f:
        schema_sql = f.read()
    conn.executescript(schema_sql)
    conn.commit()
    conn.close()
    print("Database created successfully!")

