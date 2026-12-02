from datetime import datetime, timedelta

import pytest

from app import app
from database import db
from utils.datetime_utils import schedule_now


@pytest.mark.parametrize("route", ["/dev/clear-all-events", "/dev/generate-test-data"])
def test_obsolete_development_mutations_are_unavailable(route):
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Keep this task"}).get_json()

    assert client.post(route, json={}).status_code == 404
    assert client.get(f"/tasks/{task['id']}").get_json() == task


@pytest.mark.parametrize(("method", "route", "payload"), [
    ("POST", "/events", []),
    ("POST", "/events", {"type": [], "title": "Event", "priority": "high"}),
    ("POST", "/validate-event", {"event": "not an event"}),
    ("POST", "/tasks", {"title": ["Unexpected"], "duration": 30}),
    ("POST", "/tasks", {"title": "Task", "priority": []}),
    ("POST", "/tasks", {"title": "Task", "duration": 30.5}),
    ("POST", "/tasks", {"title": "Task", "preferred_time": "invalid"}),
    ("POST", "/tasks/1/schedule", {"locked": "false"}),
    ("POST", "/tasks/1/complete", {"actual_duration": True}),
    ("POST", "/planning/preview", []),
    ("PUT", "/preferences", {"availability": []}),
    ("PUT", "/preferences", {"availability": [[["18:00", "17:00"]]] * 7}),
    ("PUT", "/preferences", {"round_to_minutes": 5.0}),
    ("POST", "/templates", {"name": "Bad", "title": "Template", "priority": "high",
                           "category": "Work", "duration": 0}),
])
def test_invalid_mutation_payloads_return_controlled_errors(method, route, payload):
    response = app.test_client().open(route, method=method, json=payload)

    assert response.status_code == 400
    assert response.get_json()["error"]


def test_optional_preview_body_distinguishes_missing_and_malformed_json():
    client = app.test_client()

    assert client.post("/planning/preview").status_code == 200
    broken = client.post("/planning/preview", data="{", content_type="application/json")
    assert broken.status_code == 400
    assert broken.get_json()["error"]


def test_partial_preference_updates_preserve_other_fields():
    client = app.test_client()

    assert client.put("/preferences", json={"sleep_start": "22:30"}).status_code == 200
    changed = client.put("/preferences", json={"round_to_minutes": 15})

    assert changed.get_json()["preferences"]["sleep_start"] == "22:30"
    assert client.get("/preferences").get_json() == changed.get_json()["preferences"]


def test_template_preflight_uses_the_local_origin_allowlist():
    response = app.test_client().options("/templates", headers={
        "Origin": "https://unrelated.invalid",
        "Access-Control-Request-Method": "POST",
    })

    assert "Access-Control-Allow-Origin" not in response.headers


def test_time_edit_compares_the_original_interval_before_writing():
    client = app.test_client()
    start = (schedule_now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    times = [(start + timedelta(hours=index)).isoformat() for index in range(4)]
    event = client.post("/events", json={
        "title": "Commitment", "priority": "high", "start": times[0], "end": times[1],
    }).get_json()
    uri = f"/events/{event['id']}"
    expected = {"expected_start": times[0], "expected_end": times[1]}

    assert client.put(uri, json={**expected, "start": times[1], "end": times[2]}).status_code == 200
    assert client.put(uri, json={**expected, "start": times[2], "end": times[3]}).status_code == 409
    assert db.get_event_by_id(event["id"])["start"] == times[1]
    assert client.post("/undo").status_code == 200
    assert db.get_event_by_id(event["id"])["start"] == times[0]


def test_fixed_event_time_rejects_nonexistent_berlin_endpoints():
    response = app.test_client().post("/events", json={
        "title": "DST gap", "priority": "high",
        "start": "2099-03-29T02:25:00", "end": "2099-03-29T04:30:00",
    })

    assert response.status_code == 400
    assert "Nonexistent local time" in response.get_json()["error"]


def test_event_creation_undo_and_deletion_cannot_remove_a_locked_commitment():
    client = app.test_client()
    start = schedule_now() + timedelta(days=1)
    event = client.post("/events", json={
        "title": "Locked commitment", "priority": "high", "locked": True,
        "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat(),
    }).get_json()

    assert client.delete(f"/events/{event['id']}").status_code == 409
    assert client.post("/undo").status_code == 409
    assert db.get_event_by_id(event["id"])["locked"]


def test_undoing_event_metadata_preserves_a_later_lock():
    client = app.test_client()
    start = schedule_now() + timedelta(days=1)
    event = client.post("/events", json={
        "title": "Original title", "priority": "high", "start": start.isoformat(),
        "end": (start + timedelta(hours=1)).isoformat(),
    }).get_json()
    uri = f"/events/{event['id']}"
    assert client.put(uri, json={"title": "Edited title"}).status_code == 200
    assert client.post(f"{uri}/lock").status_code == 200

    assert client.post("/undo").status_code == 200
    restored = db.get_event_by_id(event["id"])
    assert restored["title"] == "Original title"
    assert restored["locked"]


def test_cancelled_task_cannot_be_completed():
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Cancelled work"}).get_json()
    uri = f"/tasks/{task['id']}"

    assert client.post(f"{uri}/cancel").status_code == 200
    assert client.post(f"{uri}/complete").status_code == 400
    assert client.get(uri).get_json()["status"] == "cancelled"


def test_stale_undo_cannot_revert_a_newer_action_from_another_domain():
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Keep task"}).get_json()
    status = client.get("/history/undo-status").get_json()
    start = schedule_now() + timedelta(days=1)
    event = client.post("/events", json={
        "title": "Keep event", "priority": "high", "start": start.isoformat(),
        "end": (start + timedelta(hours=1)).isoformat(),
    }).get_json()

    assert client.post("/undo", json={"operation_id": status["last_operation"]["id"]}).status_code == 409
    assert client.get(f"/tasks/{task['id']}").status_code == 200
    assert db.get_event_by_id(event["id"]) is not None


def test_weekly_statistics_clip_events_at_berlin_week_boundaries(monkeypatch):
    monkeypatch.setattr("routes.statistics_routes.schedule_now", lambda **_: datetime(2026, 12, 2, 15))
    for title, start, end in [
        ("From last week", "2026-11-29T23:30", "2026-11-30T00:30"),
        ("On Monday", "2026-11-30T09:00", "2026-11-30T10:00"),
        ("Into next week", "2026-12-06T23:00", "2026-12-07T01:00"),
    ]:
        db.create_event({
            "title": title, "start": start, "end": end,
            "priority": "medium", "type": "event", "category": "Work",
        })

    result = app.test_client().get("/statistics").get_json()

    assert result["week_start"] == "2026-11-30T00:00:00"
    assert result["week_end"] == "2026-12-07T00:00:00"
    assert result["summary"]["work_and_meeting_hours"] == 2.5
    assert result["daily_breakdown"]["Monday"]["duration"] == 90
    assert result["daily_breakdown"]["Sunday"]["duration"] == 60
