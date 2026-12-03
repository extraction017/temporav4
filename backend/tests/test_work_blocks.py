from datetime import datetime

import pytest

from app import app


def test_recovery_replaces_missed_effort_without_replanning_other_tasks(planning_day):
    client, clock = planning_day
    task = client.post("/tasks", json={"title": "Recover design", "duration": 120,
                                      "min_block_minutes": 30, "max_blocks": 3}).get_json()
    path = f"/tasks/{task['id']}"
    for time, locked in (("09:00", False), ("14:00", True)):
        scheduled = client.post(f"{path}/schedule", json={"start": f"2027-01-11T{time}",
                                                          "planned_minutes": 45, "locked": locked})
        assert scheduled.status_code == 200
    missed, protected = scheduled.get_json()["allocations"]
    independent = client.post("/tasks", json={"title": "Independent", "duration": 60}).get_json()
    other_path = f"/tasks/{independent['id']}"
    other = client.post(f"{other_path}/schedule", json={"start": "2027-01-11T10:00"}).get_json()
    inbox = client.post("/tasks", json={"title": "Leave in inbox"}).get_json()
    clock[0] = datetime(2027, 1, 11, 10)
    report = client.put(f"{path}/allocations/{missed['id']}/report", json={"outcome": "missed"})
    assert report.status_code == 200
    preview = client.post("/planning/preview", json={"task_id": task["id"]}).get_json()
    assert preview["task_count"] == 1 and preview["moves"] == []
    placement, = preview["new_allocations"]
    assert placement["task_id"] == task["id"]
    assert placement["new_start"] == "2027-01-11T11:00:00"
    assert placement["new_end"] == "2027-01-11T12:15:00"
    payload = {field: preview[field] for field in ("plan_id", "moves", "new_allocations")}
    assert client.post("/planning/apply", json=payload).status_code == 200
    allocations = {block["id"]: block for block in client.get(path).get_json()["allocations"]}
    assert allocations[protected["id"]] == protected
    assert allocations[missed["id"]]["outcome"] == "missed"
    assert client.get(other_path).get_json()["allocations"] == other["allocations"]
    assert client.get(f"/tasks/{inbox['id']}").get_json()["allocations"] == []
    assert client.post("/undo").status_code == 200
    assert client.get(path).get_json()["unallocated_minutes"] == 75


@pytest.fixture
def planning_day(monkeypatch):
    clock = [datetime(2027, 1, 11, 8)]
    monkeypatch.setattr("task_service.schedule_now", lambda **_: clock[0])
    monkeypatch.setattr("planning_engine.schedule_now", lambda **_: clock[0])
    return app.test_client(), clock


def test_two_allocations_have_distinct_ids_and_independent_lock_move_and_undo(planning_day):
    client, _ = planning_day
    task = client.post("/tasks", json={"title": "Field notes", "duration": 120,
                                      "max_blocks": 3, "min_block_minutes": 30}).get_json()
    url = f"/tasks/{task['id']}"
    for start in ("2027-01-11T09:00", "2027-01-11T14:00"):
        result = client.post(f"{url}/schedule", json={"start": start, "planned_minutes": 45})
        assert result.status_code == 200
    current = result.get_json()
    first, second = current["allocations"]
    assert first["id"] != second["id"]
    assert current["future_allocated_minutes"] == 90
    assert current["unallocated_minutes"] == 30
    assert client.post(f"{url}/schedule", json={"start": "2027-01-11T16:00", "planned_minutes": 35}).status_code == 400
    assert client.post(f"/events/{first['id']}/lock", json={}).status_code == 200
    assert client.delete(f"/events/{first['id']}").status_code == 409
    response = client.put(f"/events/{second['id']}", json={
        "start": "2027-01-11T15:00", "end": "2027-01-11T15:45",
    })
    assert response.status_code == 200
    updated = client.get(url).get_json()["allocations"]
    assert updated[0]["locked"] and updated[0]["start"] == first["start"]
    assert updated[1]["start"] == "2027-01-11T15:00:00"
    assert client.post("/undo").status_code == 200
    assert client.get(url).get_json()["allocations"][1] == second


def test_work_reports_do_not_infer_effort_from_elapsed_calendar_and_can_be_corrected(planning_day):
    client, clock = planning_day
    task = client.post("/tasks", json={"title": "Design", "duration": 120, "max_blocks": 3}).get_json()
    url = f"/tasks/{task['id']}"
    for start in ("2027-01-11T09:00", "2027-01-11T14:00"):
        result = client.post(f"{url}/schedule", json={"start": start, "planned_minutes": 45})
    first, second = result.get_json()["allocations"]
    report = f"{url}/allocations/{first['id']}/report"
    assert client.put(report, json={"outcome": "completed"}).status_code == 400
    clock[0] = datetime(2027, 1, 11, 10)
    no_report = client.get(url).get_json()
    assert no_report["remaining_minutes"] == 120
    assert no_report["recorded_actual_minutes"] is None
    assert no_report["future_allocated_minutes"] == 45
    completed = client.put(report, json={"outcome": "completed", "remaining_minutes": 100}).get_json()
    assert completed["allocations"][0]["outcome"] == "completed"
    assert completed["recorded_actual_minutes"] is None
    assert completed["remaining_minutes"] == 100
    assert completed["unallocated_minutes"] == 55
    assert client.put(report, json={"actual_minutes": 55}).get_json()["recorded_actual_minutes"] == 55
    assert client.put(report, json={"actual_minutes": 50}).get_json()["recorded_actual_minutes"] == 50
    assert client.post("/undo").status_code == 200
    assert client.get(url).get_json()["recorded_actual_minutes"] == 55
    clock[0] = datetime(2027, 1, 11, 15)
    missed = client.put(f"{url}/allocations/{second['id']}/report", json={"outcome": "missed"}).get_json()
    assert missed["remaining_minutes"] == 100 and missed["future_allocated_minutes"] == 0
    assert missed["allocations"][1]["outcome"] == "missed"
    assert client.post(f"{url}/complete", json={}).get_json()["remaining_minutes"] == 0
    reopened = client.post(f"{url}/reopen", json={}).get_json()
    assert reopened["remaining_minutes"] == 100
    assert [block["outcome"] for block in reopened["allocations"]] == ["completed", "missed"]


def test_progress_invalidates_preview_and_planning_fills_only_outstanding_effort(planning_day):
    client, clock = planning_day
    task = client.post("/tasks", json={"title": "Writing", "duration": 150, "max_blocks": 4}).get_json()
    url = f"/tasks/{task['id']}"
    for start in ("2027-01-11T09:00", "2027-01-11T13:00"):
        result = client.post(f"{url}/schedule", json={"start": start, "planned_minutes": 45, "locked": True})
    first, second = result.get_json()["allocations"]
    clock[0] = datetime(2027, 1, 11, 10)
    preview = client.post("/planning/preview").get_json()
    assert preview["new_allocations"]
    assert client.put(f"{url}/allocations/{first['id']}/report", json={
        "outcome": "completed", "actual_minutes": 60, "remaining_minutes": 90,
    }).status_code == 200
    assert client.post("/planning/apply", json={key: preview[key] for key in
                       ("plan_id", "moves", "new_allocations")}).status_code == 409
    preview = client.post("/planning/preview").get_json()
    assert client.post("/planning/apply", json={key: preview[key] for key in
                       ("plan_id", "moves", "new_allocations")}).status_code == 200
    current = client.get(url).get_json()
    assert current["future_allocated_minutes"] == 90 and current["unallocated_minutes"] == 0
    assert second in current["allocations"]
    assert client.post("/undo").status_code == 200
    assert client.get(url).get_json()["future_allocated_minutes"] == 45


def test_optimizer_places_complete_split_groups_and_undoes_them_as_one_operation(planning_day):
    client, _ = planning_day
    assert client.put("/preferences", json={"availability": [
        [["09:00", "10:30"]], [["10:00", "12:00"]], [], [["14:00", "15:30"]], [], [], [],
    ]}).status_code == 200
    split = client.post("/tasks", json={"title": "Field analysis", "duration": 300,
                                       "max_blocks": 3, "min_block_minutes": 60}).get_json()
    contiguous = client.post("/tasks", json={"title": "Uninterrupted session", "duration": 300}).get_json()
    preview = client.post("/planning/preview", json={"horizon_days": 5}).get_json()
    assert preview["metrics"]["scheduled_tasks"] == 1
    assert [(block["task_id"], block["new_start"]) for block in preview["new_allocations"]] == [
        (split["id"], "2027-01-11T09:00:00"), (split["id"], "2027-01-12T10:00:00"),
        (split["id"], "2027-01-14T14:00:00"),
    ]
    assert [task["task_id"] for task in preview["infeasible"]] == [contiguous["id"]]
    assert client.post("/planning/apply", json={key: preview[key] for key in
                       ("plan_id", "moves", "new_allocations")}).status_code == 200
    url = f"/tasks/{split['id']}"
    task = client.get(url).get_json()
    assert task["unallocated_minutes"] == 0
    assert [block["planned_minutes"] for block in task["allocations"]] == [90, 120, 90]
    assert client.post("/undo").status_code == 200
    assert client.get(url).get_json()["allocations"] == []


def test_split_search_rejects_tiny_fragments_and_preserves_partial_locked_work(planning_day):
    client, _ = planning_day
    assert client.put("/preferences", json={"availability": [
        [["09:00", "10:30"]], [["09:00", "10:00"]], [], [], [], [], [],
    ]}).status_code == 200
    task = client.post("/tasks", json={"title": "Locked start", "duration": 135,
                                      "max_blocks": 3, "min_block_minutes": 60}).get_json()
    url = f"/tasks/{task['id']}"
    original = client.post(f"{url}/schedule", json={"start": "2027-01-11T09:00",
                                                   "planned_minutes": 90, "locked": True}).get_json()
    preview = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    assert preview["metrics"]["scheduled_tasks"] == 0
    failure, = preview["infeasible"]
    assert failure["existing_kept"] and failure["code"] == "split_unplaced"
    assert client.get(url).get_json()["allocations"] == original["allocations"]
    assert original["unallocated_minutes"] == 45


def test_effort_edits_normalize_integer_strings_before_reconciling(planning_day):
    client, _ = planning_day
    task = client.post("/tasks", json={"title": "Field notes", "duration": "120",
                                      "max_blocks": 3, "min_block_minutes": "30"}).get_json()
    url = f"/tasks/{task['id']}"
    scheduled = client.post(f"{url}/schedule", json={"start": "2027-01-11T09:00", "planned_minutes": "45"})
    assert scheduled.status_code == 200
    updated = client.put(url, json={"remaining_minutes": "90", "min_block_minutes": "35"})
    assert updated.status_code == 200
    assert updated.get_json()["remaining_minutes"] == 90
    assert updated.get_json()["future_allocated_minutes"] == 45
    assert updated.get_json()["original_duration"] == 120


def test_calendar_removal_preserves_elapsed_and_in_progress_work(planning_day):
    client, clock = planning_day
    task = client.post("/tasks", json={"title": "Field notes", "duration": 120, "max_blocks": 3}).get_json()
    url = f"/tasks/{task['id']}"
    for start in ("09:00", "10:00", "14:00"):
        response = client.post(f"{url}/schedule", json={"start": f"2027-01-11T{start}", "planned_minutes": 40})
        assert response.status_code == 200
    elapsed, ongoing, upcoming = response.get_json()["allocations"]
    clock[0] = datetime(2027, 1, 11, 10, 15)
    for block in (elapsed, ongoing):
        assert client.delete(f"/events/{block['id']}").status_code == 409
        assert client.put(f"/events/{block['id']}", json={
            "start": "2027-01-11T15:00", "end": "2027-01-11T15:40",
        }).status_code == 400
    assert client.post(f"{url}/unschedule").get_json()["allocations"] == [
        {**elapsed, "active": False}, ongoing,
    ]
    assert client.post("/undo").status_code == 200
    assert client.get(url).get_json()["allocations"][-1] == upcoming


def test_calendar_resize_cannot_change_split_effort_or_original_estimate(planning_day):
    client, _ = planning_day
    task = client.post("/tasks", json={"title": "Field notes", "duration": 120, "max_blocks": 3}).get_json()
    url = f"/tasks/{task['id']}"
    response = client.post(f"{url}/schedule", json={"start": "2027-01-11T09:00", "planned_minutes": 45})
    block, = response.get_json()["allocations"]
    resized = client.put(f"/events/{block['id']}", json={
        "start": "2027-01-11T09:00", "end": "2027-01-11T10:00", "duration": 60,
    })
    assert resized.status_code == 400
    assert "cannot be resized" in resized.get_json()["error"]
    after = client.get(url).get_json()
    assert after["allocations"] == [block]
    assert after["original_duration"] == after["duration"] == 120


def test_urgent_work_can_displace_one_split_block_without_moving_a_lock(planning_day):
    client, _ = planning_day
    task = client.post("/tasks", json={"title": "Field notes", "duration": 120, "max_blocks": 2}).get_json()
    url = f"/tasks/{task['id']}"
    for start, locked in (("09:00", False), ("14:00", True)):
        response = client.post(f"{url}/schedule", json={
            "start": f"2027-01-11T{start}", "planned_minutes": 60, "locked": locked,
        })
        assert response.status_code == 200
    first, locked = response.get_json()["allocations"]
    urgent = client.post("/tasks", json={
        "title": "Deadline handoff", "duration": 60, "priority": "high",
        "earliest_start": "2027-01-11T09:00", "deadline": "2027-01-11T10:00",
    }).get_json()
    plan = client.post("/planning/preview", json={"horizon_days": 1}).get_json()
    move, = plan["moves"]
    new, = plan["new_allocations"]
    assert move["id"] == first["id"] and new["task_id"] == urgent["id"]
    assert client.post("/planning/apply", json={field: plan[field] for field in
                       ("plan_id", "moves", "new_allocations")}).status_code == 200
    assert locked in client.get(url).get_json()["allocations"]
    assert client.get(url).get_json()["unallocated_minutes"] == 0
    assert client.post("/undo").status_code == 200
    assert client.get(url).get_json()["allocations"] == [first, locked]
