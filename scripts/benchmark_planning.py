"""Time the preview route using deterministic schedules in disposable databases."""

import argparse
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

os.environ["TEMPORA_TESTING"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import app
from database import DB_FILE, db
from utils.datetime_utils import elapsed_minutes


NOW = datetime(2027, 1, 11, 8)


def seed(commitments, task_count):
    with db.get_connection() as conn:
        for index in range(commitments):
            day, slot = divmod(index, 6)
            start = NOW.replace(hour=9) + timedelta(days=day, minutes=85 * slot)
            conn.execute(
                "INSERT INTO events (title, type, priority, category, start_time, end_time) "
                "VALUES (?, 'event', 'medium', 'Meeting', ?, ?)",
                (f"Commitment {index}", start.isoformat(),
                 (start + timedelta(minutes=30)).isoformat()),
            )
        for index in range(task_count):
            conn.execute(
                "INSERT INTO tasks (title, priority, category, duration, deadline) "
                "VALUES (?, ?, ?, ?, ?)",
                (f"Task {index}", ("high", "medium", "low")[index % 3],
                 ("Work", "Personal", "Meeting")[index % 3], 30 + 15 * (index % 3),
                 (NOW + timedelta(days=3 + index % 11, hours=9)).isoformat()),
            )


def seed_scarcity():
    with db.get_connection() as conn:
        conn.executemany(
            "INSERT INTO tasks (title, priority, duration, earliest_start, deadline, preferred_time) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("Flexible", "high", 120, "2027-01-11T09:00", "2027-01-11T13:00",
                 json.dumps({"enabled": True, "start": "10:00", "end": "11:30"})),
                ("One possible slot", "low", 60, "2027-01-11T11:00", "2027-01-11T12:00", None),
            ],
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--weekday-defaults", action="store_true", help="Use the current first-user availability")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")

    client = app.test_client()
    for commitments, tasks in [(12, 6), (48, 24), (84, 55), (0, 2)]:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "preview.sqlite3"
            with db.use_database(path):
                if (Path(db.db_path).resolve() != path.resolve()
                        or path.resolve() == Path(DB_FILE).resolve() or path.exists()):
                    raise RuntimeError("The benchmark requires its disposable database")
                db.init_db()
                if not args.weekday_defaults:
                    db.update_user_preferences({"availability": [[["09:00", "18:00"]]] * 7})
                if commitments:
                    seed(commitments, tasks)
                else:
                    seed_scarcity()
                samples = []
                fingerprints = set()
                with patch("planning_engine.schedule_now", return_value=NOW):
                    for _ in range(args.repeats):
                        begin = perf_counter()
                        response = client.post("/planning/preview", json={"horizon_days": 14})
                        samples.append(perf_counter() - begin)
                        if response.status_code != 200:
                            raise RuntimeError(response.get_data(as_text=True))
                        result = response.get_json()
                        result.pop("plan_id")
                        payload = json.dumps(result, sort_keys=True).encode()
                        fingerprints.add(hashlib.sha256(payload).hexdigest()[:16])
                if len(fingerprints) != 1:
                    raise RuntimeError("The same schedule produced different previews")
                fingerprint = fingerprints.pop()
                planned = result["new_allocations"]
                minutes = sum(elapsed_minutes(item["new_start"], item["new_end"]) for item in planned)
                print(f"{commitments:2} commitments, {tasks:2} tasks: "
                      f"{median(samples) * 1000:8.1f} ms median, "
                      f"{len(planned)} scheduled ({minutes} min), {len(result['infeasible'])} unresolved, "
                      f"{len(result['moves'])} moves, result {fingerprint}",
                      flush=True)


if __name__ == "__main__":
    main()
