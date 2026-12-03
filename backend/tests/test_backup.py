import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
import pytest

import backup
from app import app
from database import DB_FILE, SCHEMA_VERSION, db
from utils.datetime_utils import resolve_local_datetime


def create_task(client, title, **fields):
    response = client.post("/tasks", json={"title": title, "duration": 30, **fields})
    assert response.status_code == 201, response.get_json()
    return response.get_json()["id"]


def download(client):
    response = client.get("/backup")
    assert response.status_code == 200
    assert response.headers["Content-Disposition"].startswith("attachment; filename=tempora-backup-")
    return response.data


def restore(client, raw):
    summary = client.post("/backup/validate", data=raw, content_type="application/json")
    assert summary.status_code == 200, summary.get_json()
    return client.post("/backup/restore", data=raw, content_type="application/json",
                       headers={"If-Match": f'"{summary.json["digest"]}"'})


def archive_with_change(raw, table, column, value, *, row=0):
    payload = json.loads(raw)
    with db.get_connection() as conn:
        columns = sorted(entry["name"] for entry in conn.execute(f"PRAGMA table_info({table})"))
    payload["tables"][table][row][columns.index(column)] = value
    return checksum(payload)


def checksum(payload):
    payload.pop("checksum", None)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    payload["checksum"] = hashlib.sha256(encoded).hexdigest()
    return json.dumps(payload).encode()


@pytest.mark.parametrize("table,column,value", [
    ("projects", "deadline", "next week"),
    ("tasks", "completed_at", "2026-01-01T10:00:00+00:00"),
    ("events", "start_time", "2099-01-05 10:00:00"),
    ("events", "end_time", "2099-01-05T11:00:00"),
    ("events", "duration", 29),
    ("events", "parent_id", 1),
    ("events", "task_id", None),
    ("events", "task_id", 99),
    ("events", "task_id", 2),
    ("tasks", "remaining_minutes", 20),
    ("task_history", "timestamp", "2026-01-01"),
])
def test_checksummed_invalid_domain_values_are_rejected(table, column, value):
    client = app.test_client()
    project = client.post("/projects", json={"title": "Project"}).json["id"]
    task = create_task(client, "Scheduled", project_id=project)
    create_task(client, "A different task that could fit")
    assert client.post(f"/tasks/{task}/schedule", json={"start": "2099-01-05T10:00:00"}).status_code == 200
    raw = archive_with_change(download(client), table, column, value)
    headers = {"Content-Type": "application/json", "If-Match": f'"{hashlib.sha256(raw).hexdigest()}"'}
    assert client.post("/backup/validate", data=raw, headers=headers).status_code == 400
    assert client.post("/backup/restore", data=raw, headers=headers).status_code == 400
    assert client.get(f"/tasks/{task}").json["title"] == "Scheduled"


def test_overlap_and_split_budget_are_verified_with_valid_checksums():
    client = app.test_client()
    task = create_task(client, "Two blocks", duration=90, max_blocks=2)
    for start in ("2099-01-05T10:00:00", "2099-01-05T11:00:00"):
        assert client.post(f"/tasks/{task}/schedule", json={"start": start, "planned_minutes": 45}).status_code == 200
    raw = download(client)
    malformed = (
        archive_with_change(raw, "events", "start_time", "2099-01-05T10:30:00", row=1),
        archive_with_change(raw, "tasks", "max_blocks", 1),
        archive_with_change(raw, "tasks", "min_block_minutes", 50),
        archive_with_change(raw, "tasks", "remaining_minutes", 80),
    )
    for candidate in malformed:
        assert client.post("/backup/validate", data=candidate, content_type="application/json").status_code == 400
    assert len(client.get(f"/tasks/{task}").json["allocations"]) == 2


def test_fixed_commitments_cannot_overlap_or_own_task_work():
    client = app.test_client()
    task = create_task(client, "An unscheduled task")
    for start in ("2099-01-05T10:00:00", "2099-01-06T10:00:00"):
        assert client.post("/events", json={
            "title": "Commitment", "priority": "medium", "start": start, "end": f"{start[:10]}T11:00:00",
        }).status_code == 201
    raw = download(client)
    overlap = archive_with_change(raw, "events", "start_time", "2099-01-05T10:30:00", row=1)
    misowned = archive_with_change(raw, "events", "task_id", task)
    for candidate in (overlap, misowned):
        assert client.post("/backup/validate", data=candidate, content_type="application/json").status_code == 400


def test_invalid_learning_and_record_counters_are_rejected():
    client = app.test_client()
    task = create_task(client, "An observed task")
    assert client.put("/personalization", json={"enabled": True}).status_code == 200
    assert client.post(f"/tasks/{task}/complete", json={"actual_duration": 45}).status_code == 200
    raw = download(client)
    payload = json.loads(raw)
    with db.get_connection() as conn:
        columns = sorted(entry["name"] for entry in conn.execute("PRAGMA table_info(task_history)"))
    snapshot = json.loads(payload["tables"]["task_history"][-1][columns.index("snapshot")])
    snapshot["effort_learning_at"] = "2026-07-12T10:00:00"
    bad_learning = archive_with_change(raw, "task_history", "snapshot", json.dumps(snapshot), row=-1)
    payload["sequences"]["tasks"] = 0
    for candidate in (bad_learning, checksum(payload)):
        assert client.post("/backup/validate", data=candidate, content_type="application/json").status_code == 400
    assert client.get("/personalization").json["duration_reports"] == 1


def test_recurrence_occurrence_survives_pattern_edit_but_an_inconsistent_key_is_rejected(monkeypatch):
    clock = resolve_local_datetime(datetime(2027, 1, 11, 8))
    for module in ("backup", "planning_engine", "task_service"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: clock)
    client = app.test_client()
    rule = client.post("/task-recurrences", json={
        "title": "Practice", "start_date": "2027-01-11", "sessions": 3,
    }).json["id"]
    plan = client.post("/planning/preview", json={"horizon_days": 6}).json
    key = plan["new_allocations"][0]["occurrence_key"]
    assert client.post(f"/task-recurrences/{rule}/skip", json={"occurrence_key": key}).status_code == 200
    assert client.put(f"/task-recurrences/{rule}", json={
        "start_date": "2027-01-18", "frequency": "monthly", "sessions": 1,
    }).status_code == 200
    raw = download(client)
    for field, value in (("occurrence_key", "repeat:100:2027-01-11:1"),
                         ("occurrence_end", "2027-01-09T00:00:00")):
        candidate = archive_with_change(raw, "tasks", field, value)
        assert client.post("/backup/validate", data=candidate, content_type="application/json").status_code == 400
    assert restore(client, raw).status_code == 200
    record, = client.get("/tasks").json
    assert record["occurrence_key"] == key and record["status"] == "cancelled"


def test_restore_preserves_disruptions_and_historical_effort(monkeypatch):
    clock = [resolve_local_datetime(datetime(2027, 1, 11, 8))]
    for module in ("backup", "task_service"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: clock[0])
    client = app.test_client()
    prerequisite = create_task(client, "Prerequisite", duration=90, max_blocks=2)
    project = client.post("/projects", json={"title": "Workstream"}).json["id"]
    successor = create_task(client, "Disrupted", project_id=project, prerequisite_ids=[prerequisite])
    assert client.put("/personalization", json={"enabled": True}).status_code == 200
    reportable = client.post(f"/tasks/{prerequisite}/schedule", json={
        "start": "2027-01-11T09:00:00", "planned_minutes": 45,
    }).json["allocations"][0]["id"]
    assert client.post(f"/tasks/{prerequisite}/schedule", json={"start": "2027-01-11T11:00:00"}).status_code == 200
    assert client.post(f"/tasks/{successor}/schedule", json={"start": "2027-01-11T14:00:00"}).status_code == 200
    clock[0] = resolve_local_datetime(datetime(2027, 1, 11, 10))
    assert client.put(f"/tasks/{prerequisite}/allocations/{reportable}/report", json={
        "outcome": "completed", "actual_minutes": 60,
    }).status_code == 200
    assert client.post(f"/tasks/{prerequisite}/complete", json={"actual_duration": 50}).status_code == 200
    assert client.post(f"/tasks/{prerequisite}/reopen").status_code == 200
    assert client.put("/preferences", json={
        "availability": [[["09:00", "12:00"]]] * 7, "daily_work_minutes": 15, "transition_minutes": 20,
    }).status_code == 200
    assert client.put(f"/projects/{project}", json={"deadline": "2027-01-11T12:00"}).status_code == 200
    before = client.get(f"/tasks/{successor}").json
    assert before["allocation_issue"] and before["dependency_issue"] and before["allocations"]
    large_estimate = create_task(client, "Long-term research", duration=50_000)
    raw = download(client)
    assert restore(client, raw).status_code == 200
    assert client.get(f"/tasks/{successor}").json == before
    assert client.get(f"/tasks/{prerequisite}").json["allocations"][0]["actual_minutes"] == 60
    assert client.get(f"/tasks/{large_estimate}").json["duration"] == 50_000


def test_legacy_json_keeps_calendar_and_omits_retired_tables():
    client = app.test_client()
    task = create_task(client, "Keep this calendar")
    payload = json.loads(download(client))
    payload["schema_version"] = 2
    payload["tables"].update(
        score_history=[["2026-01-01", "{}", 75, 1, "{}", 80, "2026-01-01 00:00:00"]],
        goals=[[0, None, "2026-01-01 00:00:00", 75, "", 1, "2026-01-01", "2026-01-31",
                80, "Legacy goal", "health", "2026-01-01 00:00:00", 1]],
    )
    payload["sequences"].update(score_history=1, goals=1)
    raw = checksum(payload)
    preview = client.post("/backup/validate", data=raw, content_type="application/json")
    assert preview.status_code == 200 and preview.json["schema_version"] == 2
    assert restore(client, raw).status_code == 200
    assert client.get(f"/tasks/{task}").status_code == 200
    assert "score_history" not in json.loads(download(client))["tables"]


def test_restore_recovery_works_even_when_the_current_calendar_exceeds_the_json_limit(monkeypatch):
    client = app.test_client()
    raw = download(client)
    monkeypatch.setattr(backup, "BACKUP_LIMIT", len(raw) + 32)
    task = create_task(client, "Long title " * 100)
    assert client.get("/backup").status_code == 413
    response = restore(client, raw)
    assert response.status_code == 200, response.json
    with closing(sqlite3.connect(Path(db.db_path).parent / response.json["recovery_file"])) as snapshot:
        assert snapshot.execute("SELECT id FROM tasks").fetchone()[0] == task
    assert client.get(f"/tasks/{task}").status_code == 404


def test_version_two_repairs_missing_columns_and_archives_retired_data_before_dropping_tables():
    client = app.test_client()
    task = create_task(client, "Retained task")
    with db.get_connection() as conn:
        conn.executescript("""
            PRAGMA user_version = 2;
            DROP INDEX idx_events_import_key;
            ALTER TABLE events DROP COLUMN import_key;
            ALTER TABLE events DROP COLUMN all_day;
            CREATE TABLE score_history (id INTEGER PRIMARY KEY AUTOINCREMENT, health_score INTEGER);
            INSERT INTO score_history (health_score) VALUES (42);
            CREATE TABLE goals (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT);
            INSERT INTO goals (title) VALUES ('Retained in the SQLite snapshot');
        """)
    db.init_db()
    db.init_db()
    archive, = Path(db.db_path).parent.glob("tempora-before-migration-*.sqlite3")
    with closing(sqlite3.connect(archive)) as snapshot:
        assert snapshot.execute("PRAGMA user_version").fetchone()[0] == 2
        assert snapshot.execute("SELECT health_score FROM score_history").fetchone()[0] == 42
        assert snapshot.execute("SELECT title FROM goals").fetchone()[0] == "Retained in the SQLite snapshot"
    with db.get_connection() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(events)")}
        assert {"all_day", "import_key"} <= columns
        assert not conn.execute("SELECT 1 FROM sqlite_schema WHERE name IN ('score_history', 'goals')").fetchone()
    assert client.get(f"/tasks/{task}").json["title"] == "Retained task"


def test_restore_preserves_authoritative_data_and_saves_current_calendar():
    client = app.test_client()
    with db.get_connection() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
    project = client.post("/projects", json={"title": "Portfolio"}).json["id"]
    first = create_task(client, "Brief", project_id=project)
    second = create_task(client, "Follow-up", prerequisite_ids=[first])
    assert client.put("/personalization", json={"enabled": True}).status_code == 200
    assert client.put("/preferences", json={"daily_work_minutes": 120}).status_code == 200
    assert client.post(f"/tasks/{first}/complete", json={"actual_duration": 45}).status_code == 200
    raw = download(client)
    after = create_task(client, "Created after backup")
    preview = client.post("/planning/preview", json={"horizon_days": 14}).json
    assert preview["new_allocations"]

    response = restore(client, raw)
    assert response.status_code == 200, response.json
    recovery = Path(db.db_path).parent / response.json["recovery_file"]
    assert recovery.is_file()
    with closing(sqlite3.connect(recovery)) as snapshot:
        assert snapshot.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert snapshot.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 3
    assert client.get(f"/tasks/{after}").status_code == 404
    assert client.get(f"/tasks/{first}").json["actual_duration"] == 45
    assert client.get(f"/tasks/{second}").json["prerequisite_ids"] == [first]
    assert client.get("/personalization").json["duration_reports"] == 1
    assert client.get("/preferences").json["daily_work_minutes"] == 120
    assert client.get("/projects").json[0]["title"] == "Portfolio"
    assert create_task(client, "New task after restore") > after
    with db.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM planning_previews").fetchone()[0] == 0


def test_restore_disallows_undoing_mutations_from_a_different_calendar_state():
    client = app.test_client()
    task = create_task(client, "Keep archived task")
    raw = download(client)
    assert client.delete(f"/tasks/{task}").status_code == 200
    assert restore(client, raw).status_code == 200
    assert client.post("/undo").status_code == 404
    assert client.get(f"/tasks/{task}").status_code == 200


def test_invalid_backup_leaves_calendar_unchanged():
    client = app.test_client()
    original = create_task(client, "Keep this task")
    raw = download(client)
    modified = json.loads(raw)
    modified["schema_version"] = 99
    assert client.post("/backup/validate", json=modified).status_code == 400
    assert client.post("/backup/validate", data=raw[:90], content_type="application/json").status_code == 400
    assert client.post("/backup/validate", json={"path": "../events.db"}).status_code == 400
    assert client.post("/backup/restore", data=raw, content_type="application/json").status_code == 400
    assert client.post("/backup/restore", data=raw, content_type="application/json",
                       headers={"If-Match": '"different"'}).status_code == 400
    assert client.get(f"/tasks/{original}").json["title"] == "Keep this task"
    assert not list(Path(db.db_path).parent.glob("tempora-before-restore-*"))


def test_structurally_valid_archive_with_dependency_cycle_is_rejected():
    client = app.test_client()
    first = create_task(client, "First")
    second = create_task(client, "Second", prerequisite_ids=[first])
    payload = json.loads(download(client))
    payload.pop("checksum")
    # Columns in the archive are alphabetical: prerequisite_id, task_id.
    payload["tables"]["task_dependencies"].append([second, first])
    contents = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    payload["checksum"] = hashlib.sha256(contents).hexdigest()
    result = client.post("/backup/validate", json=payload)
    assert result.status_code == 400
    assert client.get(f"/tasks/{second}").json["prerequisite_ids"] == [first]


def test_failed_live_restore_rolls_back_after_writing_recovery(monkeypatch):
    client = app.test_client()
    raw = download(client)
    current = create_task(client, "Keep me after failure")
    verify = backup._verify_rows

    def fail_live(conn):
        if conn.execute("PRAGMA database_list").fetchone()[2]:
            raise sqlite3.DatabaseError("Simulated failure verifying restored data")
        verify(conn)

    monkeypatch.setattr(backup, "_verify_rows", fail_live)
    assert restore(client, raw).status_code == 503
    assert client.get(f"/tasks/{current}").json["title"] == "Keep me after failure"
    assert len(list(Path(db.db_path).parent.glob("tempora-before-restore-*"))) == 1


def test_version_zero_database_is_backed_up_before_upgrade():
    client = app.test_client()
    task = create_task(client, "Alpha.5 task")
    with db.get_connection() as conn:
        assert Path(db.db_path).resolve() != Path(DB_FILE).resolve()
        conn.execute("PRAGMA user_version = 0")
    db.init_db()
    db.init_db()
    files = list(Path(db.db_path).parent.glob("tempora-before-migration-*"))
    assert len(files) == 1
    with closing(sqlite3.connect(files[0])) as recovery:
        assert recovery.execute("PRAGMA user_version").fetchone()[0] == 0
        assert recovery.execute("SELECT title FROM tasks WHERE id = ?", (task,)).fetchone()[0] == "Alpha.5 task"
    with db.get_connection() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert client.get(f"/tasks/{task}").json["title"] == "Alpha.5 task"


def test_failed_schema_upgrade_leaves_original_version_and_data(monkeypatch):
    task = create_task(app.test_client(), "Preserve the calendar")
    with db.get_connection() as conn:
        conn.execute("PRAGMA user_version = 0")

    def fail_migration(conn):
        conn.execute("DELETE FROM tasks")
        raise RuntimeError("Simulated migration failure")

    monkeypatch.setattr(db, "_migrate_legacy_floating_tasks", fail_migration)
    with pytest.raises(RuntimeError, match="Simulated migration failure"):
        db.init_db()
    assert app.test_client().get(f"/tasks/{task}").status_code == 200
    with db.get_connection() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
    assert len(list(Path(db.db_path).parent.glob("tempora-before-migration-*"))) == 1
