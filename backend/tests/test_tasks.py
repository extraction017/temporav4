import sqlite3
from datetime import datetime, timedelta

import pytest

from app import app
from database import DatabaseManager, db


def test_preview_preserves_a_valid_allocation_that_cannot_be_moved(monkeypatch):
    now = datetime(2027, 1, 11, 8)
    monkeypatch.setattr("planning_engine.schedule_now", lambda **_: now)
    monkeypatch.setattr("task_service.schedule_now", lambda **_: now)
    client = app.test_client()
    day = now.date().isoformat()
    start, end = f"{day}T10:00:00", f"{day}T11:00:00"
    quiet = client.post("/tasks", json={
        "title": "Already allocated", "priority": "low", "duration": 60,
        "earliest_start": start, "deadline": end,
    }).get_json()
    assert client.post(f"/tasks/{quiet['id']}/schedule", json={"start": start}).status_code == 200
    urgent = client.post("/tasks", json={
        "title": "Urgent inbox task", "priority": "high", "duration": 60,
        "earliest_start": start, "deadline": end,
    }).get_json()
    other = client.post("/tasks", json={
        "title": "Independent task", "duration": 60,
        "earliest_start": end, "deadline": f"{day}T12:00:00",
    }).get_json()

    preview = client.post("/planning/preview", json={"horizon_days": 3}).get_json()
    assert [item["task_id"] for item in preview["new_allocations"]] == [other["id"]]
    assert [item["task_id"] for item in preview["infeasible"]] == [urgent["id"]]
    assert client.post("/planning/apply", json={
        key: preview[key] for key in ("plan_id", "moves", "new_allocations")
    }).status_code == 200
    assert client.get(f"/tasks/{quiet['id']}").get_json()["allocations"][0]["start"] == start
    assert client.get(f"/tasks/{urgent['id']}").get_json()["allocations"] == []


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
    assert reopened.get_json()["allocations"] == []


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
        conn.execute("PRAGMA user_version = 2")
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
    event = next(item for item in client.get("/events").get_json() if item["id"] == allocated["allocations"][0]["id"])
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
    assert updated["allocations"][0]["id"] == allocation["allocations"][0]["id"]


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
        f"/events/{allocation["allocations"][0]['id']}",
        json={
            "title": "Should not commit",
            "start": "2099-01-01T11:30:00",
            "end": "2099-01-01T12:00:00",
        },
    )

    assert response.status_code == 409
    current = client.get(f"/tasks/{task['id']}").get_json()
    assert current["title"] == "Original"
    assert current["allocations"][0]["start"] == "2099-01-01T10:00:00"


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
    assert restored["allocations"][0]["id"] == allocation["allocations"][0]["id"]


def test_task_unschedule_undo_restores_the_same_allocation():
    client = app.test_client()
    task, allocation = _scheduled_task(client)

    removed = client.post(f"/tasks/{task['id']}/unschedule")
    undone = client.post("/undo")

    assert removed.status_code == 200
    assert undone.status_code == 200
    restored = client.get(f"/tasks/{task['id']}").get_json()
    assert restored["allocations"][0]["id"] == allocation["allocations"][0]["id"]

def _allocated_task(client, *, locked=False):
    task = client.post("/tasks", json={"title": "Scheduled work", "duration": 30}).get_json()
    response = client.post(
        f"/tasks/{task['id']}/schedule", json={"start": "2099-01-02T10:00:00", "locked": locked},
    )
    assert response.status_code == 200
    return response.get_json()


def _database_state():
    with db.get_connection() as conn:
        return list(conn.iterdump())


def test_locked_allocation_requires_a_separate_unlock_before_a_valid_move():
    client = app.test_client()
    task = _allocated_task(client, locked=True)
    event = f"/events/{task["allocations"][0]['id']}"
    move = {"start": "2099-01-02T11:00:00+01:00", "end": "2099-01-02T11:30:00+01:00"}
    baseline = _database_state()

    assert client.put(event, json=move).status_code == 409
    assert client.put(event, json={**move, "locked": False}).status_code == 409
    assert client.delete(event).status_code == 409
    assert client.put(f"/tasks/{task['id']}", json={"duration": 60}).status_code == 400
    assert _database_state() == baseline

    assert client.post(f"{event}/lock").get_json()["event"]["locked"] is False
    assert client.put(event, json=move).status_code == 200
    assert client.post("/undo").get_json()["operation"] == "update"
    assert client.get(f"/tasks/{task['id']}").get_json()["allocations"][0] == {
        **task["allocations"][0], "locked": False,
    }


@pytest.mark.parametrize("operation", ["complete", "unschedule"])
def test_undo_rejects_an_occupied_former_slot_without_mutating_the_database(operation):
    client = app.test_client()
    task = _allocated_task(client)
    assert client.post(f"/tasks/{task['id']}/{operation}").status_code == 200
    # A commitment without an undo entry leaves the task action at the top.
    db.create_event({
        "title": "New commitment", "type": "event", "priority": "high",
        "start": task["allocations"][0]["start"], "end": task["allocations"][0]["end"],
    })
    state = _database_state()
    rejected = client.post("/undo")
    assert rejected.status_code == 409
    assert "occupied" in rejected.get_json()["message"]
    assert _database_state() == state


def test_same_second_actions_use_database_operation_order_and_preserve_task_facts():
    client = app.test_client()
    task = _allocated_task(client)
    fixed = client.post("/events", json={
        "title": "Appointment", "type": "event", "priority": "high",
        "start": "2099-01-02T12:00:00", "end": "2099-01-02T13:00:00",
    }).get_json()
    assert client.post(f"/tasks/{task['id']}/complete").status_code == 200
    with db.get_connection() as conn:
        for table in ("task_history", "event_history"):
            conn.execute(f"UPDATE {table} SET timestamp = CURRENT_TIMESTAMP")

    assert client.get("/history/undo-status").get_json()["last_operation"]["type"] == "complete"
    assert client.post("/undo").get_json()["operation"] == "complete"
    assert client.get(f"/tasks/{task['id']}").get_json()["allocations"][0] == task["allocations"][0]
    fact = db.execute_query("SELECT undone_at FROM task_history WHERE operation = 'complete'")[0]
    assert fact["undone_at"]
    assert client.post("/undo").get_json()["event_id"] == fixed["id"]
    assert db.get_event_by_id(fixed["id"]) is None
    assert client.post("/undo").get_json()["operation"] == "schedule"
    assert client.post("/undo").get_json()["operation"] == "create"
    assert client.get(f"/tasks/{task['id']}").status_code == 404
    assert all(fact["undone_at"] for fact in db.execute_query("SELECT undone_at FROM task_history"))
    assert not client.get("/history/undo-status").get_json()["can_undo"]


def test_mixed_plan_undo_restores_the_original_allocation_and_inbox(monkeypatch):
    now = datetime(2027, 1, 11, 8)
    monkeypatch.setattr("planning_engine.schedule_now", lambda **_: now)
    monkeypatch.setattr("task_service.schedule_now", lambda **_: now)
    client = app.test_client()
    day = now.date().isoformat()
    moving = client.post("/tasks", json={
        "title": "Flexible work", "priority": "low", "duration": 60,
        "earliest_start": f"{day}T09:00:00", "deadline": f"{day}T17:00:00",
    }).get_json()
    previous = client.post(
        f"/tasks/{moving['id']}/schedule", json={"start": f"{day}T10:00:00"},
    ).get_json()["allocations"][0]
    inbox = client.post("/tasks", json={
        "title": "Urgent inbox task", "priority": "high", "duration": 60,
        "earliest_start": f"{day}T10:00:00", "deadline": f"{day}T11:00:00",
    }).get_json()
    preview = client.post("/planning/preview", json={"horizon_days": 3}).get_json()
    assert [move["id"] for move in preview["moves"]] == [previous["id"]]
    assert [item["task_id"] for item in preview["new_allocations"]] == [inbox["id"]]
    assert client.post("/planning/apply", json={
        key: preview[key] for key in ("plan_id", "moves", "new_allocations")
    }).status_code == 200
    assert client.get(f"/tasks/{moving['id']}").get_json()["allocations"][0]["start"] != previous["start"]
    assert client.get(f"/tasks/{inbox['id']}").get_json()["allocations"][0]["start"] == previous["start"]

    assert client.post("/undo").get_json()["operation"] == "optimize"
    assert client.get(f"/tasks/{moving['id']}").get_json()["allocations"][0] == previous
    assert client.get(f"/tasks/{inbox['id']}").get_json()["allocations"] == []
    facts = db.execute_query(
        "SELECT operation, undone_at FROM task_history WHERE undone_at IS NOT NULL ORDER BY id"
    )
    assert [fact["operation"] for fact in facts] == ["update", "schedule"]


@pytest.mark.parametrize("interval", [
    {"start": "2099-10-25T02:15:00+02:00", "end": "2099-10-25T02:45:00+02:00"},
    {"start": "2099-10-25T02:15:00+01:00", "end": "2099-10-25T02:45:00+01:00"},
    {"start": "2099-10-25T01:45:00+02:00"},
])
def test_repeated_hour_allocation_endpoints_cannot_be_persisted(interval):
    db.update_user_preferences({
        "availability": [[["01:00", "05:00"]]] * 7, "sleep_start": "19:00", "sleep_end": "00:00",
    })
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Overnight work", "duration": 30}).get_json()
    before = _database_state()
    rejected = client.post(f"/tasks/{task['id']}/schedule", json=interval)
    assert rejected.status_code == 400
    assert "Ambiguous local time" in rejected.get_json()["error"]
    assert _database_state() == before


def test_legacy_task_history_is_preserved_and_does_not_block_safe_calendar_undo():
    client = app.test_client()
    task = _allocated_task(client)
    with db.get_connection() as conn:
        conn.execute("DELETE FROM event_history")  # Records from before operation IDs.
    fixed = client.post("/events", json={
        "title": "Appointment", "type": "event", "priority": "high",
        "start": "2099-01-02T12:00:00", "end": "2099-01-02T13:00:00",
    }).get_json()
    with db.get_connection() as conn:
        conn.execute("UPDATE task_history SET timestamp = '2099-01-01 00:00:00'")

    assert client.post("/undo").get_json()["event_id"] == fixed["id"]
    assert client.post("/undo").status_code == 404
    assert client.get(f"/tasks/{task['id']}").get_json()["allocations"][0] == task["allocations"][0]
    assert len(db.execute_query("SELECT id FROM task_history")) == 2


def test_calendar_task_creation_with_allocation_is_one_operation():
    client = app.test_client()
    response = client.post("/events", json={
        "title": "Calendar capture", "type": "floating", "priority": "medium",
        "duration": 30, "earliest_start": "2099-01-02T09:00:00",
        "deadline": "2099-01-02T12:00:00",
    })
    assert response.status_code == 201
    task = response.get_json()
    assert task["allocations"][0]
    assert client.post("/undo").get_json()["operation"] == "create"
    assert client.get(f"/tasks/{task['id']}").status_code == 404
    assert db.get_event_by_id(task["allocations"][0]["id"]) is None
    assert client.post("/undo").status_code == 404

def test_upgrade_preserves_existing_lifecycle_facts_when_a_task_is_deleted(isolated_database):
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Task with legacy history"}).get_json()
    with isolated_database.get_connection() as conn:
        conn.executescript("""
            ALTER TABLE task_history RENAME TO new_task_history;
            CREATE TABLE task_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                operation TEXT NOT NULL, snapshot TEXT NOT NULL,
                timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO task_history (id, task_id, operation, snapshot, timestamp)
            SELECT id, task_id, operation, snapshot, timestamp FROM new_task_history;
            DROP TABLE new_task_history;
            DELETE FROM event_history;
            PRAGMA user_version = 2;
        """)
    isolated_database.init_db()
    isolated_database.init_db()
    assert client.delete(f"/tasks/{task['id']}").status_code == 200
    assert [row["operation"] for row in db.execute_query(
        "SELECT operation FROM task_history ORDER BY id"
    )] == ["create", "delete"]
    assert client.post("/undo").get_json()["operation"] == "delete"
    assert client.get(f"/tasks/{task['id']}").get_json() == task
