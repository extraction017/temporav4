import pytest

from app import app
from backup import BACKUP_LIMIT
from database import db


@pytest.mark.parametrize("headers,status", [
    ({"Origin": "https://unexpected.invalid"}, 403),
    ({"Origin": "null"}, 403),
    ({"Host": "unexpected.invalid:5000"}, 400),
])
def test_local_request_boundary_blocks_mutations(headers, status):
    client = app.test_client()
    response = client.post("/tasks", json={"title": "Test task", "duration": 30}, headers=headers)
    assert response.status_code == status
    assert not client.get("/tasks").json


def test_local_frontend_can_mutate_and_receives_security_headers():
    client = app.test_client()
    origin = "http://localhost:5173"
    result = client.post("/tasks", json={"title": "Read <b>literally</b>", "duration": 30}, headers={"Origin": origin})
    assert result.status_code == 201
    assert result.headers["Access-Control-Allow-Origin"] == origin
    assert result.headers["Cache-Control"] == "no-store"
    assert result.headers["X-Content-Type-Options"] == "nosniff"
    assert result.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in result.headers["Content-Security-Policy"]
    assert client.get("/tasks").json[0]["title"] == "Read <b>literally</b>"


def test_invalid_payloads_are_rejected_before_task_mutation():
    client = app.test_client()
    assert client.post("/tasks", data="{", content_type="application/json").status_code == 400
    assert client.post("/tasks", json=[{}]).status_code == 400
    assert client.post("/tasks", data='{"title":"Test"}', content_type="text/plain").status_code == 415
    assert client.post("/tasks", data=b" " * (256 * 1024 + 1), content_type="application/json").status_code == 413
    assert client.post("/backup/validate", data=b" " * (BACKUP_LIMIT + 1), content_type="application/json").status_code == 413
    assert not client.get("/tasks").json


def test_legacy_analysis_routes_reject_invalid_or_excessive_inputs():
    client = app.test_client()
    assert client.get("/health-score?week_offset=invalid").status_code == 400
    assert client.post("/score-impact", json={"event": []}).status_code == 400
    assert client.post("/scores/backfill", json={"days_back": "60"}).status_code == 400
    assert client.post("/insights/refresh", json={"days_back": 366}).status_code == 400


def test_reading_legacy_goal_progress_does_not_mutate_state():
    client = app.test_client()
    result = client.post("/goals", json={
        "type": "health", "target_value": 50, "title": "Saved goal", "target_date": "2099-01-03",
    })
    assert result.status_code == 201
    with db.get_connection() as conn:
        conn.execute("INSERT INTO score_history (date, health_score, productivity_score) VALUES ('2099-01-01', 80, 20)")
    path = f'/goals/{result.json["goal"]["id"]}/progress'
    assert client.get(path).json["progress"]["current_value"] == 80
    assert client.get("/goals").json["goals"][0]["current_value"] == 0
    assert client.post(path, headers={"Origin": "https://unexpected.invalid"}).status_code == 403
    assert client.post(path).status_code == 200
    assert not client.get("/goals").json["goals"]
