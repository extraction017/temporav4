import sqlite3
from datetime import datetime, timedelta

import insights


def test_generate_insights_uses_configured_database_by_default(tmp_path, monkeypatch):
    database_path = tmp_path / "events.db"
    connection = sqlite3.connect(database_path)
    connection.execute(
        """
        CREATE TABLE events (
            start_time TEXT, end_time TEXT, category TEXT, priority TEXT,
            type TEXT, title TEXT
        )
        """
    )
    start = datetime.now() - timedelta(days=1)
    connection.execute(
        "INSERT INTO events VALUES (?, ?, 'Work', 'high', 'event', 'Planning')",
        (start.isoformat(), (start + timedelta(hours=1)).isoformat()),
    )
    connection.commit()
    connection.close()
    monkeypatch.setattr(insights, "DB_FILE", str(database_path))

    result = insights.generate_insights()

    assert result["category_balance"]["categories"]["Work"]["count"] == 1
    assert result["category_balance"]["total_hours"] == 1.0
