import os
from datetime import timedelta
from pathlib import Path
import sys


root = Path(__file__).resolve().parents[2]
test_root = (root / "frontend" / "node_modules").resolve(strict=True)
path = Path(os.environ["TEMPORA_DB_PATH"])
directory = path.parent.resolve(strict=True)
if (
    not test_root.is_relative_to(root)
    or directory.parent != test_root
    or not directory.name.startswith(".experience-")
    or path.name != "calendar.sqlite3"
    or path.exists()
    or path.is_symlink()
):
    raise RuntimeError("The browser test requires a fresh disposable database")

sys.path.insert(0, str(root / "backend"))
from app import app
from database import DB_FILE, db
from utils.datetime_utils import schedule_now
from werkzeug.serving import make_server

if Path(db.db_path).resolve() != path.resolve() or path.resolve() == Path(DB_FILE).resolve():
    raise RuntimeError("Unexpected database path")
db.init_db()

client = app.test_client()
date = (schedule_now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
while date.weekday() >= 5:
    date += timedelta(days=1)


def create_task(**data):
    response = client.post("/tasks", json={"duration": 60, "category": "Work", **data})
    if response.status_code != 201:
        raise RuntimeError(response.get_json())
    return response.get_json()["id"]


existing = create_task(title="Flexible review", deadline=date.replace(hour=17).isoformat())
result = client.post(f"/tasks/{existing}/schedule", json={"start": date.isoformat()})
if result.status_code != 200:
    raise RuntimeError(result.get_json())
create_task(
    title="Urgent handoff",
    priority="high",
    earliest_start=date.isoformat(),
    deadline=(date + timedelta(hours=1)).isoformat(),
)
create_task(
    title="Overloaded review",
    duration=120,
    earliest_start=date.replace(minute=30).isoformat(),
    deadline=date.replace(hour=11, minute=15).isoformat(),
)

server = make_server("127.0.0.1", 0, app, threaded=True)
print(f"READY {server.server_port}", flush=True)
server.serve_forever()
