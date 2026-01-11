import sqlite3
import os

# Get project root directory
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(project_root)

conn = sqlite3.connect('backend/events.db')
cursor = conn.cursor()

# Create event_templates table
cursor.execute('''
    CREATE TABLE IF NOT EXISTS event_templates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER DEFAULT 1,
        
        -- Template metadata
        name TEXT NOT NULL,
        description TEXT,
        
        -- Event properties
        title TEXT NOT NULL,
        priority TEXT NOT NULL DEFAULT 'medium' CHECK(priority IN ('high', 'medium', 'low')),
        category TEXT NOT NULL DEFAULT 'Personal' CHECK(category IN ('Work', 'Meeting', 'Personal', 'Recreational', 'Meal')),
        duration INTEGER NOT NULL,
        notes TEXT,
        
        -- Usage tracking
        use_count INTEGER DEFAULT 0,
        last_used TEXT,
        
        -- Metadata
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
''')

# Create indexes
cursor.execute('CREATE INDEX IF NOT EXISTS idx_templates_user ON event_templates(user_id)')
cursor.execute('CREATE INDEX IF NOT EXISTS idx_templates_name ON event_templates(name)')

conn.commit()
conn.close()

print('event_templates table created successfully')
