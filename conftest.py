import os
import sys
from pathlib import Path

import pytest


os.environ["TEMPORA_TESTING"] = "1"
BACKEND_DIR = os.path.join(os.path.dirname(__file__), "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from database import DB_FILE, db


@pytest.fixture(autouse=True)
def isolated_database(tmp_path):
    path = (tmp_path / "events.sqlite3").resolve()
    with db.use_database(path):
        if Path(db.db_path).resolve() != path or path == Path(DB_FILE).resolve() or path.exists():
            raise RuntimeError("The test requires a fresh disposable database")
        db.init_db()
        yield db
