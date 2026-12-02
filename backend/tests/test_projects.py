from datetime import datetime

import pytest

from app import app


@pytest.fixture
def client(monkeypatch):
    for module in ("task_service", "planning_engine", "routes.project_routes"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: datetime(2027, 1, 11, 8))
    return app.test_client()


def test_project_deadline_constrains_milestone_and_preserves_task_deadline(client):
    project = client.post("/projects", json={"title": "Delivery", "deadline": "2027-01-11T12:00"}).get_json()
    task = client.post("/tasks", json={"title": "Publish", "duration": 90, "project_id": project["id"],
                                       "is_milestone": True, "deadline": "2027-01-11T17:00"}).get_json()
    path = f"/tasks/{task['id']}"
    assert task["deadline"] == "2027-01-11T17:00"
    assert task["effective_deadline"].startswith("2027-01-11T12:00")
    assert client.post(f"{path}/schedule", json={"start": "2027-01-11T11:00"}).status_code == 400
    preview = client.post("/planning/preview").get_json()
    placement, = preview["new_allocations"]
    assert placement["new_end"] <= "2027-01-11T12:00:00"
    assert client.get("/projects").get_json()[0]["deadline_risk_ids"] == [task["id"]]
    payload = {field: preview[field] for field in ("plan_id", "moves", "new_allocations")}
    assert client.post("/planning/apply", json=payload).status_code == 200
    summary, = client.get("/projects").get_json()
    assert summary["milestone_ids"] == [task["id"]]
    assert summary["deadline_risk_ids"] == [] and summary["allocated_minutes"] == 90
    assert client.post(f"{path}/complete").status_code == 200
    project_url = f"/projects/{project['id']}"
    assert client.put(project_url, json={"status": "completed"}).status_code == 200
    assert client.post(f"{path}/reopen").status_code == 409
    assert client.post("/undo").get_json()["operation"] == "project"
    assert client.get("/projects").get_json()[0]["status"] == "active"
    assert client.post(f"{path}/reopen").status_code == 200


def test_project_changes_invalidate_previews_and_keep_protected_work(client):
    project = client.post("/projects", json={"title": "Delivery"}).get_json()
    part = client.post("/tasks", json={"title": "Implementation", "project_id": project["id"]}).get_json()
    path = f"/tasks/{part['id']}"
    successor = client.post("/tasks", json={"title": "Review", "prerequisite_ids": [part["id"]]}).get_json()
    block = client.post(f"{path}/schedule", json={"start": "2027-01-11T14:00", "locked": True}).get_json()["allocations"][0]
    preview = client.post("/planning/preview").get_json()
    assert [item["task_id"] for item in preview["new_allocations"]] == [successor["id"]]
    assert client.put(f"/projects/{project['id']}", json={"deadline": "2027-01-11T12:00"}).status_code == 200
    payload = {field: preview[field] for field in ("plan_id", "moves", "new_allocations")}
    assert client.post("/planning/apply", json=payload).status_code == 409
    next_preview = client.post("/planning/preview").get_json()
    issues = {item["task_id"]: item for item in next_preview["infeasible"]}
    assert issues[part["id"]]["existing_kept"]
    assert issues[successor["id"]]["code"] == "unresolved_prerequisite"
    assert client.get(path).get_json()["allocations"][0] == block
    assert client.get("/projects").get_json()[0]["deadline_risk_ids"] == [part["id"]]


def test_pausing_a_project_preserves_the_inbox_and_prevents_new_placements(client):
    project = client.post("/projects", json={"title": "Parked", "status": "paused"}).get_json()
    task = client.post("/tasks", json={"title": "Hold", "project_id": project["id"]}).get_json()
    assert client.post(f"/tasks/{task['id']}/schedule", json={"start": "2027-01-11T09:00"}).status_code == 400
    draft = client.post("/planning/preview").get_json()
    assert draft["new_allocations"] == []
    assert draft["infeasible"][0]["code"] == "project_inactive"
    assert client.put(f"/projects/{project['id']}", json={"status": "completed"}).status_code == 400
    assert client.put(f"/tasks/{task['id']}", json={"is_milestone": True}).status_code == 200
    assert client.put(f"/tasks/{task['id']}", json={"project_id": None}).get_json()["is_milestone"] is False
