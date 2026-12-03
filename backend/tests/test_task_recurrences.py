from datetime import datetime

import pytest

from app import app
from database import db


@pytest.fixture
def calendar(monkeypatch):
    clock = [datetime(2027, 1, 11, 8)]
    for module in ("task_service", "planning_engine"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: clock[0])
    return app.test_client(), clock


def repeat(client, **options):
    response = client.post("/task-recurrences", json={"title": "Practice", "start_date": "2027-01-11", **options})
    assert response.status_code == 201
    return response.get_json()


def apply(client, plan):
    return client.post("/planning/apply", json={field: plan[field] for field in ("plan_id", "moves", "new_allocations")})


def test_preview_is_read_only_for_occurrences_and_apply_creates_individual_sessions(calendar):
    client, _ = calendar
    rule = repeat(client, sessions=3)
    preview = client.post("/planning/preview", json={"horizon_days": 6}).get_json()
    keys = [block["occurrence_key"] for block in preview["new_allocations"]]
    assert len(set(keys)) == len(keys) == 3
    assert client.post("/planning/preview", json={"horizon_days": 6}).get_json() == preview
    assert client.get("/tasks").get_json() == []
    assert apply(client, preview).status_code == 200
    tasks = client.get("/tasks").get_json()
    assert {task["occurrence_key"] for task in tasks} == set(keys)
    assert all(task["recurrence_id"] == rule["id"] and len(task["allocations"]) == 1 for task in tasks)
    assert client.post("/planning/preview", json={"horizon_days": 6}).get_json()["new_allocations"] == []
    assert apply(client, preview).status_code == 409
    assert client.post("/undo").get_json()["operation"] == "optimize"
    assert client.get("/tasks").get_json() == []
    assert [item["occurrence_key"] for item in client.post("/planning/preview", json={"horizon_days": 6}).get_json()["new_allocations"]] == keys


def test_split_occurrences_are_atomic_and_expired_open_work_does_not_accumulate(calendar):
    client, clock = calendar
    assert client.put("/preferences", json={"availability": [[["09:00", "10:30"], ["14:00", "15:30"]]] * 7}).status_code == 200
    repeat(client, weekdays=[0], duration=150, max_blocks=2, min_block_minutes=45)
    plan = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    assert len(plan["new_allocations"]) == 2
    assert len({block["occurrence_key"] for block in plan["new_allocations"]}) == 1
    tampered = {**plan, "new_allocations": [{**plan["new_allocations"][0], "occurrence_key": "made-up"}, plan["new_allocations"][1]]}
    assert apply(client, tampered).status_code == 409
    assert client.get("/tasks").get_json() == []
    assert apply(client, plan).status_code == 200
    task, = client.get("/tasks").get_json()
    assert len(task["allocations"]) == 2 and task["unallocated_minutes"] == 0
    assert client.delete(f"/tasks/{task['id']}").status_code == 409
    clock[0] = datetime(2027, 1, 12, 8)
    assert client.get(f"/tasks/{task['id']}").get_json()["expired"] is True
    assert client.post("/planning/preview", json={"horizon_days": 2}).get_json()["task_count"] == 0
    clock[0] = datetime(2027, 1, 18, 8)
    next_plan = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    assert len(next_plan["new_allocations"]) == 2
    assert next_plan["new_allocations"][0]["occurrence_key"] != task["occurrence_key"]


def test_changing_future_pattern_keeps_completed_occurrence_and_undo_restores_rule(calendar):
    client, _ = calendar
    rule = repeat(client, frequency="daily", interval=3, duration=30)
    planned = client.post("/planning/preview", json={"horizon_days": 1}).get_json()
    assert apply(client, planned).status_code == 200
    task, = client.get("/tasks").get_json()
    assert client.post(f"/tasks/{task['id']}/complete", json={"actual_duration": 28}).status_code == 200
    path = f"/task-recurrences/{rule['id']}"
    assert client.put(path, json={"frequency": "monthly"}).status_code == 400
    assert client.put(path, json={"frequency": "monthly", "start_date": "2027-01-15", "duration": 45}).status_code == 200
    historic = client.get(f"/tasks/{task['id']}").get_json()
    assert historic["status"] == "completed" and historic["actual_duration"] == 28 and historic["duration"] == 30
    assert client.post("/undo").get_json()["operation"] == "recurrence"
    assert client.get("/task-recurrences").get_json() == [rule]
    with db.get_connection() as conn:
        assert conn.execute("SELECT count(*) FROM tasks").fetchone()[0] == 1


def test_skipping_a_virtual_occurrence_is_idempotent_and_undoable(calendar):
    client, _ = calendar
    rule = repeat(client, sessions=2)
    initial = client.post("/planning/preview", json={"horizon_days": 6}).get_json()
    key = initial["new_allocations"][0]["occurrence_key"]
    path = f"/task-recurrences/{rule['id']}/skip"
    skipped = client.post(path, json={"occurrence_key": key}).get_json()
    assert skipped["status"] == "cancelled" and skipped["allocations"] == []
    assert client.post(path, json={"occurrence_key": key}).get_json()["id"] == skipped["id"]
    assert apply(client, initial).status_code == 409
    next_preview = client.post("/planning/preview", json={"horizon_days": 6}).get_json()
    assert len(next_preview["new_allocations"]) == 1
    assert next_preview["new_allocations"][0]["occurrence_key"] != key
    assert client.post("/undo").get_json()["operation"] == "cancel"
    assert client.get("/tasks").get_json() == []
    assert client.post("/planning/preview", json={"horizon_days": 6}).get_json()["new_allocations"] == initial["new_allocations"]


def test_monthly_period_rolls_over_leap_day_and_disabling_invalidates_preview(calendar):
    client, clock = calendar
    clock[0] = datetime(2028, 2, 28, 8)
    rule = repeat(client, start_date="2028-02-29", frequency="monthly", duration=30)
    plan = client.post("/planning/preview", json={"horizon_days": 3}).get_json()
    assert [item["occurrence_key"].split(":")[-2] for item in plan["new_allocations"]] == ["2028-02-29", "2028-03-01"]
    assert client.put(f"/task-recurrences/{rule['id']}", json={"enabled": False}).status_code == 200
    assert apply(client, plan).status_code == 409
    assert not client.get("/tasks").get_json()
    assert not client.post("/planning/preview", json={"horizon_days": 3}).get_json()["new_allocations"]
    assert client.post("/undo").status_code == 200
    assert client.post("/planning/preview", json={"horizon_days": 3}).get_json()["new_allocations"] == plan["new_allocations"]
