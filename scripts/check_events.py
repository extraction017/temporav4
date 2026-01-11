import sqlite3
import os

# Get project root directory
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(project_root)

conn = sqlite3.connect('backend/events.db')
cursor = conn.cursor()
cursor.execute('SELECT COUNT(*) FROM events')
count = cursor.fetchone()[0]
print(f'Total events: {count}')

cursor.execute('SELECT title, start_time, end_time FROM events LIMIT 5')
events = cursor.fetchall()
print('\nSample events:')
for event in events:
    print(f'  - {event[0]}: {event[1]} to {event[2]}')
conn.close()
