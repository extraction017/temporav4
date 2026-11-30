import json
import sqlite3
from datetime import date, timedelta

import score_history


def test_record_daily_scores_uses_calculator_result_shape(tmp_path, monkeypatch):
    database_path = tmp_path / "events.db"
    connection = sqlite3.connect(database_path)
    connection.executescript(
        """
        CREATE TABLE events (
            id INTEGER PRIMARY KEY, title TEXT, priority TEXT, type TEXT,
            category TEXT, start_time TEXT, end_time TEXT, locked INTEGER,
            parent_id INTEGER, duration INTEGER, frequency INTEGER,
            earliest_start TEXT, deadline TEXT, preferred_time TEXT, notes TEXT,
            created_at TEXT, updated_at TEXT
        );
        CREATE TABLE user_preferences (
            id INTEGER PRIMARY KEY, user_id INTEGER, sleep_start TEXT,
            sleep_end TEXT, work_start TEXT, work_end TEXT, round_to_minutes INTEGER
        );
        INSERT INTO user_preferences VALUES (1, 1, '23:00', '07:00', '09:00', '18:00', 5);
        CREATE TABLE score_history (
            date TEXT UNIQUE, health_score INTEGER, productivity_score INTEGER,
            health_breakdown TEXT, productivity_breakdown TEXT, recorded_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    connection.close()
    monkeypatch.setattr(score_history, "DB_FILE", str(database_path))

    result = score_history.record_daily_scores("2026-12-01")

    assert result["health_score"] == 0
    assert result["productivity_score"] == 0
    connection = sqlite3.connect(database_path)
    row = connection.execute(
        "SELECT health_breakdown, productivity_breakdown FROM score_history"
    ).fetchone()
    connection.close()
    assert json.loads(row[0])["work_life"] == 0
    assert json.loads(row[1])["block_structure"] == 0


def test_score_history_and_goals_use_configured_database_by_default(tmp_path, monkeypatch):
    database_path = tmp_path / "events.db"
    connection = sqlite3.connect(database_path)
    connection.executescript(
        """
        CREATE TABLE score_history (
            date TEXT, health_score INTEGER, productivity_score INTEGER,
            health_breakdown TEXT, productivity_breakdown TEXT, recorded_at TEXT
        );
        CREATE TABLE goals (
            id INTEGER, type TEXT, target_value INTEGER, current_value INTEGER,
            start_date TEXT, target_date TEXT, title TEXT, description TEXT,
            achieved INTEGER, achieved_at TEXT, created_at TEXT
        );
        """
    )
    connection.execute(
        "INSERT INTO score_history VALUES (?, 72, 81, '{}', '{}', CURRENT_TIMESTAMP)",
        (date.today().isoformat(),),
    )
    connection.execute(
        "INSERT INTO goals VALUES (1, 'health', 90, 72, ?, ?, 'Reach 90', '', 0, NULL, CURRENT_TIMESTAMP)",
        (date.today().isoformat(), (date.today() + timedelta(days=7)).isoformat()),
    )
    connection.commit()
    connection.close()
    monkeypatch.setattr(score_history, "DB_FILE", str(database_path))

    history = score_history.get_score_history()
    goals = score_history.get_goals()

    assert history[0]["health_score"] == 72
    assert goals[0]["title"] == "Reach 90"
    assert score_history.delete_goal(goals[0]["id"])
    assert score_history.get_goals() == []
    assert not score_history.delete_goal(goals[0]["id"])


def test_delete_goal_route_uses_configured_database(tmp_path, monkeypatch):
    database_path = tmp_path / "events.db"
    connection = sqlite3.connect(database_path)
    connection.execute("CREATE TABLE goals (id INTEGER PRIMARY KEY, title TEXT)")
    connection.execute("INSERT INTO goals VALUES (42, 'Temporary goal')")
    connection.commit()
    connection.close()
    monkeypatch.setattr(score_history, "DB_FILE", str(database_path))

    from app import app

    client = app.test_client()
    response = client.delete("/goals/42")

    assert response.status_code == 200
    assert response.get_json()["goal_id"] == 42
    assert client.delete("/goals/42").status_code == 404
