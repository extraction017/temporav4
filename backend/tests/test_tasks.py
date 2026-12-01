import sqlite3

from app import app
from database import DatabaseManager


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


def test_allocated_task_metadata_is_authoritative_and_calendar_projects_it():
    client = app.test_client()
    task = client.post("/tasks", json={
        "title": "Original", "duration": 30, "deadline": "2099-01-02T18:00:00",
    }).get_json()
    allocated = client.post(
        f"/tasks/{task['id']}/schedule", json={"start": "2099-01-01T10:00:00"}
    ).get_json()
    updated = client.put(
        f"/tasks/{task['id']}", json={"title": "Updated", "priority": "high"}
    ).get_json()
    event = next(item for item in client.get("/events").get_json() if item["id"] == allocated["allocation"]["id"])
    assert updated["title"] == event["title"] == "Updated"
    assert event["priority"] == "high"


def test_task_and_unrelated_event_id_collision_does_not_change_allocation_identity():
    client = app.test_client()
    fixed = client.post("/events", json={
        "title": "Fixed", "priority": "medium", "type": "event",
        "category": "Work", "start": "2099-01-01T10:00:00",
        "end": "2099-01-01T11:00:00",
    }).get_json()
    task = client.post("/tasks", json={"title": "Inbox", "duration": 30}).get_json()
    assert task["id"] == fixed["id"]
    preview = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    assert all(item["task_id"] == task["id"] for item in preview["new_allocations"])


def test_invalid_manual_allocation_is_rejected():
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Bounded", "duration": 30,
                                       "earliest_start": "2099-01-01T10:00:00",
                                       "deadline": "2099-01-01T12:00:00"}).get_json()
    response = client.post(
        f"/tasks/{task['id']}/schedule",
        json={"start": "2099-01-01T09:00:00", "end": "2099-01-01T09:30:00"},
    )
    assert response.status_code == 400


def test_actual_legacy_schema_migrates_without_duplicate_task(tmp_path):
    path = tmp_path / "legacy-alpha2.sqlite3"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            priority TEXT NOT NULL, type TEXT NOT NULL, category TEXT NOT NULL,
            start_time TEXT NOT NULL, end_time TEXT NOT NULL, locked INTEGER DEFAULT 0,
            parent_id INTEGER, series_id TEXT, duration INTEGER, frequency INTEGER,
            earliest_start TEXT, deadline TEXT, preferred_time TEXT, notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE event_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER NOT NULL,
            operation TEXT NOT NULL, snapshot TEXT NOT NULL,
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP, operation_details TEXT
        );
        INSERT INTO events (
            title, priority, type, category, start_time, end_time, locked,
            duration, earliest_start, deadline, preferred_time, notes
        ) VALUES (
            'Legacy task', 'high', 'floating', 'Work',
            '2099-01-01T10:00:00', '2099-01-01T10:30:00', 1,
            30, '2099-01-01T09:00:00', '2099-01-01T18:00:00',
            '{"enabled":true,"start":"10:00","end":"12:00"}', 'legacy notes'
        );
        INSERT INTO event_history (event_id, operation, snapshot)
        VALUES (1, 'create', '{"id":1,"title":"Legacy task"}');
        """
    )
    conn.commit()
    conn.close()
    migrated = DatabaseManager(path)
    migrated.init_db()
    migrated.init_db()
    with migrated.get_connection() as check:
        task = check.execute("SELECT * FROM tasks").fetchone()
        event = check.execute("SELECT * FROM events WHERE id = 1").fetchone()
        history = check.execute("SELECT COUNT(*) AS count FROM event_history").fetchone()
    assert task["title"] == "Legacy task"
    assert task["notes"] == "legacy notes"
    assert event["task_id"] == task["id"]
    assert event["locked"] == 1
    assert history["count"] == 1


def _scheduled_task(client, title="Scheduled", duration=30):
    task = client.post("/tasks", json={
        "title": title, "duration": duration,
        "earliest_start": "2099-01-01T09:00:00",
        "deadline": "2099-01-01T18:00:00",
    }).get_json()
    allocation = client.post(
        f"/tasks/{task['id']}/schedule",
        json={"start": "2099-01-01T10:00:00"},
    ).get_json()
    return task, allocation


def test_title_only_edit_preserves_a_valid_allocation():
    client = app.test_client()
    task, allocation = _scheduled_task(client)

    response = client.put(f"/tasks/{task['id']}", json={"title": "Renamed"})

    assert response.status_code == 200
    updated = response.get_json()
    assert updated["title"] == "Renamed"
    assert updated["allocation"]["id"] == allocation["allocation"]["id"]


def test_duration_change_invalidates_unlocked_allocation_and_records_unschedule():
    client = app.test_client()
    task, allocation = _scheduled_task(client)

    response = client.put(f"/tasks/{task['id']}", json={"duration": 60})

    assert response.status_code == 200
    updated = response.get_json()
    assert updated["scheduled"] is False
    with client.application.test_request_context():
        from database import db
        with db.get_connection() as conn:
            history = conn.execute(
                "SELECT operation FROM task_history WHERE task_id = ? "
                "ORDER BY id DESC LIMIT 2", (task["id"],)
            ).fetchall()
    assert [row["operation"] for row in history] == ["update", "unschedule"]


def test_combined_calendar_task_update_is_atomic_on_rejected_time_change():
    client = app.test_client()
    task, allocation = _scheduled_task(client, title="Original")
    anchor = client.post("/events", json={
        "title": "Anchor", "priority": "medium", "type": "event",
        "category": "Work", "start": "2099-01-01T11:00:00",
        "end": "2099-01-01T12:00:00",
    })
    assert anchor.status_code == 201

    response = client.put(
        f"/events/{allocation['allocation']['id']}",
        json={
            "title": "Should not commit",
            "start": "2099-01-01T11:30:00",
            "end": "2099-01-01T12:00:00",
        },
    )

    assert response.status_code == 409
    current = client.get(f"/tasks/{task['id']}").get_json()
    assert current["title"] == "Original"
    assert current["allocation"]["start"] == "2099-01-01T10:00:00"


def test_partial_task_bounds_reject_an_invalid_result_without_changes():
    client = app.test_client()
    task = client.post("/tasks", json={
        "title": "Bounded", "duration": 30,
        "earliest_start": "2099-01-01T09:00:00",
        "deadline": "2099-01-01T18:00:00",
    }).get_json()

    response = client.put(
        f"/tasks/{task['id']}", json={"earliest_start": "2099-01-02T09:00:00"}
    )

    assert response.status_code == 400
    assert client.get(f"/tasks/{task['id']}").get_json()["earliest_start"] == (
        "2099-01-01T09:00:00"
    )


def test_ambiguous_manual_allocation_is_rejected():
    client = app.test_client()
    task = client.post("/tasks", json={
        "title": "DST", "duration": 30,
        "earliest_start": "2099-10-25T01:00:00",
        "deadline": "2099-10-25T04:00:00",
    }).get_json()

    response = client.post(
        f"/tasks/{task['id']}/schedule",
        json={"start": "2099-10-25T02:30:00", "end": "2099-10-25T03:00:00"},
    )

    assert response.status_code == 400


def test_task_completion_undo_restores_lifecycle_and_allocation():
    client = app.test_client()
    task, allocation = _scheduled_task(client)

    completed = client.post(f"/tasks/{task['id']}/complete")
    undone = client.post("/undo")

    assert completed.status_code == 200
    assert undone.status_code == 200
    restored = client.get(f"/tasks/{task['id']}").get_json()
    assert restored["status"] == "open"
    assert restored["allocation"]["id"] == allocation["allocation"]["id"]


def test_task_unschedule_undo_restores_the_same_allocation():
    client = app.test_client()
    task, allocation = _scheduled_task(client)

    removed = client.post(f"/tasks/{task['id']}/unschedule")
    undone = client.post("/undo")

    assert removed.status_code == 200
    assert undone.status_code == 200
    restored = client.get(f"/tasks/{task['id']}").get_json()
    assert restored["allocation"]["id"] == allocation["allocation"]["id"]
