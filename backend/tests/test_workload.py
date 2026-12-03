from datetime import datetime, timedelta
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


def test_daily_limit_repair_redistributes_accepted_work_to_fit_a_tight_deadline(calendar):
    client, _ = calendar
    held = create(client, "Held hour", earliest_start="2027-01-11T09:00")
    block, = book(client, held, "09:00").get_json()["allocations"]
    urgent = create(client, "Urgent", duration=60, priority="high", earliest_start="2027-01-11T10:00",
                    deadline="2027-01-11T11:00")
    assert client.put("/preferences", json={"daily_work_minutes": 60}).status_code == 200
    plan = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    move, = plan["moves"]
    new, = plan["new_allocations"]
    assert move["id"] == block["id"] and move["new_start"].startswith("2027-01-12")
    assert new["task_id"] == urgent and new["new_start"] == "2027-01-11T10:00:00"
    assert plan["alternatives"][0]["comparison_only"]
    assert apply(client, plan).status_code == 200
    assert client.post("/undo").status_code == 200
    assert client.get(f"/tasks/{held}").get_json()["allocations"] == [block]


def test_commitment_buffer_conflict_is_visible_and_repaired(calendar):
    client, _ = calendar
    held = create(client, "Accepted work")
    block, = book(client, held, "09:00").get_json()["allocations"]
    assert client.put("/preferences", json={"transition_minutes": 15}).status_code == 200
    assert client.post("/events", json={"title": "New commitment", "type": "event", "priority": "medium",
                                       "start": "2027-01-11T10:05", "end": "2027-01-11T11:00"}).status_code == 201
    assert "transition buffer" in client.get(f"/tasks/{held}").get_json()["allocation_issue"]
    plan = client.post("/planning/preview", json={"task_id": held}).get_json()
    move, = plan["moves"]
    assert move["id"] == block["id"] and move["new_start"] == "2027-01-11T11:15:00"
    assert apply(client, plan).status_code == 200
    assert "allocation_issue" not in client.get(f"/tasks/{held}").get_json()
    assert client.post("/undo").status_code == 200
    assert "transition buffer" in client.get(f"/tasks/{held}").get_json()["allocation_issue"]


@pytest.mark.parametrize("policy, message", [
    ({"daily_work_minutes": 60}, "daily work limit"), ({"transition_minutes": 15}, "transition buffer"),
])
def test_apply_revalidates_moves_together_with_new_blocks(calendar, monkeypatch, policy, message):
    client, _ = calendar
    held = create(client, "Held hour")
    block, = book(client, held, "09:00").get_json()["allocations"]
    new = create(client, "Unscheduled hour")
    assert client.put("/preferences", json=policy).status_code == 200
    unsigned_changes = {
        "horizon_end": "2027-01-13T08:00:00",
        "moves": [{"id": block["id"], "old_start": block["start"], "old_end": block["end"],
                   "new_start": "2027-01-12T09:00", "new_end": "2027-01-12T10:00"}],
        "new_allocations": [{"task_id": new, "new_start": "2027-01-12T10:00", "new_end": "2027-01-12T11:00"}],
        "alternatives": [],
    }
    monkeypatch.setattr("planning_engine._build_plan", lambda *args, **kwargs: unsigned_changes)
    proposal = client.post("/planning/preview").get_json()
    rejected = apply(client, proposal)
    assert rejected.status_code == 409 and message in rejected.get_json()["error"]
    assert client.get(f"/tasks/{held}").get_json()["allocations"] == [block]
    assert not client.get(f"/tasks/{new}").get_json()["allocations"]


@pytest.mark.parametrize("start, end, seconds", [
    ("2027-03-27T23:30", "2027-03-28T03:30", (1800, 9000)),
    ("2027-10-30T23:30", "2027-10-31T03:30", (1800, 16200)),
])
def test_daily_load_splits_at_local_midnight_with_elapsed_dst_time(start, end, seconds):
    from scheduling.workload import reserved_work

    counted = reserved_work([{"type": "floating", "start": start, "end": end}])
    assert tuple(counted.values()) == seconds


@pytest.mark.parametrize("cap", [60, 90, 120])
def test_accepted_split_and_locked_prerequisite_match_independent_small_oracle(calendar, cap):
    client, _ = calendar
    monday = datetime(2027, 1, 11, 9)
    assert client.put("/preferences", json={"availability": [[["09:00", "12:00"]]] * 2 + [[]] * 5,
                                           "round_to_minutes": 5}).status_code == 200
    project = client.post("/projects", json={"title": "Design", "deadline": "2027-01-12T12:00"}).get_json()["id"]
    lead = create(client, "Research", duration=60, max_blocks=2, project_id=project)
    movable, = book(client, lead, "09:00", planned_minutes=30).get_json()["allocations"]
    assert book(client, lead, "10:30", planned_minutes=30, locked=True).status_code == 200
    required = create(client, "Review", duration=30, prerequisite_ids=[lead], deadline="2027-01-11T12:00")
    urgent = create(client, "Urgent", duration=30, priority="high", earliest_start="2027-01-11T09:00",
                    deadline="2027-01-11T09:30")
    assert client.put("/preferences", json={"daily_work_minutes": cap, "transition_minutes": 10}).status_code == 200

    def feasible(assignment):
        movable, successor, urgent = assignment
        if successor is not None and successor < max(movable, 90) + 40:
            return False
        intervals = sorted(start for start in (movable, 90, successor, urgent) if start is not None)
        return (all(right >= left + 40 for left, right in zip(intervals, intervals[1:]))
                and sum(start < 1440 for start in intervals) * 30 <= cap
                and sum(start >= 1440 for start in intervals) * 30 <= cap)

    def value(assignment):
        movable, successor, urgent = assignment
        return urgent is not None, successor is not None, movable < 1440, -abs(movable)

    starts = list(range(0, 151, 5))
    choices = product([*starts, *(start + 1440 for start in starts)], [None, *starts], [None, 0])
    maximum = max(map(value, filter(feasible, choices)))
    plan = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    new = {item["task_id"]: datetime.fromisoformat(item["new_start"]) for item in plan["new_allocations"]}
    moves = {item["id"]: datetime.fromisoformat(item["new_start"]) for item in plan["moves"]}
    actual = (int((moves.get(movable["id"], monday) - monday) / timedelta(minutes=1)),
              int((new[required] - monday) / timedelta(minutes=1)) if required in new else None,
              int((new[urgent] - monday) / timedelta(minutes=1)) if urgent in new else None)
    assert feasible(actual)
    assert value(actual) == maximum
    assert apply(client, plan).status_code == 200
