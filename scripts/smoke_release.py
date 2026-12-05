"""Verify an extracted Windows ZIP against isolated profiles and loopback HTTP."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from database import DB_FILE, SCHEMA_VERSION
from version import VERSION


def request(port, path, *, method="GET", body=None, headers=None, status=200, send_origin=True):
    headers = dict(headers or {})
    if send_origin and method in ("POST", "PUT", "DELETE"):
        headers.setdefault("Origin", f"http://127.0.0.1:{port}")
    if isinstance(body, dict):
        body = json.dumps(body)
        headers["Content-Type"] = "application/json"
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        assert response.status == status, (path, response.status, raw[:200])
        return response.headers, json.loads(raw) if response.headers.get_content_type() == "application/json" else raw
    finally:
        connection.close()


def profile(directory):
    directory.mkdir()
    assert directory.resolve().is_relative_to(ROOT / "dist")
    root = directory.resolve() / "Tempora"
    database = root / "calendar.sqlite3"
    assert not root.exists() and database != Path(DB_FILE).resolve()
    assert root != (Path(os.environ["LOCALAPPDATA"]) / "Tempora").resolve()
    env = {
        **os.environ,
        "LOCALAPPDATA": str(directory),
        "PATH": os.pathsep.join(str(Path(os.environ["SystemRoot"]) / name) for name in ("System32", ".")),
        "TEMP": str(directory),
        "TMP": str(directory),
    }
    for key in ("TEMPORA_DB_PATH", "TEMPORA_DATA_DIR", "TEMPORA_TESTING", "PYTHONHOME", "PYTHONPATH"):
        env.pop(key, None)
    return env, database


def spawn(exe, env, port=0):
    return subprocess.Popen(
        [str(exe), "--no-browser", "--port", str(port)], cwd=env["LOCALAPPDATA"], env=env,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def launch_and_wait(exe, env, port=0):
    process = spawn(exe, env, port)
    try:
        return process.wait(timeout=20)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def await_ready(proc, database):
    record = database.with_name(f"{database.name}.tempora-instance")
    started = time.perf_counter()
    while time.perf_counter() - started < 20 and proc.poll() is None:
        if record.exists():
            try:
                port = json.loads(record.read_text(encoding="utf-8"))["port"]
                _, details = request(port, "/api/runtime")
            except (OSError, http.client.HTTPException):
                time.sleep(0.05)
                continue
            assert details["version"] == VERSION and Path(details["database_directory"]) == database.parent
            print(f"Packaged backend ready in {(time.perf_counter() - started) * 1000:.0f} ms")
            return port
        time.sleep(0.05)
    raise RuntimeError(f"Packaged Tempora did not start (exit code {proc.poll()}).")


def request_exit(port):
    request(port, "/api/runtime/exit", method="POST",
            headers={"Origin": f"http://127.0.0.1:{port}", "X-Tempora-Action": "exit"})


def exit_instance(proc, port):
    request_exit(port)
    assert proc.wait(timeout=20) == 0


def exercise(exe, directory, browser):
    env, database = profile(directory / "fresh")
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        assert launch_and_wait(exe, env, occupied.getsockname()[1]) == 1
        assert not database.exists()

    process = spawn(exe, env)
    try:
        port = await_ready(process, database)
        assert launch_and_wait(exe, env) == 0 and process.poll() is None
        headers, page = request(port, "/app")
        assert b"window.temporaRelease=true" in page and "nonce-" in headers["Content-Security-Policy"]
        request(port, "/app-icon.ico")
        request(port, "/api/tasks", headers={"Host": "invalid.example"}, status=400)
        request(port, "/api/tasks", method="POST", body={"title": "Foreign"},
                headers={"Origin": "http://localhost:5173"}, status=403)
        request(port, "/api/tasks", method="POST", headers={"Sec-Fetch-Site": "same-site"}, status=403,
                send_origin=False)
        request(port, "/api/tasks", method="POST", body={"title": "Missing origin"}, status=403, send_origin=False)
        request(port, "/api/runtime/exit", method="POST", status=403)
        _, empty = request(port, "/api/backup")
        assert empty["tables"]["tasks"] == []
        _, task = request(port, "/api/tasks", method="POST", body={"title": "Packaged smoke task"}, status=201)
        _, plan = request(port, "/api/planning/preview", method="POST", body={"horizon_days": 14})
        assert any(block["task_id"] == task["id"] for block in plan["new_allocations"])
        request(port, "/api/planning/apply", method="POST",
                body={key: plan[key] for key in ("plan_id", "moves", "new_allocations")})
        _, exported = request(port, "/api/backup")
        _, validated = request(port, "/api/backup/validate", method="POST", body=empty)
        request(port, "/api/backup/restore", method="POST", body=empty,
                headers={"If-Match": validated["digest"]})
        assert request(port, "/api/tasks")[1] == []
        _, validated = request(port, "/api/backup/validate", method="POST", body=exported)
        request(port, "/api/backup/restore", method="POST", body=exported,
                headers={"If-Match": validated["digest"]})
        _, focus = request(port, "/api/focus", method="POST", body={"action": "start", "task_id": task["id"]})
        time.sleep(1.1)
        # A writer already waiting for SQLite must get its commit response during shutdown.
        with closing(sqlite3.connect(database)) as blocker, ThreadPoolExecutor(1) as pool:
            blocker.execute("BEGIN IMMEDIATE")
            try:
                pending = pool.submit(request, port, "/api/tasks", method="POST",
                                      body={"title": "In-flight during exit"}, status=201)
                time.sleep(0.25)
                request_exit(port)
                time.sleep(0.65)
            finally:
                blocker.rollback()
            _, in_flight = pending.result(timeout=10)
        assert process.wait(timeout=20) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    process = spawn(exe, env, port)
    instance_record = database.with_name(f"{database.name}.tempora-instance")
    try:
        port = await_ready(process, database)
        _, recovered = request(port, "/api/focus")
        paused = recovered["session"]
        assert paused["id"] == focus["session"]["id"] and paused["state"] == "paused"
        assert paused["active_seconds"] >= 1 and paused["gap_start"] is None
        request(port, f"/api/tasks/{in_flight['id']}")
        report = {"id": paused["id"]}
        request(port, "/api/focus", method="POST", body={**report, "action": "finish"})
        request(port, "/api/focus", method="POST", body={**report, "action": "confirm", "actual_minutes": 5})
        _, backup = request(port, "/api/backup")
        _, validated = request(port, "/api/backup/validate", method="POST", body=backup)
        request(port, "/api/backup/restore", method="POST", body=backup, headers={"If-Match": validated["digest"]})
        assert request(port, f"/api/tasks/{task['id']}")[1]["recorded_actual_minutes"] == 5
        _, crash_focus = request(port, "/api/focus", method="POST", body={"action": "start", "task_id": task["id"]})
        process.kill()
        process.wait(timeout=20)
        assert instance_record.is_file()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    process = spawn(exe, env, port)
    try:
        port = await_ready(process, database)
        _, recovered = request(port, "/api/focus")
        uncertain = recovered["session"]
        assert uncertain["id"] == crash_focus["session"]["id"] and uncertain["state"] == "paused"
        assert uncertain["active_seconds"] == 0 and uncertain["gap_start"] and uncertain["gap_end"]
        assert request(port, f"/api/tasks/{task['id']}")[1]["recorded_actual_minutes"] == 5
        exit_instance(process, port)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    assert not instance_record.exists()

    with sqlite3.connect(database) as calendar:
        assert calendar.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        # Reconstruct the Alpha.6 schema in the disposable calendar.
        calendar.execute("DROP TABLE focus_session")
        calendar.execute("PRAGMA user_version = 3")
    calendar.close()
    process = spawn(exe, env)
    try:
        port = await_ready(process, database)
        saved = request(port, "/api/tasks")[1]
        assert saved[0]["id"] == task["id"] and saved[0]["allocations"]
        recovery, = database.parent.glob("tempora-before-migration-*.sqlite3")
        with closing(sqlite3.connect(recovery)) as cal:
            assert cal.execute("PRAGMA user_version").fetchone()[0] == 3
            assert cal.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        if browser:
            screenshots = ROOT / "dist/verification"
            screenshots.mkdir(exist_ok=True)
            subprocess.run(
                ["node", str(ROOT / "frontend/tests/packaged.mjs"), str(port), str(screenshots)],
                env={**os.environ, "TEMP": env["TEMP"], "TMP": env["TMP"]},
                cwd=ROOT, timeout=90, check=True,
            )
            assert process.wait(timeout=20) == 0
        else:
            exit_instance(process, port)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    assert len(list(database.parent.glob("tempora-before-restore-*.sqlite3"))) == 3
    with sqlite3.connect(database) as calendar:
        calendar.execute("PRAGMA user_version = 999")
    calendar.close()
    assert launch_and_wait(exe, env) == 1
    with sqlite3.connect(database) as calendar:
        assert calendar.execute("PRAGMA user_version").fetchone()[0] == 999
        assert calendar.execute("SELECT id FROM tasks WHERE id=?", (task["id"],)).fetchone()[0] == task["id"]
    calendar.close()
    failed_env, failed_db = profile(directory / "failed-migration")
    failed_db.parent.mkdir()
    with sqlite3.connect(failed_db) as failed:
        failed.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT NOT NULL)")
        failed.execute("INSERT INTO tasks VALUES (1, 'Keep this recovery record')")
        failed.execute("PRAGMA user_version=3")
    failed.close()
    assert launch_and_wait(exe, failed_env) == 1
    recovery, = failed_db.parent.glob("tempora-before-migration-*.sqlite3")
    for path in (failed_db, recovery):
        with sqlite3.connect(path) as calendar:
            assert calendar.execute("PRAGMA user_version").fetchone()[0] == 3
            assert calendar.execute("SELECT title FROM tasks").fetchone()[0] == "Keep this recovery record"
            assert calendar.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        calendar.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", action="store_true", help="Exercise the extracted release in Chromium.")
    args = parser.parse_args()
    name = f"Tempora-{VERSION}-windows-x64"
    archive = ROOT / "dist" / f"{name}.zip"
    expected = archive.with_suffix(".zip.sha256").read_text(encoding="ascii").split()[0]
    with archive.open("rb") as file:
        assert hashlib.file_digest(file, "sha256").hexdigest() == expected
    with TemporaryDirectory(prefix="smoke-", dir=archive.parent) as temp:
        directory = Path(temp).resolve()
        assert directory.parent == archive.parent.resolve()
        with ZipFile(archive) as package:
            assert all(Path(path).parts[0] == name and ".." not in Path(path).parts
                       for path in package.namelist())
            package.extractall(temp)
        exercise(directory / name / "Tempora.exe", directory, args.browser)
    print(f"Packaged smoke passed ({archive.stat().st_size:,} bytes).")


if __name__ == "__main__":
    main()
