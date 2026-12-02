from datetime import datetime
from itertools import product

import pytest

from app import app


@pytest.fixture
def calendar(monkeypatch):
    clock = [datetime(2027, 1, 11, 8)]
    for module in ("task_service", "planning_engine"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: clock[0])
    client = app.test_client()
    assert client.put("/preferences", json={"availability": [[["09:00", "17:00"]]] * 2 + [[]] * 5}).status_code == 200
    return client, clock


def create(client, title, **fields):
    response = client.post("/tasks", json={"title": title, **fields})
    assert response.status_code == 201
    return response.get_json()["id"]


def book(client, task_id, start, **fields):
    return client.post(f"/tasks/{task_id}/schedule", json={"start": f"2027-01-11T{start}", **fields})


def apply(client, plan):
    return client.post("/planning/apply", json={field: plan[field] for field in ("plan_id", "moves", "new_allocations")})


def test_daily_limit_counts_accepted_work_and_capacity_across_days(calendar):
    client, _ = calendar
    held = create(client, "Locked hour")
    assert book(client, held, "09:00", locked=True).status_code == 200
    short = create(client, "One hour")
    long = create(client, "Ninety minutes", duration=90)
    assert client.put("/preferences", json={"daily_work_minutes": 120}).status_code == 200
    assert "daily work limit" in book(client, long, "10:00").get_json()["error"]
    plan = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    slots = {block["task_id"]: block["new_start"][:10] for block in plan["new_allocations"]}
    assert slots == {short: "2027-01-11", long: "2027-01-12"}
    capacity = plan["capacity"]
    assert capacity["free_minutes"] == 180
    assert capacity["remaining_minutes"] == 30
    assert capacity["days"][0]["free_minutes"] == 60
    assert apply(client, plan).status_code == 200


def test_transition_buffer_applies_to_commitments_and_between_new_blocks(calendar):
    client, _ = calendar
    fixed = client.post("/events", json={"title": "Fixed", "type": "event", "priority": "medium", "start": "2027-01-11T10:00",
                                         "end": "2027-01-11T11:00"})
    assert fixed.status_code == 201
    first = create(client, "A", duration=30, earliest_start="2027-01-11T11:00")
    create(client, "B", duration=30, earliest_start="2027-01-11T11:00")
    before = client.post("/planning/preview", json={"horizon_days": 1}).get_json()
    assert client.put("/preferences", json={"transition_minutes": 15}).status_code == 200
    assert apply(client, before).status_code == 409
    assert "transition buffer" in book(client, first, "11:10").get_json()["error"]
    plan = client.post("/planning/preview", json={"horizon_days": 1}).get_json()
    first, second = sorted(plan["new_allocations"], key=lambda block: block["new_start"])
    assert (first["new_start"], second["new_start"]) == ("2027-01-11T11:15:00", "2027-01-11T12:00:00")
    assert apply(client, plan).status_code == 200


def test_context_grouping_and_balancing_change_only_equally_scored_placements(calendar):
    client, _ = calendar
    held = create(client, "Related work", category="Work")
    assert book(client, held, "14:00", locked=True).status_code == 200
    member = create(client, "Same context", category="Work")
    baseline = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    assert client.put("/preferences", json={"group_context": True}).status_code == 200
    grouped = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    block, = grouped["new_allocations"]
    assert block["task_id"] == member and block["new_end"] == "2027-01-11T14:00:00"
    assert block["code"] == "grouped_context" and grouped["metrics"] == baseline["metrics"]
    assert client.put("/preferences", json={"group_context": False, "balance_workload": True}).status_code == 200
    balanced = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    block, = balanced["new_allocations"]
    assert block["new_start"].startswith("2027-01-12") and block["code"] == "balanced_workload"
    assert balanced["metrics"] == baseline["metrics"]


def test_recovery_replaces_two_missed_blocks_and_includes_an_affected_successor(calendar):
    client, clock = calendar
    first, second = create(client, "Missed A"), create(client, "Missed B")
    blocks = [book(client, identity, start).get_json()["allocations"][0]
              for identity, start in ((first, "09:00"), (second, "10:00"))]
    successor = create(client, "Follow-up", prerequisite_ids=[first, second])
    independent = create(client, "Regular inbox work")
    clock[0] = datetime(2027, 1, 11, 11)
    for identity, block in zip((first, second), blocks):
        assert client.put(f"/tasks/{identity}/allocations/{block['id']}/report", json={"outcome": "missed"}).status_code == 200
    plan = client.post("/planning/preview", json={"task_ids": [first, second]}).get_json()
    proposed = {block["task_id"]: block for block in plan["new_allocations"]}
    assert set(proposed) == {first, second, successor}
    assert max(proposed[first]["new_end"], proposed[second]["new_end"]) <= proposed[successor]["new_start"]
    assert apply(client, plan).status_code == 200
    assert client.get(f"/tasks/{independent}").get_json()["allocations"] == []
    assert client.post("/undo").status_code == 200
    for identity in (first, second):
        task = client.get(f"/tasks/{identity}").get_json()
        assert task["remaining_minutes"] == 60 and task["allocations"][0]["outcome"] == "missed"


@pytest.mark.parametrize("cap, gap", [(60, 0), (75, 10), (100, 15), (120, 25)])
def test_dependency_and_workload_placements_match_independent_small_oracle(calendar, cap, gap):
    client, _ = calendar
    assert client.put("/preferences", json={"availability": [[["09:00", "11:00"]]] + [[]] * 6,
                                           "daily_work_minutes": cap, "transition_minutes": gap}).status_code == 200
    first = create(client, "A", duration=30)
    successor = create(client, "B", duration=45, prerequisite_ids=[first])
    independent = create(client, "C", duration=35)
    durations = (30, 45, 35)
    domains = [(None, *range(0, 121 - duration, 5)) for duration in durations]

    def valid(assignment):
        lead, follow, _ = assignment
        if follow is not None and (lead is None or lead + durations[0] + gap > follow):
            return False
        booked = sorted((start, start + duration) for start, duration in zip(assignment, durations) if start is not None)
        return (sum(end - start for start, end in booked) <= cap
                and all(left[1] + gap <= right[0] for left, right in zip(booked, booked[1:])))

    def quality(assignment):
        minutes = [duration for start, duration in zip(assignment, durations) if start is not None]
        return len(minutes), sum(minutes)

    possibilities = (option for option in product(*domains) if valid(option))
    maximum = max(map(quality, possibilities))
    plan = client.post("/planning/preview", json={"horizon_days": 1}).get_json()
    start = datetime(2027, 1, 11, 9)
    scheduled = {block["task_id"]: int((datetime.fromisoformat(block["new_start"]) - start).total_seconds() // 60)
                 for block in plan["new_allocations"]}
    placement = tuple(scheduled.get(identity) for identity in (first, successor, independent))
    assert valid(placement)
    assert quality(placement) == maximum
    assert apply(client, plan).status_code == 200
