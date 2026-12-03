from datetime import datetime

import pytest

from app import app


@pytest.fixture
def client(monkeypatch):
    for module in ("task_service", "planning_engine"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: datetime(2027, 1, 11, 8))
    client = app.test_client()
    assert client.put("/preferences", json={"availability": [[["09:00", "17:00"]]] * 7}).status_code == 200
    return client


def create(client, title, **fields):
    response = client.post("/tasks", json={"title": title, **fields})
    assert response.status_code == 201
    return response.get_json()["id"]


def schedule(client, task_id, time, **fields):
    return client.post(f"/tasks/{task_id}/schedule", json={"start": f"2027-01-11T{time}", **fields})


def test_dependencies_reject_duplicates_missing_tasks_and_cycles_and_support_undo(client):
    first = create(client, "Research")
    second = create(client, "Draft", prerequisite_ids=[first])
    third = create(client, "Review", prerequisite_ids=[second])
    for prerequisite in ([first], [second, second], [999999], [True], [third]):
        assert client.put(f"/tasks/{first}", json={"prerequisite_ids": prerequisite}).status_code == 400
    assert client.delete(f"/tasks/{first}").status_code == 409
    assert client.put(f"/tasks/{third}", json={"prerequisite_ids": [first, second]}).status_code == 200
    assert client.post("/undo").status_code == 200
    assert client.get(f"/tasks/{third}").get_json()["prerequisite_ids"] == [second]


def test_split_prerequisite_can_be_planned_and_applied_with_its_successors(client):
    first = create(client, "Research", duration=120, max_blocks=2, min_block_minutes=30)
    second = create(client, "Draft", duration=45, priority="high", prerequisite_ids=[first])
    third = create(client, "Review", duration=30, prerequisite_ids=[second])
    protected = schedule(client, first, "09:00", planned_minutes=45, locked=True).get_json()["allocations"][0]
    assert schedule(client, second, "11:00").status_code == 400
    preview = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    placements = {block["task_id"]: block for block in preview["new_allocations"]}
    assert set(placements) == {first, second, third}
    assert placements[first]["new_end"] <= placements[second]["new_start"]
    assert placements[second]["new_end"] <= placements[third]["new_start"]
    payload = {field: preview[field] for field in ("plan_id", "moves", "new_allocations")}
    assert client.post("/planning/apply", json=payload).status_code == 200
    assert client.get(f"/tasks/{first}").get_json()["allocations"][0] == protected
    assert client.post("/undo").status_code == 200
    assert client.get(f"/tasks/{second}").get_json()["allocations"] == []


def test_moves_and_lifecycle_keep_dependencies_and_existing_locks_coherent(client):
    first = create(client, "Research")
    second = create(client, "Draft", prerequisite_ids=[first])
    earlier = schedule(client, first, "09:00").get_json()["allocations"][0]
    assert schedule(client, second, "11:00", locked=True).status_code == 200
    assert client.put(f"/events/{earlier['id']}", json={"start": "2027-01-11T14:00", "end": "2027-01-11T15:00"}).status_code == 400
    assert client.post(f"/tasks/{first}/complete").status_code == 200
    assert client.get(f"/tasks/{second}").get_json()["dependency_issue"] is None
    assert client.post(f"/tasks/{first}/reopen").status_code == 200
    assert "Waiting for Research" in client.get(f"/tasks/{second}").get_json()["dependency_issue"]
    assert client.post(f"/tasks/{first}/cancel").status_code == 200
    plan = client.post("/planning/preview").get_json()
    assert any(problem["task_id"] == second and problem["existing_kept"] and "cancelled" in problem["reason"]
               for problem in plan["infeasible"])
    assert client.get(f"/tasks/{second}").get_json()["allocations"][0]["locked"]


def test_dependency_change_invalidates_an_unchanged_calendar_preview(client):
    first = create(client, "Research")
    second = create(client, "Draft")
    preview = client.post("/planning/preview").get_json()
    assert client.put(f"/tasks/{second}", json={"prerequisite_ids": [first]}).status_code == 200
    payload = {field: preview[field] for field in ("plan_id", "moves", "new_allocations")}
    assert client.post("/planning/apply", json=payload).status_code == 409


def test_recovery_moves_an_existing_chain_after_a_missed_prerequisite(client, monkeypatch):
    clock = [datetime(2027, 1, 11, 8)]
    for module in ("task_service", "planning_engine"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: clock[0])
    first = create(client, "Research")
    second = create(client, "Draft", prerequisite_ids=[first])
    third = create(client, "Review", prerequisite_ids=[second])
    ids = {identity: schedule(client, identity, start).get_json()["allocations"][0]["id"]
           for identity, start in ((first, "09:00"), (second, "10:00"), (third, "11:00"))}
    clock[0] = datetime(2027, 1, 11, 9, 55)
    assert client.put(f"/tasks/{first}/allocations/{ids[first]}/report", json={"outcome": "missed"}).status_code == 200
    assert "Waiting for Research" in client.get(f"/tasks/{second}").get_json()["dependency_issue"]
    assert "Waiting for Draft" in client.get(f"/tasks/{third}").get_json()["dependency_issue"]
    plan = client.post("/planning/preview", json={"task_id": first, "horizon_days": 1}).get_json()
    moves = {move["task_id"]: move for move in plan["moves"]}
    new, = plan["new_allocations"]
    assert set(moves) == {second, third}
    assert (new["new_end"] <= moves[second]["new_start"]
            and moves[second]["new_end"] <= moves[third]["new_start"])
    assert client.post("/planning/apply", json={field: plan[field] for field in
                       ("plan_id", "moves", "new_allocations")}).status_code == 200
    assert client.get(f"/tasks/{third}").get_json()["dependency_issue"] is None
    assert client.post("/undo").status_code == 200
    assert "Waiting for Draft" in client.get(f"/tasks/{third}").get_json()["dependency_issue"]
    assert client.get(f"/tasks/{first}").get_json()["allocations"][0]["outcome"] == "missed"


def test_urgent_window_reorganizes_accepted_tasks_across_project_boundaries(client):
    assert client.put("/preferences", json={"availability": [[["08:00", "12:00"]]] * 7}).status_code == 200
    project = client.post("/projects", json={"title": "Design", "deadline": "2027-01-11T12:00"}).get_json()["id"]
    delivery = client.post("/projects", json={"title": "Ship", "deadline": "2027-01-11T12:00"}).get_json()["id"]
    prerequisite = create(client, "Research", project_id=project)
    successor = create(client, "Review", project_id=delivery, prerequisite_ids=[prerequisite])
    other = create(client, "Confirm inputs")
    assert client.post(f"/tasks/{other}/complete").status_code == 200
    assert client.put(f"/tasks/{successor}", json={"prerequisite_ids": [prerequisite, other]}).status_code == 200
    assert schedule(client, prerequisite, "09:00").status_code == 200
    assert schedule(client, successor, "10:00").status_code == 200
    urgent = create(client, "Urgent", duration=120, priority="high", earliest_start="2027-01-11T09:00",
                    deadline="2027-01-11T11:00")
    plan = client.post("/planning/preview", json={"horizon_days": 1}).get_json()
    assert {move["task_id"]: move["new_start"] for move in plan["moves"]} == {
        prerequisite: "2027-01-11T08:00:00", successor: "2027-01-11T11:00:00",
    }
    assert [block["task_id"] for block in plan["new_allocations"]] == [urgent]
    assert client.post("/planning/apply", json={field: plan[field] for field in
                       ("plan_id", "moves", "new_allocations")}).status_code == 200
