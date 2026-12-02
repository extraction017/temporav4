"""Time the preview route using deterministic schedules in disposable databases."""

import argparse
import cProfile
from datetime import datetime, timedelta
from functools import partial
import hashlib
import json
import os
from pathlib import Path
from pstats import Stats
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc
from unittest.mock import patch

os.environ["TEMPORA_TESTING"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import app
from database import DB_FILE, db
from personalization import utc_stamp
from planning_engine import plan_tasks
from task_recurrences import save_recurrence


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


def seed_tradeoff():
    with db.get_connection() as conn:
        held = conn.execute(
            "INSERT INTO tasks (title, duration, earliest_start, deadline) "
            "VALUES ('Flexible review', 60, '2027-01-11T09:00', '2027-01-11T13:00')"
        ).lastrowid
        conn.execute(
            "INSERT INTO events (title, type, priority, start_time, end_time, task_id) "
            "VALUES ('Flexible review', 'floating', 'medium', '2027-01-11T10:00', '2027-01-11T11:00', ?)",
            (held,),
        )
        conn.executemany(
            "INSERT INTO tasks (title, priority, duration, earliest_start, deadline) VALUES (?, ?, ?, ?, ?)",
            [
                ("Urgent handoff", "high", 60, "2027-01-11T10:00", "2027-01-11T11:00"),
                ("Independent task", "medium", 30, "2027-01-11T13:00", "2027-01-11T14:00"),
            ],
        )


def seed_off_grid():
    with db.get_connection() as conn:
        task = conn.execute(
            "INSERT INTO tasks (title, duration, earliest_start, deadline) "
            "VALUES ('Already scheduled', 20, '2027-01-11T09:00', '2027-01-11T11:00')"
        ).lastrowid
        conn.execute(
            "INSERT INTO events (title, type, priority, start_time, end_time, task_id) "
            "VALUES ('Already scheduled', 'floating', 'medium', '2027-01-11T09:07', '2027-01-11T09:27', ?)",
            (task,),
        )


def seed_broad():
    db.update_user_preferences({
        "availability": [[["07:00", "23:00"]]] * 7, "round_to_minutes": 5,
    })
    with db.get_connection() as conn:
        for index in range(120):
            duration = (30, 45, 55, 60)[index % 4]
            task = conn.execute(
                "INSERT INTO tasks (title, duration, priority) VALUES (?, ?, ?)",
                (f"Broad task {index}", duration, ("high", "medium", "low")[index % 3]),
            ).lastrowid
            if index < 40:
                date, slot = divmod(index, 2)
                start = NOW.replace(hour=9 + 4 * slot) + timedelta(days=date)
                conn.execute(
                    "INSERT INTO events (title, type, priority, start_time, end_time, task_id) "
                    "VALUES (?, 'floating', 'medium', ?, ?, ?)",
                    (f"Broad task {index}", start.isoformat(),
                     (start + timedelta(minutes=duration)).isoformat(), task),
                )
        conn.execute(
            "INSERT INTO tasks (title, priority, duration, earliest_start, deadline) "
            "VALUES ('Urgent overlap', 'high', 30, '2027-01-11T09:00', '2027-01-11T09:30')"
        )


def seed_split_work():
    db.update_user_preferences({
        "availability": [[["09:00", "10:30"], ["14:00", "16:00"]]] * 5 + [[], []],
    })
    with db.get_connection() as conn:
        conn.executemany(
            "INSERT INTO tasks (title, duration, max_blocks, min_block_minutes, deadline) VALUES (?, ?, 4, 45, ?)",
            [(f"Split task {index}", 180 + index % 3 * 30, (NOW + timedelta(days=4, hours=8)).isoformat())
             for index in range(6)],
        )


def seed_personalized():
    seed_split_work()
    with db.get_connection() as conn:
        conn.execute("UPDATE personalization SET enabled = 1 WHERE id = 1")
        for index in range(1800):
            at = utc_stamp(NOW - timedelta(days=1 + (index % 360)))
            task = conn.execute(
                """INSERT INTO tasks (title, duration, original_duration, category, actual_duration, status, completed_at)
                   VALUES (?, 60, 60, 'Personal', ?, 'completed', ?)""",
                (f"Earlier task {index}", 60 + index % 20, at),
            ).lastrowid
            choice = {"at": at, "category": "Personal", "chosen": "afternoon", "other": "morning"}
            conn.execute("INSERT INTO task_history (task_id, operation, snapshot) VALUES (?, 'update', ?)",
                         (task, json.dumps({"time_choice": choice})))


def seed_advanced():
    db.update_user_preferences({
        "availability": [[["09:00", "12:00"], ["13:00", "17:00"]]] * 5 + [[], []],
        "daily_work_minutes": 240, "transition_minutes": 10,
        "group_context": True, "balance_workload": True,
    })
    with db.get_connection() as conn:
        conn.executemany("INSERT INTO events (title, type, priority, start_time, end_time) VALUES ('Review', 'event', 'medium', ?, ?)", [
            ((NOW + timedelta(days=index, hours=2)).isoformat(), (NOW + timedelta(days=index, hours=2, minutes=30)).isoformat())
            for index in range(5)
        ])
        for index in range(3):
            deadline = (NOW + timedelta(days=8 + index, hours=8)).isoformat()
            project = conn.execute("INSERT INTO projects (title, deadline) VALUES (?, ?)",
                                   (f"Project {index}", deadline)).lastrowid
            previous = None
            for step, minutes in enumerate((75, 180, 55, 40)):
                task = conn.execute("""
                    INSERT INTO tasks (title, category, duration, max_blocks, min_block_minutes, project_id, is_milestone)
                    VALUES (?, 'Work', ?, ?, 30, ?, ?)
                """, (f"Project {index} step {step}", minutes, 3 if step < 2 else 1, project, int(step == 3))).lastrowid
                if previous is not None:
                    conn.execute("INSERT INTO task_dependencies VALUES (?, ?)", (task, previous))
                else:
                    start = NOW.replace(hour=13) + timedelta(days=index)
                    conn.execute("""INSERT INTO events (title, type, priority, start_time, end_time, locked, task_id)
                                    VALUES ('Started project', 'floating', 'medium', ?, ?, 1, ?)""",
                                 (start.isoformat(), (start + timedelta(minutes=45)).isoformat(), task))
                previous = task
        save_recurrence(conn, {"title": "Training", "start_date": NOW.date().isoformat(), "sessions": 2, "duration": 45})
        save_recurrence(conn, {"title": "Planning", "start_date": NOW.date().isoformat(), "weekdays": [4], "duration": 30})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--weekday-defaults", action="store_true", help="Use the current first-user availability")
    parser.add_argument("--profile-broad", action="store_true", help="Profile a separate broad preview after timing")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")

    client = app.test_client()
    cases = [
        ("12 commitments, 6 tasks", partial(seed, 12, 6), 14, True),
        ("48 commitments, 24 tasks", partial(seed, 48, 24), 14, True),
        ("84 commitments, 55 tasks", partial(seed, 84, 55), 14, True),
        ("Scarce slot", seed_scarcity, 14, True),
        ("Accepted off-grid time", seed_off_grid, 14, True),
        ("Move trade-off, primary only", seed_tradeoff, 14, False),
        ("Move trade-off, with alternative", seed_tradeoff, 14, True),
        ("168 commitments, 125 tasks", partial(seed, 168, 125), 30, True),
        ("Broad 30 days, primary only", seed_broad, 30, False),
        ("Broad 30 days, with alternative", seed_broad, 30, True),
        ("Fragmented week with split tasks", seed_split_work, 7, True),
        ("Fragmented week with 3600 observations", seed_personalized, 7, True),
        ("Projects, dependencies, recurring work and workload limits", seed_advanced, 14, True),
    ]
    split_metrics = None
    for label, seed_case, horizon, alternatives in cases:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "preview.sqlite3"
            with db.use_database(path):
                if (Path(db.db_path).resolve() != path.resolve()
                        or path.resolve() == Path(DB_FILE).resolve() or path.exists()):
                    raise RuntimeError("The benchmark requires its disposable database")
                db.init_db()
                if not args.weekday_defaults:
                    db.update_user_preferences({"availability": [[["09:00", "18:00"]]] * 7})
                seed_case()
                samples = []
                fingerprints = set()
                if seed_case is seed_personalized:
                    with patch("routes.personalization_routes.schedule_now", return_value=NOW):
                        for _ in range(args.repeats):
                            begin = perf_counter()
                            profile = client.get("/personalization").get_json()
                            samples.append(perf_counter() - begin)
                            if profile["duration_reports"] != 1800 or profile["time_choices"] != 1800:
                                raise RuntimeError("The personalization benchmark has the wrong evidence")
                    print(f"Profile with 3600 observations: {median(samples) * 1000:8.1f} ms median", flush=True)
                    samples.clear()
                with (
                    patch("planning_engine.schedule_now", return_value=NOW),
                    patch("routes.planning_routes.plan_tasks", partial(plan_tasks, include_alternatives=alternatives)),
                ):
                    for _ in range(args.repeats):
                        begin = perf_counter()
                        response = client.post("/planning/preview", json={"horizon_days": horizon})
                        samples.append(perf_counter() - begin)
                        if response.status_code != 200:
                            raise RuntimeError(response.get_data(as_text=True))
                        result = response.get_json()
                        result.pop("plan_id")
                        for option in result["alternatives"]:
                            option.pop("plan_id")
                        payload = json.dumps(result, sort_keys=True).encode()
                        fingerprints.add(hashlib.sha256(payload).hexdigest()[:16])
                    if seed_case is seed_advanced:
                        proposal = response.get_json()
                        applied = client.post("/planning/apply", json={key: proposal[key] for key in (
                            "plan_id", "moves", "new_allocations",
                        )})
                        if applied.status_code != 200:
                            raise RuntimeError(applied.get_data(as_text=True))
                    if args.profile_broad and seed_case is seed_broad and alternatives:
                        with cProfile.Profile() as profile:
                            response = client.post("/planning/preview", json={"horizon_days": horizon})
                        response.get_json()
                        Stats(profile).sort_stats("cumulative").print_stats(
                            "candidate_placements|prepare_options|deadline_capacity|optimizer.py.*optimize"
                        )
                        tracemalloc.start()
                        try:
                            response = client.post("/planning/preview", json={"horizon_days": horizon})
                            if response.status_code != 200:
                                raise RuntimeError(response.get_data(as_text=True))
                            print(f"Broad preview peak traced memory: {tracemalloc.get_traced_memory()[1] / 2**20:.1f} MiB",
                                  flush=True)
                        finally:
                            tracemalloc.stop()
                if len(fingerprints) != 1:
                    raise RuntimeError("The same schedule produced different previews")
                fingerprint = fingerprints.pop()
                metrics = result["metrics"]
                if seed_case is seed_split_work:
                    split_metrics = metrics
                if seed_case is seed_personalized and metrics != split_metrics:
                    raise RuntimeError("Personalization changed the fragmented schedule's fit or stability")
                print(f"{label}: "
                      f"{median(samples) * 1000:8.1f} ms median, "
                      f"{metrics['scheduled_tasks']} scheduled ({metrics['scheduled_minutes']} min), "
                      f"{metrics['unscheduled_tasks']} unresolved, {metrics['high_priority_deadlines_met']} high deadlines, "
                      f"{metrics['changed_allocations']} moves, {len(result['alternatives'])} alternatives, "
                      f"budget exhausted: {result['search_budget_exhausted']}, result {fingerprint}",
                      flush=True)


if __name__ == "__main__":
    main()
