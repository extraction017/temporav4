from datetime import datetime, timedelta
from itertools import combinations, product
from random import Random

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
    assert {item["code"] for item in capped["infeasible"]} == {"search_limited"}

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
    assert plan["infeasible"][0]["code"] == "deadline_capacity"
    risk = next(risk for risk in plan["deadline_risks"] if risk["additional_minutes_lower_bound"] > 0)
    assert (risk["available_minutes"], risk["demand_minutes"], risk["additional_minutes_lower_bound"]) == (60, 120, 60)
    assert set(risk["affected_ids"]) == {f"task:{high}", f"task:{low}"}


def test_tight_search_budget_still_considers_high_priority_work(client):
    for index in range(12):
        _create(client, f"Low {index}", 60, "09:00", "10:00", priority="low")
    high = _create(client, "High", 60, "09:00", "13:00", priority="high")
    with db.get_connection() as conn:
        events, preferences = _read_schedule(conn)
    plan = _build_plan(events, preferences, 1, NOW, search_limit=8)
    assert plan["search_budget_exhausted"]
    assert high in {item["task_id"] for item in plan["new_allocations"]}


def test_existing_invalid_allocation_still_blocks_overlapping_proposals(client):
    existing = _create(client, "Kept on calendar", 60, "09:00", "10:00")
    assert client.post(f"/tasks/{existing}/schedule", json={"start": "2027-01-11T09:00"}).status_code == 200
    db.update_user_preferences({"availability": [[["09:30", "10:30"], ["11:00", "12:00"]]] + [[]] * 6})
    conflict = _create(client, "Conflicting inbox task", 60, "09:30", "10:30", priority="high")
    other = _create(client, "Independent inbox task", 60, "11:00", "12:00")
    plan = client.post("/planning/preview", json={"horizon_days": 1}).get_json()
    assert plan["moves"] == []
    assert {item["task_id"] for item in plan["infeasible"]} == {existing, conflict}
    assert [item["task_id"] for item in plan["new_allocations"]] == [other]
    capacity = plan["capacity"]
    assert capacity["rearrangeable_minutes"] == 120
    assert capacity["protected_minutes"] == 0
    assert capacity["retained_minutes"] == 30
    assert capacity["retained_task_demand_minutes"] == 60
    assert (capacity["free_minutes"], capacity["demand_minutes"], capacity["remaining_minutes"]) == (90, 120, 30)
    assert _apply(client, plan).status_code == 200
    assert client.get(f"/tasks/{existing}").get_json()["allocations"][0]["start"] == "2027-01-11T09:00:00"


def test_fragmentation_diagnosis_is_distinct_from_insufficient_total_minutes(client):
    db.update_user_preferences({"availability": [[["09:00", "09:30"], ["10:00", "10:30"]]] + [[]] * 6})
    task = _create(client, "One continuous hour", 60, "09:00", "11:00")
    plan = client.post("/planning/preview").get_json()
    failure, = plan["infeasible"]
    assert (failure["task_id"], failure["code"]) == (task, "fragmented")
    assert (failure["free_minutes"], failure["longest_free_minutes"]) == (60, 30)
    assert all(risk["additional_minutes_lower_bound"] == 0 for risk in plan["deadline_risks"])


def test_overload_between_different_earliest_starts_and_deadlines(client):
    first = _create(client, "Earlier cut-off", 60, "11:00", "12:00")
    second = _create(client, "Later cut-off", 45, "11:30", "12:15")
    plan = client.post("/planning/preview").get_json()
    pressure = next(risk for risk in plan["deadline_risks"] if risk["additional_minutes_lower_bound"] > 0)
    assert set(pressure["affected_ids"]) == {f"task:{first}", f"task:{second}"}
    assert (pressure["available_minutes"], pressure["demand_minutes"], pressure["additional_minutes_lower_bound"]) == (75, 105, 30)
    assert plan["capacity"]["free_minutes"] > 105


@pytest.mark.parametrize("choose_alternative", [False, True])
def test_alternatives_are_exact_and_apply_or_undo_independently(client, choose_alternative):
    held = _create(client, "Flexible review", 60, "09:00", "13:00")
    assert client.post(f"/tasks/{held}/schedule", json={"start": "2027-01-11T10:00"}).status_code == 200
    urgent = _create(client, "Urgent handoff", 60, "10:00", "11:00", priority="high")
    extra = _create(client, "Independent work", 30, "13:00", "14:00")
    primary = client.post("/planning/preview").get_json()
    alternative, = primary["alternatives"]
    assert primary["metrics"]["scheduled_tasks"] == 3
    assert primary["metrics"]["high_priority_deadlines_met"] == 1
    assert primary["moves"][0]["reason"] == "Urgent handoff uses part of the previous time in this proposal."
    assert alternative["metrics"]["scheduled_tasks"] == 2
    assert alternative["metrics"]["high_priority_deadlines_met"] == 0
    assert alternative["moves"] == []
    assert {item["task_id"] for item in alternative["infeasible"]} == {urgent}
    assert alternative["infeasible"][0]["reason"] == "Flexible review keeps its existing time in this option."
    chosen, sibling = (alternative, primary) if choose_alternative else (primary, alternative)
    assert chosen["plan_id"] != sibling["plan_id"]
    assert _apply(client, {**chosen, "plan_id": sibling["plan_id"]}).status_code == 409
    assert _apply(client, chosen).status_code == 200
    assert _apply(client, sibling).status_code == 409
    assert client.get(f"/tasks/{extra}").get_json()["scheduled"]
    assert client.get(f"/tasks/{urgent}").get_json()["scheduled"] is not choose_alternative
    assert client.post("/undo").status_code == 200
    assert client.get(f"/tasks/{held}").get_json()["allocations"][0]["start"] == "2027-01-11T10:00:00"
    assert not client.get(f"/tasks/{extra}").get_json()["scheduled"]
    assert not client.get(f"/tasks/{urgent}").get_json()["scheduled"]


def test_availability_change_invalidates_a_preview(client):
    task = _create(client, "Affected", 60, "09:00", "14:00")
    preview = client.post("/planning/preview").get_json()
    saved = client.get("/preferences").get_json()
    saved["availability"][0] = [["12:00", "17:00"]]
    assert client.put("/preferences", json=saved).status_code == 200
    assert _apply(client, preview).status_code == 409
    assert not client.get(f"/tasks/{task}").get_json()["scheduled"]


@pytest.mark.parametrize("later_commitment", [False, True])
def test_undo_restores_the_prior_block_under_edited_availability(client, later_commitment):
    task = _create(client, "Prior block", 60, "09:00", "16:00")
    endpoint = f"/tasks/{task}"
    assert client.post(f"{endpoint}/schedule", json={"start": "2027-01-11T09:00"}).status_code == 200
    previous = client.get(endpoint).get_json()["allocations"][0]
    new_week = [[["12:00", "17:00"]]] + [[]] * 6
    assert client.put("/preferences", json={"availability": new_week}).status_code == 200
    plan = client.post("/planning/preview").get_json()
    unchanged, = plan["alternatives"]
    assert unchanged["comparison_only"]
    assert unchanged["infeasible"][0]["existing_kept"]
    assert unchanged["metrics"]["scheduled_tasks"] == 0
    assert _apply(client, unchanged).status_code == 400
    assert _apply(client, plan).status_code == 200
    applied = client.get(endpoint).get_json()["allocations"][0]
    undo_id = client.get("/history/undo-status").get_json()["last_operation"]["id"]
    if later_commitment:
        # A calendar write without a local undo operation still blocks restoration.
        conflict = db.create_event({
            "title": "New commitment", "type": "event", "category": "Work", "priority": "medium",
            "start": previous["start"], "end": previous["end"], "locked": True,
        })
        assert client.post("/undo", json={"operation_id": undo_id}).status_code == 409
        assert client.get(endpoint).get_json()["allocations"][0] == applied
        assert db.get_event_by_id(conflict["id"])["locked"]
    else:
        assert client.post("/undo", json={"operation_id": undo_id}).status_code == 200
        assert client.get(endpoint).get_json()["allocations"][0] == previous
        assert client.get("/preferences").get_json()["availability"] == new_week


def test_keep_current_calendar_is_a_comparison_for_a_valid_displaced_block(client):
    existing = _create(client, "Already scheduled", 60, "09:00", "13:00")
    assert client.post(f"/tasks/{existing}/schedule", json={"start": "2027-01-11T10:00"}).status_code == 200
    urgent = _create(client, "Deadline", 60, "10:00", "11:00", priority="high")
    plan = client.post("/planning/preview").get_json()
    comparison, = plan["alternatives"]
    assert comparison["comparison_only"]
    assert comparison["moves"] == comparison["new_allocations"] == []
    assert comparison["metrics"]["kept_allocations"] == 1
    assert comparison["infeasible"][0]["task_id"] == urgent
    assert comparison["capacity"]["remaining_minutes"] == plan["capacity"]["remaining_minutes"] + 60
    assert _apply(client, comparison).status_code == 400
    assert _apply(client, plan).status_code == 200


def test_review_distinguishes_grid_and_ambiguous_endpoint_failures(client, monkeypatch):
    assert client.put("/preferences", json={"round_to_minutes": 30}).status_code == 200
    grid = _create(client, "Off the grid", 20, "09:05", "09:25")
    failure, = client.post("/planning/preview").get_json()["infeasible"]
    assert (failure["task_id"], failure["code"], failure["free_minutes"]) == (grid, "start_grid", 20)
    assert client.put("/preferences", json={"availability": [[]] * 7}).status_code == 200
    failure, = client.post("/planning/preview").get_json()["infeasible"]
    assert (failure["code"], failure["free_minutes"]) == ("outside_availability", 0)

    autumn = datetime(2027, 10, 31, 1)
    monkeypatch.setattr("planning_engine.schedule_now", lambda **_: autumn)
    assert client.put("/preferences", json={
        "availability": [[]] * 6 + [[["01:30", "02:30"]]], "sleep_start": "20:00", "sleep_end": "21:00",
    }).status_code == 200
    response = client.post("/tasks", json={
        "title": "Repeated hour", "duration": 30, "earliest_start": "2027-10-31T01:30",
        "deadline": "2027-10-31T02:30:00+02:00",
    })
    assert response.status_code == 201
    plan = client.post("/planning/preview", json={"horizon_days": 1}).get_json()
    failure = next(item for item in plan["infeasible"] if item["task_id"] == response.get_json()["id"])
    assert failure["code"] == "ambiguous_endpoint"


@pytest.mark.parametrize("seed", [38, 291, 404])
def test_generated_previews_apply_the_exact_times(client, seed):
    random = Random(seed)
    held = _create(client, "Off-grid allocation", 20, "09:00", "12:00")
    assert client.post(f"/tasks/{held}/schedule", json={"start": "2027-01-11T09:05"}).status_code == 200
    for index in range(5):
        _create(client, f"Generated {index}", random.choice([15, 20, 45]),
                random.choice(["09:00", "09:30", "10:00"]),
                random.choice(["10:30", "11:00", "11:30"]),
                priority=random.choice(["high", "medium", "low"]))
    _create(client, "Separate opening", 30, "14:00", "14:30")
    plan = client.post("/planning/preview", json={"horizon_days": 1}).get_json()
    changes = [*plan["moves"], *plan["new_allocations"]]
    assert changes
    response = _apply(client, plan)
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["applied"] == len(changes)
    for change in changes:
        allocation = client.get(f"/tasks/{change['task_id']}").get_json()["allocations"][0]
        assert (allocation["start"], allocation["end"]) == (change["new_start"], change["new_end"])
