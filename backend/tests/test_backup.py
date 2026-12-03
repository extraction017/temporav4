import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
import pytest

import backup
from app import app
from database import DB_FILE, SCHEMA_VERSION, db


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
    assert client.post("/backup/validate", data=recovery.read_bytes(), content_type="application/json").json["tasks"] == 3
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
