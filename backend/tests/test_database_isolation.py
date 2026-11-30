import os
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


def test_importing_services_never_opens_a_database(tmp_path):
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = """
import sqlite3
def unexpected_connection(*args, **kwargs):
    raise AssertionError("module import attempted a database connection")
sqlite3.connect = unexpected_connection
import app
import database
import insights
import score_history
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
