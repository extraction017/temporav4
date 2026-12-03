from datetime import datetime

from app import app


def test_weekly_statistics_do_not_double_count_work_or_infer_unreported_effort(monkeypatch):
    clock = [datetime(2027, 1, 11, 8)]
    for module in ("task_service", "routes.statistics_routes"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: clock[0])
    client = app.test_client()
    project = client.post("/projects", json={"title": "Delivery"}).get_json()
    completed = client.post("/tasks", json={"title": "Design", "duration": 120, "max_blocks": 3,
                                           "project_id": project["id"], "is_milestone": True}).get_json()["id"]
    ongoing = client.post("/tasks", json={"title": "Research", "duration": 60,
                                         "project_id": project["id"]}).get_json()["id"]
    for task, start, duration in ((completed, "09:00", 60), (ongoing, "10:00", 60)):
        response = client.post(f"/tasks/{task}/schedule", json={"start": f"2027-01-11T{start}", "planned_minutes": duration})
        assert response.status_code == 200
    absent = client.get("/statistics").get_json()["work"]
    assert absent["planned_minutes"] == 120 and absent["actual_minutes"] is None
    for task, minutes in ((completed, 55), (ongoing, 42)):
        block, = client.get(f"/tasks/{task}").get_json()["allocations"]
        clock[0] = datetime(2027, 1, 11, 12)
        assert client.put(f"/tasks/{task}/allocations/{block['id']}/report", json={"outcome": "completed",
                                                                                "actual_minutes": minutes}).status_code == 200
    assert client.post(f"/tasks/{completed}/complete", json={"actual_duration": 150}).status_code == 200
    summary = client.get("/statistics").get_json()
    assert summary["work"] == {
        "planned_minutes": 120, "actual_minutes": 97, "completed_tasks": 1,
        "unattributed_minutes": 95, "inconsistent_task_reports": 0,
        "completed_blocks": 2, "missed_blocks": 0, "actual_task_reports": 1, "actual_block_reports": 2,
        "estimate_comparisons": 1, "mean_absolute_error_minutes": 30, "mean_estimate_difference_minutes": 30,
        "unconfirmed_blocks": 0, "unplanned_reports": 0,
    }
    assert summary["open_work"] == {"remaining_minutes": 60, "allocated_minutes": 0,
                                    "unallocated_minutes": 60, "unresolved_tasks": 1}
    assert summary["projects"][0]["completed_tasks"] == 1
    assert client.get("/statistics?week_offset=-1").get_json()["work"]["actual_minutes"] is None
    assert client.put(f"/tasks/{completed}/actual-effort", json={"actual_duration": 130}).status_code == 200
    assert client.get("/statistics").get_json()["work"]["unattributed_minutes"] == 75
    assert client.post("/undo").status_code == 200
    assert client.get("/statistics").get_json()["work"]["unattributed_minutes"] == 95


def test_completion_and_corrections_preserve_dated_effort_across_weeks(monkeypatch):
    clock = [datetime(2027, 1, 11, 8)]
    for module in ("task_service", "routes.statistics_routes"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: clock[0])
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Design", "duration": 300, "max_blocks": 2}).get_json()
    path = f"/tasks/{task['id']}"
    for day, minutes in ((11, 120), (18, 180)):
        response = client.post(f"{path}/schedule", json={
            "start": f"2027-01-{day}T09:00", "planned_minutes": minutes,
        })
        assert response.status_code == 200
        block = response.get_json()["allocations"][-1]
        clock[0] = datetime(2027, 1, day, 13)
        assert client.put(f"{path}/allocations/{block['id']}/report", json={
            "outcome": "completed", "actual_minutes": minutes,
        }).status_code == 200
    assert client.post(f"{path}/complete", json={"actual_duration": 300}).status_code == 200

    def summary(offset):
        return client.get(f"/statistics?week_offset={offset}").get_json()["work"]

    assert summary(-1)["actual_minutes"] == 120
    assert summary(0)["actual_minutes"] == 180
    assert summary(0)["unattributed_minutes"] == 0
    assert client.put(f"{path}/actual-effort", json={"actual_duration": 330}).status_code == 200
    assert summary(0)["unattributed_minutes"] == 30
    assert summary(0)["actual_minutes"] == 180
    assert client.put(f"{path}/actual-effort", json={"actual_duration": 290}).status_code == 200
    assert summary(0)["inconsistent_task_reports"] == 1
    assert summary(-1)["actual_minutes"] == 120
    assert client.post("/undo").status_code == 200
    assert summary(0)["unattributed_minutes"] == 30
    assert summary(0)["inconsistent_task_reports"] == 0
