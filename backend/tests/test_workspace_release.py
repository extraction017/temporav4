from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3

from app import app
from database import SCHEMA_VERSION, db
from focus_clock import Reading
from routes.focus_routes import checkpoint_focus
from utils.datetime_utils import get_schedule_timezone


def _undo(client):
    operation = client.get("/history/undo-status").json["last_operation"]["id"]
    assert client.post("/undo", json={"operation_id": operation}).status_code == 200


def test_focus_uses_server_elapsed_time_and_confirms_unplanned_effort_once(monkeypatch):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    clock = Reading(int(now.timestamp()) * 1000, 1000, 1000)
    monkeypatch.setattr("routes.focus_routes.measure", lambda: clock)
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Work outside the calendar", "duration": 60}).json
    identity = task["id"]

    def focus(status=200, **details):
        response = client.post("/focus", json=details)
        assert response.status_code == status, response.json
        return response.json.get("session")

    session = focus(action="start", task_id=identity)
    key = session["id"]
    focus(409, action="start", task_id=identity)
    clock = Reading(clock.wall_ms + 90000, clock.awake_ms + 90000, clock.uptime_ms + 90000)
    assert app.test_client().get("/focus").json["session"]["active_seconds"] == 90
    assert focus(action="pause", id=key)["active_seconds"] == 90
    clock = Reading(clock.wall_ms + 60000, clock.awake_ms + 60000, clock.uptime_ms + 60000)
    assert focus(action="resume", id=key)["active_seconds"] == 90
    clock = Reading(clock.wall_ms + 30000, clock.awake_ms + 30000, clock.uptime_ms + 30000)
    assert focus(action="finish", id=key)["active_seconds"] == 120
    assert client.get(f"/tasks/{identity}").json["recorded_actual_minutes"] is None
    assert focus(action="confirm", id=key, actual_minutes=18, remaining_minutes=30) is None
    focus(409, action="confirm", id=key, actual_minutes=18)
    report = client.get(f"/tasks/{identity}").json
    assert report["remaining_minutes"] == 30 and report["allocations"] == []
    assert report["unplanned_effort"][0]["minutes"] == 18
    weekly = client.get("/statistics").json["work"]
    assert weekly["unplanned_reports"] == 1 and weekly["actual_minutes"] == 18
    archive = client.get("/backup").data
    _undo(client)
    task = client.get(f"/tasks/{identity}").json
    assert task["remaining_minutes"] == 60 and task["recorded_actual_minutes"] is None
    focus(action="start", task_id=identity)
    verified = client.post("/backup/validate", data=archive, content_type="application/json").json
    assert client.post("/backup/restore", data=archive, content_type="application/json",
                       headers={"If-Match": verified["digest"]}).status_code == 200
    assert client.get("/focus").json["session"] is None
    assert client.get(f"/tasks/{identity}").json["recorded_actual_minutes"] == 18


def test_focus_block_confirmation_reuses_reporting_and_one_undo(monkeypatch):
    zone = get_schedule_timezone()
    planned = datetime(2026, 12, 7, 10, tzinfo=zone)
    now = planned - timedelta(hours=1)
    monkeypatch.setattr("task_service.schedule_now", lambda **_: now)
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Scheduled focus", "duration": 45}).json
    task_id = task["id"]
    response = client.post(f"/tasks/{task_id}/schedule", json={"start": planned.isoformat()})
    assert response.status_code == 200
    block, = response.json["allocations"]
    now = planned + timedelta(minutes=45)
    monkeypatch.setattr("routes.focus_routes.measure", lambda: Reading(int(now.timestamp()) * 1000, 1000, 1000))
    client.put("/personalization", json={"enabled": True})
    payload = {"action": "start", "task_id": task_id, "block_id": block["id"]}
    session = client.post("/focus", json=payload).json["session"]
    command = {"id": session["id"]}
    assert client.post("/focus", json={**command, "action": "finish"}).status_code == 200
    assert client.post("/focus", json={
        **command, "action": "confirm", "actual_minutes": 40, "complete": True, "total_minutes": 42,
    }).status_code == 200
    changed = client.get(f"/tasks/{task_id}").json
    assert changed["status"] == "completed" and changed["actual_duration"] == 42
    actual, = changed["allocations"]
    assert actual["actual_minutes"] == 40 and actual["planned_minutes"] == 45
    with db.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM task_history WHERE json_extract(snapshot, '$.effort_learning_at') IS NOT NULL").fetchone()[0] == 1
    assert client.post("/focus", json=payload).status_code == 400
    _undo(client)
    reverted = client.get(f"/tasks/{task_id}").json
    assert reverted["status"] == "open" and reverted["allocations"][0]["outcome"] == "planned"
    assert client.get("/focus").json["session"] is None


def test_focus_review_keeps_awake_time_across_sleep_clock_changes_and_restart(monkeypatch):
    wall = 1_800_000_000_000
    clock = Reading(wall, 1_000, 1_000)
    monkeypatch.setattr("routes.focus_routes.measure", lambda: clock)
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Long session"}).json
    session = client.post("/focus", json={"action": "start", "task_id": task["id"]}).json["session"]
    # Ten seconds awake, five minutes asleep and a one-hour wall-clock correction.
    clock = Reading(wall + 3_910_000, 11_000, 311_000)
    checkpoint_focus()
    saved = client.get("/focus").json["session"]
    assert saved["active_seconds"] == 10 and saved["excluded_sleep_seconds"] == 300 and saved["clock_changed"]
    monkeypatch.setattr("routes.focus_routes.PROCESS_ID", "replacement-process")
    clock = Reading(clock.wall_ms + 60_000, 71_000, 371_000)
    checkpoint_focus()
    restored = client.get("/focus").json["session"]
    assert restored["state"] == "paused" and restored["active_seconds"] == 10
    assert (datetime.fromisoformat(restored["gap_end"]) - datetime.fromisoformat(restored["gap_start"])).total_seconds() == 60
    resumed = client.post("/focus", json={"action": "resume", "id": session["id"]}).json["session"]
    assert resumed["state"] == "active" and resumed["gap_start"] == restored["gap_start"]
    # A backwards wall adjustment does not subtract measured time.
    clock = Reading(clock.wall_ms - 60_000, 86_000, 386_000)
    checkpoint_focus(pause=True)
    paused = client.get("/focus").json["session"]
    assert paused["state"] == "paused" and paused["active_seconds"] == 25
    assert paused["gap_end"] == restored["gap_end"]
    assert client.get(f"/tasks/{task['id']}").json["recorded_actual_minutes"] is None


def test_focus_can_be_recovered_after_block_and_task_deletion(monkeypatch):
    zone = get_schedule_timezone()
    planned = datetime(2026, 12, 7, 10, tzinfo=zone)
    now = planned - timedelta(hours=1)
    monkeypatch.setattr("task_service.schedule_now", lambda **_: now)
    monkeypatch.setattr("routes.focus_routes.measure", lambda: Reading(int(now.timestamp()) * 1000, 1000, 1000))
    client = app.test_client()
    task_id = client.post("/tasks", json={"title": "Changed focus"}).json["id"]
    block, = client.post(f"/tasks/{task_id}/schedule", json={"start": planned.isoformat()}).json["allocations"]
    now = planned + timedelta(minutes=10)
    session = client.post("/focus", json={"action": "start", "task_id": task_id, "block_id": block["id"]}).json["session"]
    # Simulate the linked allocation disappearing while the open task remains.
    with db.get_connection() as conn:
        conn.execute("DELETE FROM events WHERE id=?", (block["id"],))
    token = {"id": session["id"]}
    finished = client.post("/focus", json={**token, "action": "finish"}).json["session"]
    assert finished["report_target"] == "changed_block"
    report = {**token, "action": "confirm", "actual_minutes": 9}
    assert client.post("/focus", json=report).status_code == 409
    assert client.post("/focus", json={**report, "outside_block": True}).status_code == 200
    assert client.get(f"/tasks/{task_id}").json["unplanned_effort"][0]["minutes"] == 9
    _undo(client)
    assert client.get(f"/tasks/{task_id}").json["recorded_actual_minutes"] is None

    session = client.post("/focus", json={"action": "start", "task_id": task_id}).json["session"]
    assert client.delete(f"/tasks/{task_id}").status_code == 200
    lost_task = client.get("/focus").json["session"]
    assert lost_task["id"] == session["id"] and lost_task["title"] == "Changed focus"
    assert lost_task["report_target"] == "task_unavailable"
    _undo(client)
    assert client.get("/focus").json["session"]["report_target"] == "task"


def test_version_four_migrates_a_checkpoint_without_upgrading_the_archive_format():
    client = app.test_client()
    task = client.post("/tasks", json={"title": "Existing Alpha.7 timer"}).json
    with db.get_connection() as conn:
        conn.executescript("""
            DROP TABLE focus_session;
            CREATE TABLE focus_session (
                singleton INTEGER PRIMARY KEY, id TEXT, task_id INTEGER, block_id INTEGER,
                block_revision TEXT, state TEXT, started_at INTEGER, checkpoint INTEGER,
                active_seconds INTEGER, interrupted INTEGER, boot TEXT
            );
            PRAGMA user_version=4;
        """)
        conn.execute("INSERT INTO focus_session VALUES (1,'legacy',?,NULL,NULL,'active',1800000000,1800000060,60,0,'legacy')",
                     (task["id"],))
    db.init_db()
    checkpoint_focus()
    migrated = client.get("/focus").json["session"]
    assert migrated["title"] == task["title"] and migrated["state"] == "paused"
    assert migrated["active_seconds"] == 60 and migrated["gap_start"]
    from pathlib import Path
    snapshot, = Path(db.db_path).parent.glob("tempora-before-migration-*.sqlite3")
    with closing(sqlite3.connect(snapshot)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 4
        assert conn.execute("SELECT active_seconds FROM focus_session").fetchone()[0] == 60
    with db.get_connection() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert client.get("/backup").json["schema_version"] == 4


def test_reminders_respect_quiet_hours_and_persist_receipts(monkeypatch):
    now = datetime(2026, 12, 7, 17, 15, tzinfo=get_schedule_timezone())
    monkeypatch.setattr("routes.workspace_routes.schedule_now", lambda **_: now)
    client = app.test_client()
    created = client.post("/events", json={
        "title": "Private commitment", "type": "event", "priority": "medium",
        "start": (now + timedelta(minutes=10)).isoformat(), "end": (now + timedelta(minutes=35)).isoformat(),
    })
    assert created.status_code == 201
    settings = "/workspace/settings"
    assert client.post("/reminders/check").json["reminders"] == []
    assert client.put(settings, json={
        "onboarding": "skipped", "reminders": True, "quiet_start": "17:00", "quiet_end": "07:00",
    }).status_code == 200
    assert app.test_client().get(settings).json["onboarding"] == "skipped"
    assert client.post("/reminders/check").json["reminders"] == []
    assert client.put(settings, json={"quiet_start": None, "quiet_end": None}).status_code == 200
    assert client.post("/reminders/check").json["reminders"] == [
        {"label": "Commitment starts soon", "title": None},
    ]
    assert app.test_client().post("/reminders/check").json["reminders"] == []
    assert client.put(settings, json={"quiet_start": "25:00", "quiet_end": "07:00"}).status_code == 400
    assert client.get(settings).json["quiet_start"] is None


def test_daily_review_distinguishes_unconfirmed_and_bulk_updates_rollback(monkeypatch):
    zone = get_schedule_timezone()
    monday = datetime(2026, 12, 7, 9, tzinfo=zone)
    now = monday - timedelta(hours=1)
    for module in ("task_service", "routes.statistics_routes"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: now)
    client = app.test_client()
    one = client.post("/tasks", json={"title": "First task"}).json
    two = client.post("/tasks", json={"title": "Second task", "deadline": (monday + timedelta(days=1)).isoformat()}).json
    assert client.post(f"/tasks/{one['id']}/schedule", json={"start": monday.isoformat()}).status_code == 200
    now = monday + timedelta(hours=2)
    review = client.get("/day-review").json
    assert review["work"]["unconfirmed_blocks"] == 1 and review["work"]["actual_minutes"] is None
    assert review["events"][0]["review_state"] == "unconfirmed"
    assert review["attention"][0]["id"] == two["id"] and review["capacity"]["minutes"] == 360
    versions = [{key: task[key] for key in ("id", "updated_at")} for task in client.get("/tasks").json]
    stale = [versions[0], {**versions[1], "updated_at": "stale"}]
    assert client.put("/tasks/priorities", json={"tasks": stale, "priority": "high"}).status_code == 409
    assert all(task["priority"] == "medium" for task in client.get("/tasks").json)
    assert client.put("/tasks/priorities", json={"tasks": versions, "priority": "high"}).json["updated"] == 2
    assert client.get("/day-review").json["events"][0]["priority"] == "high"
    _undo(client)
    assert all(task["priority"] == "medium" for task in client.get("/tasks").json)
