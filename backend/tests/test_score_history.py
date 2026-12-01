import json
from datetime import date, timedelta

import score_history
from database import db


def test_record_daily_scores_uses_calculator_result_shape():
    result = score_history.record_daily_scores("2026-12-01")

    assert result["health_score"] == 0
    assert result["productivity_score"] == 0
    with db.get_connection() as connection:
        row = connection.execute(
            "SELECT health_breakdown, productivity_breakdown FROM score_history"
        ).fetchone()
    assert json.loads(row[0])["work_life"] == 0
    assert json.loads(row[1])["block_structure"] == 0


def test_score_history_and_goals_use_the_isolated_database():
    score_history.record_daily_scores(date.today().isoformat())
    goal = score_history.create_goal(
        "health",
        90,
        "Reach 90",
        (date.today() + timedelta(days=7)).isoformat(),
    )

    history = score_history.get_score_history()
    goals = score_history.get_goals()

    assert history[0]["health_score"] == 0
    assert goals[0]["title"] == "Reach 90"
    assert score_history.delete_goal(goal["id"])
    assert score_history.get_goals() == []
    assert not score_history.delete_goal(goal["id"])


def test_delete_goal_route_uses_the_isolated_database():
    with db.get_connection() as connection:
        connection.execute(
            "INSERT INTO goals (id, type, target_value, start_date, target_date, title) "
            "VALUES (42, 'custom', 1, '2026-11-30', '2026-12-01', 'Temporary goal')"
        )

    from app import app

    client = app.test_client()
    response = client.delete("/goals/42")

    assert response.status_code == 200
    assert response.get_json()["goal_id"] == 42
    assert client.delete("/goals/42").status_code == 404
