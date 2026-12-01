from app import app


def test_task_can_be_created_without_an_allocation():
    client = app.test_client()
    response = client.post("/tasks", json={
        "title": "Inbox task",
        "duration": 30,
        "deadline": "2099-01-02T18:00:00",
    })
    assert response.status_code == 201
    task = response.get_json()
    assert task["scheduled"] is False
    assert client.get("/tasks").get_json()[0]["id"] == task["id"]


def test_completion_preserves_identity_and_reopen_does_not_restore_allocation():
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Finish me"}).get_json()
    completed = client.post(f"/tasks/{task['id']}/complete")
    assert completed.status_code == 200
    assert completed.get_json()["status"] == "completed"
    reopened = client.post(f"/tasks/{task['id']}/reopen")
    assert reopened.status_code == 200
    assert reopened.get_json()["id"] == task["id"]
    assert reopened.get_json()["allocation"] is None


def test_task_allocation_can_be_removed_without_removing_task():
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Schedule me", "duration": 30}).get_json()
    allocated = client.post(
        f"/tasks/{task['id']}/schedule",
        json={"start": "2099-01-01T10:00:00"},
    ).get_json()
    assert allocated["scheduled"] is True
    unscheduled = client.post(f"/tasks/{task['id']}/unschedule").get_json()
    assert unscheduled["id"] == task["id"]
    assert unscheduled["scheduled"] is False


def test_legacy_floating_event_is_migrated_once(isolated_database):
    with isolated_database.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO events (
                title, priority, type, category, start_time, end_time, duration,
                earliest_start, deadline, notes
            ) VALUES ('Legacy', 'high', 'floating', 'Work',
                      '2099-01-01T10:00:00', '2099-01-01T10:30:00', 30,
                      '2099-01-01T09:00:00', '2099-01-01T18:00:00', 'Keep me')
            """
        )
    isolated_database.init_db()
    tasks = isolated_database.execute_query("SELECT * FROM tasks")
    assert len(tasks) == 1
    assert tasks[0]["title"] == "Legacy"
    assert isolated_database.execute_query(
        "SELECT id FROM events WHERE task_id = ?", (tasks[0]["id"],)
    )
    isolated_database.init_db()
    assert len(isolated_database.execute_query("SELECT * FROM tasks")) == 1


def test_preview_includes_an_inbox_task_and_apply_allocates_it():
    client = app.test_client()
    task = client.post("/tasks", json={
        "title": "Plan me",
        "duration": 30,
        "deadline": "2099-01-02T18:00:00",
    }).get_json()
    preview = client.post("/planning/preview", json={"horizon_days": 2})
    assert preview.status_code == 200
    data = preview.get_json()
    allocation = next(item for item in data["new_allocations"] if item["task_id"] == task["id"])
    applied = client.post("/planning/apply", json={
        "plan_id": data["plan_id"],
        "moves": data["moves"],
        "new_allocations": data["new_allocations"],
    })
    assert applied.status_code == 200
    assert client.get(f"/tasks/{task['id']}").get_json()["scheduled"] is True
