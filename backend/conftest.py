import os

import pytest


os.environ["TEMPORA_TESTING"] = "1"

from database import db


@pytest.fixture(autouse=True)
def isolated_database(tmp_path):
    with db.use_database(tmp_path / "events.sqlite3"):
        db.init_db()
        yield db
