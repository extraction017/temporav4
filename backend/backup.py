"""Versioned, data-only backups for the local calendar."""

import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime, time, timezone
from graphlib import TopologicalSorter
from pathlib import Path

from database import SCHEMA_FILE, db
from personalization import PERIODS
from project_service import normalize_project
from scheduling.availability import normalize_availability
from task_dependencies import read_dependencies
from task_recurrences import normalize_recurrence
from task_service import check_block_budget, validate_task_fields
from utils.datetime_utils import allocation_endpoint, parse_time_string, schedule_now
from utils.json_data import SQLITE_INTEGER_LIMIT, load_json
from utils.scheduling_validation import CATEGORIES, positive_integer, validate_metadata, validate_preferred_time


BACKUP_LIMIT = 16 * 1024 * 1024
FORMAT = "tempora-backup"
BACKUP_VERSION = 4
RETIRED_TABLES = {"score_history", "goals"}
# Parents precede children. Keep task history because it contains learning observations.
TABLES = (
    "projects", "task_recurrences", "tasks", "events", "task_dependencies",
    "scheduling_preferences", "personalization", "event_templates",
    "task_history",
)


class InvalidBackup(ValueError):
    pass


class BackupTooLarge(ValueError):
    pass


def _encode(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("ascii")


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _layout(conn, table):
    return {row[1]: row[2] for row in conn.execute(f"PRAGMA table_info({table})")}


def _backup_from(conn):
    tables = {}
    size = 0
    for table in TABLES:
        columns = sorted(_layout(conn, table))
        names = ", ".join(columns)
        order = "task_id, prerequisite_id" if table == "task_dependencies" else "id"
        tables[table] = rows = []
        for row in conn.execute(f"SELECT {names} FROM {table} ORDER BY {order}"):
            record = list(row)
            size += len(_encode(record)) + 1
            if size > BACKUP_LIMIT:
                raise BackupTooLarge("This calendar exceeds the downloadable backup limit")
            rows.append(record)
    sequences = {name: seq for name, seq in conn.execute("SELECT name, seq FROM sqlite_sequence") if name in TABLES}
    contents = {
        "format": FORMAT,
        "schema_version": BACKUP_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tables": tables,
        "sequences": sequences,
    }
    raw = _encode({**contents, "checksum": _digest(_encode(contents))})
    if len(raw) > BACKUP_LIMIT:
        raise BackupTooLarge("This calendar exceeds the downloadable backup limit")
    return raw


def create_backup():
    with db.get_connection() as conn:
        # A read transaction pins one SQLite snapshot across all exported tables, including in WAL mode.
        conn.execute("BEGIN")
        raw = _backup_from(conn)
    validate_backup(raw)
    return raw


def _load_rows(conn, contents):
    tables = contents["tables"]
    sequences = contents["sequences"]
    serial_tables = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_schema WHERE type = 'table' AND instr(sql, 'AUTOINCREMENT') > 0"
    )}
    if not isinstance(sequences, dict) or sequences.keys() - serial_tables:
        raise InvalidBackup("Backup contains invalid record counters")
    if any(type(value) is not int or not 0 <= value < SQLITE_INTEGER_LIMIT for value in sequences.values()):
        raise InvalidBackup("Backup contains invalid record counters")

    conn.execute("PRAGMA defer_foreign_keys = ON")
    conn.execute("DELETE FROM planning_previews")
    conn.execute("DELETE FROM event_history")
    conn.execute("DELETE FROM focus_session")
    conn.execute("DELETE FROM reminder_receipts")
    for table in reversed(TABLES):
        conn.execute(f"DELETE FROM {table}")
    for table in TABLES:
        layout = _layout(conn, table)
        columns = sorted(layout)
        expected = [int if layout[column] == "INTEGER" else str for column in columns]
        rows = tables[table]
        if not isinstance(rows, list) or any(
            not isinstance(row, list) or len(row) != len(expected)
            or any(value is not None and type(value) is not kind for value, kind in zip(row, expected))
            for row in rows
        ):
            raise InvalidBackup("Backup contains invalid record fields")
        names = ", ".join(columns)
        values = ", ".join("?" for _ in columns)
        conn.executemany(f"INSERT INTO {table} ({names}) VALUES ({values})", rows)
    for name in serial_tables:
        largest_id = conn.execute(f"SELECT MAX(id) FROM {name}").fetchone()[0] or 0
        if sequences.get(name, 0) < largest_id:
            raise InvalidBackup("Backup contains record counters below existing IDs")
        current = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (name,)).fetchone()
        high_water = max(current[0] if current else 0, sequences.get(name, 0))
        conn.execute("DELETE FROM sqlite_sequence WHERE name = ?", (name,))
        if high_water:
            conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (name, high_water))


def _wall_endpoint(value):
    aware, wall = allocation_endpoint(value)
    if value != wall.isoformat():
        raise InvalidBackup("Calendar timestamps must use canonical local time")
    return aware.astimezone(timezone.utc), wall


def _utc_timestamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() != timezone.utc.utcoffset(None) or value not in (
        parsed.isoformat(), parsed.isoformat(timespec="microseconds")
    ):
        raise InvalidBackup("Learning and completion timestamps must use canonical UTC time")


def _record_timestamp(value):
    parsed = datetime.fromisoformat(value)
    if value not in (parsed.isoformat(), parsed.isoformat(timespec="microseconds"),
                     parsed.isoformat(sep=" ", timespec="seconds")):
        raise InvalidBackup("Backup contains invalid record timestamps")


def _verify_occurrence(task):
    _, start = _wall_endpoint(task["occurrence_start"])
    _, end = _wall_endpoint(task["occurrence_end"])
    prefix = f"repeat:{task['recurrence_id']}:{start.date().isoformat()}:"
    key = task["occurrence_key"]
    # Stored windows belong to the rule that produced them, which may have since been edited.
    days = (end.date() - start.date()).days
    weekly_window = 1 <= days <= 7 and end.weekday() == 0
    monthly_window = end.day == 1 and 1 <= days <= 31 and start.month != end.month
    valid_window = days == 1 or weekly_window or monthly_window
    if (start.time() != time.min or end.time() != time.min or not valid_window
            or not isinstance(key, str) or not key.startswith(prefix)):
        raise InvalidBackup("Backup contains an invalid recurring task occurrence")
    session = key[len(prefix):]
    if session != "1" and (not weekly_window or session not in ("2", "3", "4", "5", "6", "7")):
        raise InvalidBackup("Backup contains an invalid recurring session")
    return start, end


def _verify_tasks(conn):
    projects = {}
    for row in conn.execute("SELECT * FROM projects"):
        project = dict(row)
        _, _, status, deadline = normalize_project(project)
        if project["deadline"] != deadline:
            raise InvalidBackup("Backup contains a noncanonical project deadline")
        projects[project["id"]] = status
    for row in conn.execute("SELECT settings FROM task_recurrences"):
        settings = json.loads(row["settings"])
        if not isinstance(settings, dict) or settings != normalize_recurrence(settings):
            raise InvalidBackup("Backup contains invalid recurrence settings")
    tasks = {}
    windows = defaultdict(set)
    for row in conn.execute("SELECT * FROM tasks"):
        task = dict(row)
        preferred = task["preferred_time"]
        validate_task_fields({**task, "preferred_time": json.loads(preferred) if preferred is not None else None})
        _record_timestamp(task["created_at"])
        _record_timestamp(task["updated_at"])
        for field in ("original_duration", "actual_duration"):
            if task[field] is not None:
                positive_integer(task[field], field)
        if task["legacy_event_id"] is not None:
            positive_integer(task["legacy_event_id"], "legacy_event_id", SQLITE_INTEGER_LIMIT - 1)
        if task["status"] == "completed":
            _utc_timestamp(task["completed_at"])
        elif task["completed_at"] is not None or task["actual_duration"] is not None:
            raise InvalidBackup("Only completed tasks can have completion or total effort metadata")
        if task["status"] == "open" and projects.get(task["project_id"]) == "completed":
            raise InvalidBackup("A completed project contains an open task")
        occurrence = (task["occurrence_key"], task["occurrence_start"], task["occurrence_end"])
        if task["recurrence_id"] is not None:
            windows[task["recurrence_id"]].add(_verify_occurrence(task))
        elif any(value is not None for value in occurrence):
            raise InvalidBackup("A task occurrence is missing its recurrence")
        tasks[task["id"]] = task
    for periods in windows.values():
        previous_end = None
        for start, end in sorted(periods):
            if previous_end is not None and start < previous_end:
                raise InvalidBackup("Backup contains overlapping recurrence windows")
            previous_end = end
    return tasks


def _verify_events(conn, tasks):
    now = schedule_now(preserve_instant=True).astimezone(timezone.utc)
    budgets = defaultdict(list)
    owners = {}
    previous_end = None
    for row in conn.execute("""
        SELECT e.*, parent.type AS parent_type FROM events e
        LEFT JOIN events parent ON parent.id = e.parent_id ORDER BY e.start_time, e.id
    """):
        owners[row["id"]] = row["task_id"]
        start, wall_start = _wall_endpoint(row["start_time"])
        end, wall_end = _wall_endpoint(row["end_time"])
        if start >= end or previous_end is not None and start < previous_end:
            raise InvalidBackup("Backup contains invalid or overlapping calendar intervals")
        previous_end = end
        if row["locked"] not in (0, 1, None):
            raise InvalidBackup("Backup contains an invalid calendar lock")
        for field in ("created_at", "updated_at"):
            if row[field] is not None:
                _record_timestamp(row[field])
        validate_metadata({"title": row["title"], "notes": row["notes"] if row["notes"] is not None else ""})
        if row["preferred_time"] is not None:
            validate_preferred_time(json.loads(row["preferred_time"]))
        if row["parent_id"] is not None and (
            row["type"] != "recurring_instance" or row["parent_type"] != "recurring"
        ):
            raise InvalidBackup("Backup contains an invalid fixed recurrence parent")
        if row["all_day"] and (row["type"] != "event" or wall_start.time() != time.min or wall_end.time() != time.min):
            raise InvalidBackup("Backup contains an invalid all-day event")
        if row["type"] != "floating":
            if row["task_id"] is not None or row["work_outcome"] != "planned":
                raise InvalidBackup("A fixed commitment contains task allocation data")
            if row["type"] == "event" and row["series_id"] is not None:
                raise InvalidBackup("A standalone commitment contains recurring series metadata")
            if row["import_key"] is not None and (
                row["type"] != "event" or not re.fullmatch(r"[a-f0-9]{64}", row["import_key"])
            ):
                raise InvalidBackup("Backup contains an invalid calendar import identity")
            continue
        task = tasks.get(row["task_id"])
        if task is None or row["series_id"] is not None or row["import_key"] is not None:
            raise InvalidBackup("A work block is missing its task or contains fixed event metadata")
        seconds = (end - start).total_seconds()
        minutes = int(seconds // 60)
        if minutes <= 0 or (row["id"] != task["legacy_event_id"] and seconds != 60 * (row["duration"] or 0)):
            raise InvalidBackup("Backup contains an invalid work-block duration")
        if row["work_actual_minutes"] is not None:
            positive_integer(row["work_actual_minutes"], "work_actual_minutes")
        if start > now and (task["status"] != "open" or row["work_outcome"] != "planned"):
            raise InvalidBackup("A future work block already has a lifecycle outcome")
        if end > now and row["work_outcome"] == "planned" and task["status"] == "open":
            budgets[task["id"]].append(minutes)
    # Apply structural limits only to pending work. Calendar disruptions and past reports remain facts.
    for task_id, lengths in budgets.items():
        check_block_budget(tasks[task_id], lengths)
    return owners


def _verify_history(conn, owners):
    counters = dict(conn.execute("SELECT name, seq FROM sqlite_sequence WHERE name IN ('tasks', 'events')"))
    for row in conn.execute("SELECT * FROM task_history"):
        _record_timestamp(row["timestamp"])
        if row["undone_at"] is not None:
            _record_timestamp(row["undone_at"])
        snapshot = json.loads(row["snapshot"])
        if not isinstance(snapshot, dict) or not 1 <= row["task_id"] <= counters.get("tasks", 0):
            raise InvalidBackup("Backup contains invalid task history")
        if "unplanned_effort" in snapshot:
            report = snapshot["unplanned_effort"]
            if row["operation"] != "update" or not isinstance(report, dict) or report.keys() != {"at", "minutes"}:
                raise InvalidBackup("Backup contains an invalid unplanned effort report")
            _utc_timestamp(report["at"])
            positive_integer(report["minutes"], "actual minutes")
        for field, operation in (("effort_learning_at", "complete"), ("block_learning_at", "update")):
            if field in snapshot:
                _utc_timestamp(snapshot[field])
                if snapshot.get("category") not in CATEGORIES or row["operation"] != operation:
                    raise InvalidBackup("Backup contains an invalid effort observation")
        if "block_learning_at" in snapshot:
            if snapshot.get("outcome") != "completed":
                raise InvalidBackup("Backup contains an invalid effort observation")
            positive_integer(snapshot.get("actual_minutes"), "actual_minutes")
        if "manual_split" in snapshot:
            if snapshot["manual_split"] is not True or row["operation"] != "schedule":
                raise InvalidBackup("Backup contains an invalid manual block observation")
            start, _ = _wall_endpoint(snapshot.get("start"))
            end, _ = _wall_endpoint(snapshot.get("end"))
            if start >= end:
                raise InvalidBackup("Backup contains an invalid manual block observation")
        scheduled_event = row["operation"] == "schedule" and "event_id" in snapshot
        if scheduled_event or "block_learning_at" in snapshot or "manual_split" in snapshot:
            event_id = snapshot.get("event_id")
            if type(event_id) is not int or not 1 <= event_id <= counters.get("events", 0):
                raise InvalidBackup("Backup contains an invalid historical work-block ID")
            if event_id in owners and owners[event_id] != row["task_id"]:
                raise InvalidBackup("A work block belongs to a different task in its history")
        if "time_choice" in snapshot:
            choice = snapshot["time_choice"]
            if not isinstance(choice, dict) or row["operation"] != "update" or choice.get("category") not in CATEGORIES:
                raise InvalidBackup("Backup contains an invalid time choice")
            _utc_timestamp(choice.get("at"))
            dimension = choice.get("dimension", "period")
            values = [choice.get("chosen"), choice.get("other")]
            if values[0] == values[1] or not (
                dimension == "weekday" and all(type(value) is int and 0 <= value < 7 for value in values)
                or dimension == "period" and all(isinstance(value, str) and value in PERIODS for value in values)
            ):
                raise InvalidBackup("Backup contains an invalid time choice")


def _verify_rows(conn):
    if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok" or conn.execute("PRAGMA foreign_key_check").fetchone():
        raise InvalidBackup("Backup contains inconsistent records")
    preferences = conn.execute("SELECT * FROM scheduling_preferences WHERE id = 1").fetchone()
    personalization = conn.execute("SELECT * FROM personalization WHERE id = 1").fetchone()
    if preferences is None or personalization is None:
        raise InvalidBackup("Backup is missing calendar preferences")
    normalize_availability(json.loads(preferences["availability"]))
    parse_time_string(preferences["sleep_start"])
    parse_time_string(preferences["sleep_end"])
    _record_timestamp(preferences["updated_at"])
    if personalization["reset_at"] is not None:
        _utc_timestamp(personalization["reset_at"])
    for table in TABLES:
        if table != "task_dependencies" and conn.execute(f"SELECT 1 FROM {table} WHERE id <= 0").fetchone():
            raise InvalidBackup("Backup contains invalid record IDs")
    TopologicalSorter(read_dependencies(conn)).prepare()
    owners = _verify_events(conn, _verify_tasks(conn))
    _verify_history(conn, owners)
    for template in conn.execute("SELECT * FROM event_templates"):
        validate_metadata({field: template[field] for field in ("title", "category", "priority")})
        if not template["name"].strip() or template["use_count"] is not None and template["use_count"] < 0:
            raise InvalidBackup("Backup contains an invalid template")
        positive_integer(template["duration"], "duration")
        if template["notes"] is not None:
            validate_metadata({"notes": template["notes"]})
        for field in ("created_at", "updated_at", "last_used"):
            if template[field] is not None:
                _record_timestamp(template[field])


def validate_backup(raw):
    if len(raw) > BACKUP_LIMIT:
        raise BackupTooLarge("The backup exceeds the upload limit")
    try:
        contents = load_json(raw)
        if not isinstance(contents, dict) or contents.get("format") != FORMAT:
            raise InvalidBackup("Choose a Tempora backup file")
        version = contents.get("schema_version")
        if type(version) is not int or version not in (2, 3, BACKUP_VERSION):
            raise InvalidBackup("This backup archive version is unsupported")
        if contents.keys() != {"format", "schema_version", "created_at", "tables", "sequences", "checksum"}:
            raise InvalidBackup("Backup metadata is incomplete")
        checksum = contents.pop("checksum")
        if _digest(_encode(contents)) != checksum:
            raise InvalidBackup("Backup checksum is invalid")
        _utc_timestamp(contents["created_at"])
        tables = contents["tables"]
        retired = RETIRED_TABLES if version == 2 else set()
        if not isinstance(tables, dict) or tables.keys() != set(TABLES) | retired:
            raise InvalidBackup("Backup is missing calendar tables or contains unsupported tables")
        if version == 2:
            # Validate the checksum before discarding obsolete data from this archive format.
            if not isinstance(contents["sequences"], dict) or any(not isinstance(tables[name], list) for name in retired):
                raise InvalidBackup("Backup contains invalid legacy tables or counters")
            for name in retired:
                del tables[name]
                contents["sequences"].pop(name, None)
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.executescript(Path(SCHEMA_FILE).read_text(encoding="utf-8"))
            conn.execute("BEGIN")
            _load_rows(conn, contents)
            _verify_rows(conn)
    except InvalidBackup:
        raise
    except (sqlite3.Error, ValueError, TypeError, RecursionError, OverflowError, UnicodeError, KeyError) as exc:
        raise InvalidBackup("The backup is damaged or contains invalid calendar data") from exc
    return contents, {
        "created_at": contents["created_at"], "schema_version": version,
        "tasks": len(contents["tables"]["tasks"]), "events": len(contents["tables"]["events"]),
        "projects": len(contents["tables"]["projects"]), "digest": _digest(raw),
    }


def restore_backup(raw, digest):
    contents, info = validate_backup(raw)
    if digest != info["digest"]:
        raise InvalidBackup("Select and validate the backup again before restoring")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        recovery_path = db.save_snapshot("restore")
        _load_rows(conn, contents)
        # A restored calendar must invalidate in-flight previews even if all other inputs match.
        conn.execute("UPDATE scheduling_preferences SET updated_at = ? WHERE id = 1",
                     (schedule_now().isoformat(),))
        _verify_rows(conn)
    return recovery_path.name
