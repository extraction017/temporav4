import os
import sqlite3
import subprocess
import sys

import pytest

from database import DB_FILE, DatabaseManager, db


def test_each_test_uses_a_temporary_database(tmp_path):
    database_path = os.path.realpath(db.db_path)

    assert database_path.startswith(os.path.realpath(tmp_path))
    assert database_path != os.path.realpath(DB_FILE)
    assert os.path.isfile(database_path)


def test_test_execution_rejects_the_application_database():
    with pytest.raises(RuntimeError, match="temporary directory"):
        DatabaseManager(DB_FILE).get_all_events()


def test_context_database_is_honored_outside_pytest(tmp_path):
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    environment = os.environ.copy()
    environment.pop("TEMPORA_TESTING", None)
    environment["PYTHONPATH"] = backend_dir
    script = """
import sys
from pathlib import Path
from database import db

path = Path(sys.argv[1]) / "benchmark.sqlite3"
with db.use_database(path):
    assert Path(db.db_path) == path
"""
    subprocess.run([sys.executable, "-c", script, str(tmp_path)], env=environment, check=True)


def test_schema_rolls_back_when_task_migration_fails(tmp_path, monkeypatch):
    database = DatabaseManager(tmp_path / "failed-migration.sqlite3")

    def fail_migration(conn):
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE name = 'tasks'"
        ).fetchone()
        raise sqlite3.OperationalError("Migration interrupted")

    monkeypatch.setattr(database, "_migrate_legacy_floating_tasks", fail_migration)
    with pytest.raises(sqlite3.OperationalError, match="Migration interrupted"):
        database.init_db()

    with database.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0] == 0


def test_importing_services_never_opens_a_database(tmp_path):
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = """
import sqlite3
def unexpected_connection(*args, **kwargs):
    raise AssertionError("module import attempted a database connection")
sqlite3.connect = unexpected_connection
import app
import database
import backup
import personalization
try:
    database.db.get_all_events()
except RuntimeError as error:
    assert "isolated test database" in str(error)
else:
    raise AssertionError("database access without an isolated path was allowed")
"""
    environment = os.environ.copy()
    environment["TEMPORA_TESTING"] = "1"
    environment["PYTHONPATH"] = os.pathsep.join(
        [backend_dir, environment.get("PYTHONPATH", "")]
    )

    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
