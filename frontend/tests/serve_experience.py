import os
from datetime import timedelta
from pathlib import Path
import sys
from unittest.mock import patch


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
    or Path(os.environ["TEMPORA_DATA_DIR"]).resolve() != directory
    or directory == (Path(os.environ.get("LOCALAPPDATA", root)) / "Tempora").resolve()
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
if os.environ.get("TEMPORA_TEST_BUILT_UI"):
    from backup import create_backup

    (directory / "empty-backup.json").write_bytes(create_backup())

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

def learn_from_history():
    response = client.put("/personalization", json={"enabled": True})
    if response.status_code != 200:
        raise RuntimeError(response.get_json())
    day = schedule_now().replace(hour=8, minute=0, second=0, microsecond=0)
    for index in range(3):
        day -= timedelta(days=1)
        while day.weekday() >= 5:
            day -= timedelta(days=1)
        with patch("task_service.schedule_now", return_value=day):
            work = create_task(title=f"Earlier design session {index + 1}")
            result = client.post(f"/tasks/{work}/schedule", json={"start": day.replace(hour=10).isoformat()})
            if result.status_code != 200:
                raise RuntimeError(result.get_json())
            event = result.get_json()["allocations"][0]["id"]
            result = client.put(f"/events/{event}", json={"start": day.replace(hour=14).isoformat(),
                                                         "end": day.replace(hour=15).isoformat()})
            if result.status_code != 200:
                raise RuntimeError(result.get_json())
            with patch("task_service.schedule_now", return_value=day.replace(hour=16)):
                result = client.post(f"/tasks/{work}/complete", json={"actual_duration": 95})
            if result.status_code != 200:
                raise RuntimeError(result.get_json())
    monday = schedule_now().replace(hour=8, minute=0, second=0, microsecond=0)
    monday -= timedelta(days=monday.weekday() + 7)
    for index in range(3):
        week = monday - timedelta(weeks=index)
        with patch("task_service.schedule_now", return_value=week):
            work = create_task(title=f"Earlier weekday choice {index + 1}", category="Personal")
            result = client.post(f"/tasks/{work}/schedule", json={"start": week.replace(hour=10).isoformat()})
            if result.status_code != 200:
                raise RuntimeError(result.get_json())
            event = result.get_json()["allocations"][0]["id"]
            friday = week + timedelta(days=4)
            result = client.put(f"/events/{event}", json={"start": friday.replace(hour=10).isoformat(),
                                                         "end": friday.replace(hour=11).isoformat()})
            if result.status_code != 200 or client.post(f"/tasks/{work}/complete").status_code != 200:
                raise RuntimeError(result.get_json())
            split = create_task(title=f"Earlier split report {index + 1}", duration=120, max_blocks=2)
            result = client.post(f"/tasks/{split}/schedule", json={"start": week.replace(hour=11).isoformat(), "planned_minutes": 60})
            if result.status_code != 200:
                raise RuntimeError(result.get_json())
            block = result.get_json()["allocations"][0]["id"]
            with patch("task_service.schedule_now", return_value=week.replace(hour=12)):
                report = client.put(f"/tasks/{split}/allocations/{block}/report", json={"outcome": "completed", "actual_minutes": 65})
                if report.status_code != 200 or client.post(f"/tasks/{split}/complete").status_code != 200:
                    raise RuntimeError(report.get_json())
    response = client.put("/personalization", json={"enabled": False})
    if response.status_code != 200:
        raise RuntimeError(response.get_json())


learn_from_history()
server = make_server("127.0.0.1", 0, app, threaded=True)
print(f"READY {server.server_port}", flush=True)
server.serve_forever()
