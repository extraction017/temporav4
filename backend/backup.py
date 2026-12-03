"""Versioned, data-only backups for the local calendar."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from graphlib import TopologicalSorter
import os

from database import SCHEMA_FILE, SCHEMA_VERSION, db
from personalization import PERIODS
from scheduling.availability import normalize_availability
from task_dependencies import read_dependencies
from task_recurrences import normalize_recurrence
from utils.datetime_utils import allocation_endpoint, parse_time_string, schedule_now
from utils.scheduling_validation import CATEGORIES, validate_metadata, validate_optional_timestamp, validate_preferred_time


BACKUP_LIMIT = 16 * 1024 * 1024
FORMAT = "tempora-backup"
# Parents precede children. Keep task history because it contains learning observations.
TABLES = (
    "projects", "task_recurrences", "tasks", "events", "task_dependencies",
    "scheduling_preferences", "personalization", "event_templates",
    "task_history", "score_history", "goals",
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
        "schema_version": SCHEMA_VERSION,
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
    if not isinstance(tables, dict) or set(tables) != set(TABLES):
        raise InvalidBackup("Backup is missing calendar tables or contains unsupported tables")
    sequences = contents["sequences"]
    serial_tables = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_schema WHERE type = 'table' AND instr(sql, 'AUTOINCREMENT') > 0"
    )}
    if not isinstance(sequences, dict) or sequences.keys() - serial_tables:
        raise InvalidBackup("Backup contains invalid record counters")
    if any(type(value) is not int or not 0 <= value < 2**63 - 1 for value in sequences.values()):
        raise InvalidBackup("Backup contains invalid record counters")

    conn.execute("PRAGMA defer_foreign_keys = ON")
    conn.execute("DELETE FROM planning_previews")
    conn.execute("DELETE FROM event_history")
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
        current = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (name,)).fetchone()
        high_water = max(current[0] if current else 0, sequences.get(name, 0))
        conn.execute("DELETE FROM sqlite_sequence WHERE name = ?", (name,))
        if high_water:
            conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (name, high_water))


def _verify_rows(conn):
    if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok" or conn.execute("PRAGMA foreign_key_check").fetchone():
        raise InvalidBackup("Backup contains inconsistent records")
    preferences = conn.execute("SELECT * FROM scheduling_preferences WHERE id = 1").fetchone()
    if preferences is None or conn.execute("SELECT 1 FROM personalization WHERE id = 1").fetchone() is None:
        raise InvalidBackup("Backup is missing calendar preferences")
    normalize_availability(json.loads(preferences["availability"]))
    parse_time_string(preferences["sleep_start"])
    parse_time_string(preferences["sleep_end"])
    TopologicalSorter(read_dependencies(conn)).prepare()
    for row in conn.execute("SELECT settings FROM task_recurrences"):
        normalize_recurrence(json.loads(row["settings"]))
    for task in conn.execute("SELECT * FROM tasks"):
        validate_metadata(dict(task))
        if task["id"] <= 0 or task["duration"] > 31 * 24 * 60:
            raise InvalidBackup("Backup contains invalid task records")
        for field in ("earliest_start", "deadline", "occurrence_start", "occurrence_end"):
            validate_optional_timestamp(task[field])
        if task["completed_at"]:
            datetime.fromisoformat(task["completed_at"])
        if task["preferred_time"] is not None:
            validate_preferred_time(json.loads(task["preferred_time"]))
    for event in conn.execute("SELECT * FROM events"):
        start, _ = allocation_endpoint(event["start_time"])
        end, _ = allocation_endpoint(event["end_time"])
        if (event["id"] <= 0 or start.astimezone(timezone.utc) >= end.astimezone(timezone.utc)
                or (event["type"] == "floating") != (event["task_id"] is not None)):
            raise InvalidBackup("Backup contains invalid calendar allocations")
        if event["all_day"] and (event["type"] != "event" or start.time() != datetime.min.time()
                                 or end.time() != datetime.min.time()):
            raise InvalidBackup("Backup contains an invalid all-day event")
    for row in conn.execute("SELECT snapshot FROM task_history"):
        snapshot = json.loads(row["snapshot"])
        if not isinstance(snapshot, dict):
            raise InvalidBackup("Backup contains invalid task history")
        for field in ("effort_learning_at", "block_learning_at"):
            if field in snapshot and (snapshot.get("category") not in CATEGORIES
                                      or not datetime.fromisoformat(snapshot[field]).tzinfo):
                raise InvalidBackup("Backup contains an invalid effort observation")
        if "time_choice" in snapshot:
            choice = snapshot["time_choice"]
            if (not isinstance(choice, dict) or not datetime.fromisoformat(choice.get("at")).tzinfo
                    or choice.get("category") not in CATEGORIES):
                raise InvalidBackup("Backup contains an invalid time choice")
            dimension = choice.get("dimension", "period")
            values = [choice.get("chosen"), choice.get("other")]
            if not (
                dimension == "weekday" and all(type(value) is int and 0 <= value < 7 for value in values)
                or dimension == "period" and all(isinstance(value, str) and value in PERIODS for value in values)
            ):
                raise InvalidBackup("Backup contains an invalid time choice")


def validate_backup(raw):
    if len(raw) > BACKUP_LIMIT:
        raise BackupTooLarge("The backup exceeds the upload limit")
    try:
        contents = json.loads(raw)
        if not isinstance(contents, dict) or contents.get("format") != FORMAT:
            raise InvalidBackup("Choose a Tempora backup file")
        if type(contents.get("schema_version")) is not int or contents["schema_version"] != SCHEMA_VERSION:
            raise InvalidBackup("This backup was created with an incompatible database version")
        if contents.keys() != {"format", "schema_version", "created_at", "tables", "sequences", "checksum"}:
            raise InvalidBackup("Backup metadata is incomplete")
        checksum = contents.pop("checksum")
        if _digest(_encode(contents)) != checksum or not datetime.fromisoformat(contents["created_at"]).tzinfo:
            raise InvalidBackup("Backup checksum or creation time is invalid")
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
        "created_at": contents["created_at"], "schema_version": SCHEMA_VERSION,
        "tasks": len(contents["tables"]["tasks"]), "events": len(contents["tables"]["events"]),
        "projects": len(contents["tables"]["projects"]), "digest": _digest(raw),
    }


def restore_backup(raw, digest):
    contents, info = validate_backup(raw)
    if digest != info["digest"]:
        raise InvalidBackup("Select and validate the backup again before restoring")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        previous = _backup_from(conn)
        validate_backup(previous)
        directory = Path(db.db_path).resolve().parent
        with NamedTemporaryFile(mode="wb", prefix="tempora-before-restore-", suffix=".json",
                                dir=directory, delete=False) as recovery:
            recovery.write(previous)
            recovery.flush()
            os.fsync(recovery.fileno())
        recovery_path = Path(recovery.name)
        _load_rows(conn, contents)
        # A restored calendar must invalidate in-flight previews even if all other inputs match.
        conn.execute("UPDATE scheduling_preferences SET updated_at = ? WHERE id = 1",
                     (schedule_now().isoformat(),))
        _verify_rows(conn)
    return recovery_path.name
