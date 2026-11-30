import os
import sys

import pytest


os.environ["TEMPORA_TESTING"] = "1"
BACKEND_DIR = os.path.join(os.path.dirname(__file__), "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from database import db


@pytest.fixture(autouse=True)
def isolated_database(tmp_path):
    with db.use_database(tmp_path / "events.sqlite3"):
        db.init_db()
        yield db
