from datetime import datetime, timedelta

import pytest

from app import app
from utils.datetime_utils import get_schedule_timezone, local_datetime_to_utc


def _commitment(client, name, start, end):
    response = client.post("/events", json={
        "title": name, "type": "event", "priority": "medium", "start": start, "end": end,
    })
    assert response.status_code == 201


def test_review_respects_neighbors_at_both_ends_of_the_week(monkeypatch):
    now = datetime.fromisoformat("2026-12-07T00:00")
    monkeypatch.setattr("routes.statistics_routes.schedule_now", lambda **_: now)
    zone = get_schedule_timezone()
    monkeypatch.setattr("routes.event_routes.schedule_now", lambda **_: now.replace(tzinfo=zone) - timedelta(days=1))
    client = app.test_client()
    assert client.put("/preferences", json={
        "availability": [[["00:00", "01:00"]], [], [], [], [], [], [["23:00", "23:55"]]],
        "sleep_start": "03:00", "sleep_end": "04:00", "transition_minutes": 20,
    }).status_code == 200
    _commitment(client, "Prior Sunday", "2026-12-06T23:30", "2026-12-06T23:55")
    _commitment(client, "Next Monday", "2026-12-14T00:05", "2026-12-14T00:30")
    daily = client.get("/day-review").json
    assert daily["events"] == []
    opening = local_datetime_to_utc("2026-12-07T00:15").isoformat()
    assert daily["capacity"] == {"minutes": 45, "next_opening": opening}
    weekly = client.get("/statistics").json
    assert weekly["summary"]["total_events"] == 0
    assert weekly["capacity"] == {"minutes": 90, "next_opening": opening}


@pytest.mark.parametrize("day,previous,minutes", [
    ("2026-03-29", "2026-03-28", 215),
    ("2026-10-25", "2026-10-24", 335),
])
def test_review_capacity_uses_elapsed_time_across_dst(day, previous, minutes, monkeypatch):
    now = datetime.fromisoformat(f"{day}T00:00")
    monkeypatch.setattr("routes.statistics_routes.schedule_now", lambda **_: now)
    zone = get_schedule_timezone()
    monkeypatch.setattr("routes.event_routes.schedule_now", lambda **_: now.replace(tzinfo=zone) - timedelta(days=1))
    client = app.test_client()
    assert client.put("/preferences", json={
        "availability": [[], [], [], [], [], [], [["00:00", "05:00"]]],
        "sleep_start": "06:00", "sleep_end": "07:00", "transition_minutes": 30,
    }).status_code == 200
    _commitment(client, "Ends before midnight", f"{previous}T23:00", f"{previous}T23:55")
    review = client.get("/day-review").json
    assert review["events"] == []
    assert review["capacity"] == {"minutes": minutes, "next_opening": local_datetime_to_utc(f"{day}T00:25").isoformat()}


def test_review_matches_workload_and_respects_the_missed_block_transition(monkeypatch):
    zone = get_schedule_timezone()
    now = datetime(2026, 12, 7, 8, tzinfo=zone)
    for module in ("task_service", "routes.statistics_routes"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: now)
    client = app.test_client()
    assert client.put("/preferences", json={
        "availability": [[["09:00", "13:00"]], [["09:00", "13:00"]], [], [], [], [], []],
    }).status_code == 200
    blocks = []
    for start in ("09:00", "10:00", "10:30"):
        task = client.post("/tasks", json={"title": start, "duration": 30}).json
        response = client.post(f"/tasks/{task['id']}/schedule", json={"start": f"2026-12-07T{start}"})
        assert response.status_code == 200
        blocks.append((task["id"], response.json["allocations"][0]["id"]))
    now = datetime(2026, 12, 7, 11, 5, tzinfo=zone)
    for pair, outcome in ((blocks[0], "completed"), (blocks[2], "missed")):
        assert client.put(f"/tasks/{pair[0]}/allocations/{pair[1]}/report", json={"outcome": outcome}).status_code == 200
    assert client.put("/preferences", json={"daily_work_minutes": 80, "transition_minutes": 15}).status_code == 200
    today = client.get("/day-review").json
    assert today["capacity"] == {"minutes": 20, "next_opening": local_datetime_to_utc("2026-12-07T11:15").isoformat()}
    assert today["work"]["unconfirmed_blocks"] == 1 and today["work"]["missed_blocks"] == 1
    assert client.get("/statistics").json["capacity"]["minutes"] == 100
    assert client.put("/preferences", json={"daily_work_minutes": 60}).status_code == 200
    assert client.get("/day-review").json["capacity"] == {"minutes": 0, "next_opening": None}
    assert client.get("/statistics").json["capacity"] == {
        "minutes": 60, "next_opening": local_datetime_to_utc("2026-12-08T09:00").isoformat(),
    }
