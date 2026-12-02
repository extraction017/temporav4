from datetime import datetime, timedelta
from itertools import combinations, product

import pytest

from app import app
from database import db
from planning_engine import _build_plan, _read_schedule


NOW = datetime(2027, 1, 11, 8)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr("planning_engine.schedule_now", lambda **_: NOW)
    monkeypatch.setattr("task_service.schedule_now", lambda **_: NOW)
    return app.test_client()


def _create(client, title, duration, start, end, **details):
    response = client.post("/tasks", json={
        "title": title, "duration": duration,
        "earliest_start": f"2027-01-11T{start}", "deadline": f"2027-01-11T{end}",
        **details,
    })
    assert response.status_code == 201
    return response.get_json()["id"]


def _apply(client, plan):
    return client.post("/planning/apply", json={
        key: plan[key] for key in ("plan_id", "moves", "new_allocations")
    })


def test_scarcity_protects_the_only_slot_from_a_soft_preference(client):
    wide = _create(client, "Flexible", 120, "09:00", "13:00", priority="high",
                   preferred_time={"enabled": True, "start": "10:00", "end": "11:30"})
    narrow = _create(client, "One possible slot", 60, "11:00", "12:00", priority="low")
    plan = client.post("/planning/preview").get_json()
    assert plan["infeasible"] == []
    assert {item["task_id"]: item["new_start"] for item in plan["new_allocations"]} == {
        wide: "2027-01-11T09:00:00", narrow: "2027-01-11T11:00:00",
    }
    assert _apply(client, plan).status_code == 200
    repeated = client.post("/planning/preview").get_json()
    assert repeated["infeasible"] == []
    assert repeated["moves"] == repeated["new_allocations"] == []


def test_search_revisits_scarce_placements_against_an_exhaustive_oracle(client):
    db.update_user_preferences({"round_to_minutes": 30})
    tasks = [(0, 1, 1), (0, 3, 1), (1, 4, 2)]
    start = NOW.replace(hour=9)
    ids = [
        _create(client, f"Task {index}", duration * 30,
                (start + timedelta(minutes=30 * earliest)).strftime("%H:%M"),
                (start + timedelta(minutes=30 * latest)).strftime("%H:%M"))
        for index, (earliest, latest, duration) in enumerate(tasks)
    ]
    choices = [[(slot, slot + duration) for slot in range(first, last - duration + 1)]
               for first, last, duration in tasks]
    oracle = [
        slots for slots in product(*choices)
        if all(a1 <= b0 or a0 >= b1 for (a0, a1), (b0, b1) in combinations(slots, 2))
    ]
    assert oracle == [((0, 1), (1, 2), (2, 4))]

    with db.get_connection() as conn:
        events, preferences = _read_schedule(conn)
    capped = _build_plan(events, preferences, 1, NOW, search_limit=0)
    assert capped["search_budget_exhausted"]
    assert capped["new_allocations"] == []
    assert len(capped["infeasible"]) == len(tasks)

    plan = client.post("/planning/preview", json={"horizon_days": 1}).get_json()
    placed = {item["task_id"]: item for item in plan["new_allocations"]}
    assert len(placed) == len(tasks)
    assert not plan["search_budget_exhausted"]
    assert client.post("/planning/preview", json={"horizon_days": 1}).get_json() == plan
    assert [
        tuple(int((datetime.fromisoformat(placed[task_id][key]) - start) / timedelta(minutes=30))
              for key in ("new_start", "new_end"))
        for task_id in ids
    ] == list(oracle[0])


def test_valid_existing_off_grid_time_stays_and_priority_wins_overload(client):
    existing = _create(client, "Accepted off-grid", 20, "09:00", "11:00")
    assert client.post(f"/tasks/{existing}/schedule", json={"start": "2027-01-11T09:07"}).status_code == 200
    low = _create(client, "Low", 60, "11:00", "12:00", priority="low")
    high = _create(client, "High", 60, "11:00", "12:00", priority="high")
    plan = client.post("/planning/preview").get_json()
    assert plan["moves"] == []
    assert [item["task_id"] for item in plan["new_allocations"]] == [high]
    assert [item["task_id"] for item in plan["infeasible"]] == [low]


def test_existing_invalid_allocation_still_blocks_overlapping_proposals(client):
    existing = _create(client, "Kept on calendar", 60, "09:00", "10:00")
    assert client.post(f"/tasks/{existing}/schedule", json={"start": "2027-01-11T09:00"}).status_code == 200
    db.update_user_preferences({"availability": [[["09:30", "10:30"], ["11:00", "12:00"]]] + [[]] * 6})
    conflict = _create(client, "Conflicting inbox task", 60, "09:30", "10:30", priority="high")
    other = _create(client, "Independent inbox task", 60, "11:00", "12:00")
    plan = client.post("/planning/preview").get_json()
    assert plan["moves"] == []
    assert {item["task_id"] for item in plan["infeasible"]} == {existing, conflict}
    assert [item["task_id"] for item in plan["new_allocations"]] == [other]
    assert _apply(client, plan).status_code == 200
    assert client.get(f"/tasks/{existing}").get_json()["allocation"]["start"] == "2027-01-11T09:00:00"
