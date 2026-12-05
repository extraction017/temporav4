"""
TEMPORA Database Module - SQLite3 Implementation
Minimal MVP version with core operations only
"""

import sqlite3
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path
from scheduling.availability import normalize_availability
from utils.datetime_utils import allocation_endpoint, elapsed_minutes, parse_datetime, parse_time_string
from utils.scheduling_validation import positive_integer

# Get the directory where this file is located (backend/)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(BASE_DIR, "events.db")
SCHEMA_FILE = os.path.join(BASE_DIR, "schema.sql")
SCHEMA_VERSION = 5
_active_test_database = ContextVar("tempora_test_database", default=None)


class EventConflictError(Exception):
    """Raised when an event interval conflicts with the current schedule."""


class LockedEventError(Exception):
    """Raised when a time change targets a locked event."""


def _is_test_execution():
    return os.environ.get("TEMPORA_TESTING") == "1" or "pytest" in sys.modules


def _validate_test_database_path(path):
    resolved_path = os.path.realpath(os.fspath(path))
    temporary_root = os.path.realpath(tempfile.gettempdir())
    try:
        inside_temporary_root = os.path.commonpath(
            [resolved_path, temporary_root]
        ) == temporary_root
    except ValueError:
        inside_temporary_root = False

    if not inside_temporary_root or resolved_path in (temporary_root, os.path.realpath(DB_FILE)):
        raise RuntimeError(
            "Tests may only use an isolated database under the system temporary directory"
        )
    return resolved_path


class DatabaseManager:
    """Manages SQLite database operations for Tempora event system."""
    
    def __init__(self, db_path=None):
        """Create a manager without opening or initializing a database."""
        self._db_path = os.fspath(db_path) if db_path is not None else None

    @property
    def db_path(self):
        bound_path = self._db_path or _active_test_database.get()
        if _is_test_execution():
            if bound_path is None:
                raise RuntimeError(
                    "No isolated test database is active; refusing persistent database access"
                )
            return _validate_test_database_path(bound_path)
        return bound_path or os.environ.get("TEMPORA_DB_PATH") or DB_FILE

    @contextmanager
    def use_database(self, db_path):
        """Temporarily bind this execution context to a database file."""
        path = os.fspath(db_path)
        if _is_test_execution():
            path = _validate_test_database_path(path)
        token = _active_test_database.set(path)
        try:
            yield
        finally:
            _active_test_database.reset(token)
        
    @contextmanager
    def get_connection(self):
        """Context manager for database connections with proper cleanup."""
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row  # Enable column access by name
        conn.execute("PRAGMA foreign_keys = ON")  # Enable foreign key constraints
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    
    def init_db(self):
        """Initialize database with schema from schema.sql file."""
        if not os.path.exists(SCHEMA_FILE):
            raise FileNotFoundError(f"Schema file '{SCHEMA_FILE}' not found")
        
        with open(SCHEMA_FILE, 'r', encoding="utf-8") as f:
            schema_sql = f.read()
        
        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4, SCHEMA_VERSION):
                raise RuntimeError(f"Unsupported Tempora database schema version {version}")
            if version == SCHEMA_VERSION:
                return
            table_exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'events'"
            ).fetchone()
            if conn.execute("SELECT 1 FROM sqlite_schema WHERE type = 'table' LIMIT 1").fetchone():
                self.save_snapshot("migration")
            if version in (3, 4):
                if version == 4:
                    conn.execute("ALTER TABLE focus_session RENAME TO previous_focus_session")
                self._apply_schema(conn, schema_sql)
                if version == 4:
                    conn.execute("""
                        INSERT INTO focus_session (singleton,id,task_id,title,block_id,block_revision,state,
                            started_at,wall_ms,active_ms,gap_start,boot)
                        SELECT f.singleton,f.id,f.task_id,t.title,f.block_id,f.block_revision,f.state,
                            f.started_at,f.checkpoint * 1000,f.active_seconds * 1000,
                            CASE WHEN f.interrupted THEN f.checkpoint * 1000 END,f.boot
                        FROM previous_focus_session f JOIN tasks t ON t.id=f.task_id
                    """)
                    conn.execute("DROP TABLE previous_focus_session")
                conn.execute("DELETE FROM planning_previews")
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                return
            # Earlier releases shared an idempotent migration, and version 2 could
            # be stamped before all its required columns and indexes were present.
            if table_exists:
                columns = {
                    row["name"] for row in conn.execute("PRAGMA table_info(events)")
                }
                if "series_id" not in columns:
                    conn.execute("ALTER TABLE events ADD COLUMN series_id TEXT")
                if "task_id" not in columns:
                    conn.execute("ALTER TABLE events ADD COLUMN task_id INTEGER REFERENCES tasks(id) ON DELETE RESTRICT")
                if "work_outcome" not in columns:
                    conn.execute(
                        "ALTER TABLE events ADD COLUMN work_outcome TEXT NOT NULL DEFAULT 'planned' "
                        "CHECK(work_outcome IN ('planned', 'completed', 'missed'))"
                    )
                    conn.execute(
                        "ALTER TABLE events ADD COLUMN work_actual_minutes INTEGER "
                        "CHECK(work_actual_minutes IS NULL OR (work_actual_minutes > 0 AND work_outcome = 'completed'))"
                    )
                if "all_day" not in columns:
                    conn.execute("ALTER TABLE events ADD COLUMN all_day INTEGER NOT NULL DEFAULT 0 CHECK(all_day IN (0, 1))")
                if "import_key" not in columns:
                    conn.execute("ALTER TABLE events ADD COLUMN import_key TEXT")
            task_columns = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)")}
            if task_columns and "original_duration" not in task_columns:
                conn.execute("ALTER TABLE tasks ADD COLUMN original_duration INTEGER CHECK(original_duration > 0)")
                conn.execute("UPDATE tasks SET original_duration = duration")
                conn.execute("ALTER TABLE tasks ADD COLUMN remaining_minutes INTEGER CHECK(remaining_minutes > 0)")
                conn.execute("ALTER TABLE tasks ADD COLUMN min_block_minutes INTEGER CHECK(min_block_minutes > 0)")
                conn.execute("ALTER TABLE tasks ADD COLUMN max_blocks INTEGER NOT NULL DEFAULT 1 CHECK(max_blocks BETWEEN 1 AND 12)")
            if task_columns and "project_id" not in task_columns:
                conn.execute("ALTER TABLE tasks ADD COLUMN project_id INTEGER REFERENCES projects(id) ON DELETE RESTRICT")
                conn.execute("ALTER TABLE tasks ADD COLUMN is_milestone INTEGER NOT NULL DEFAULT 0 "
                             "CHECK(is_milestone IN (0, 1) AND (is_milestone = 0 OR project_id IS NOT NULL))")
            if task_columns and "recurrence_id" not in task_columns:
                conn.execute("ALTER TABLE tasks ADD COLUMN recurrence_id INTEGER REFERENCES task_recurrences(id) ON DELETE RESTRICT")
                for column in ("occurrence_key", "occurrence_start", "occurrence_end"):
                    conn.execute(f"ALTER TABLE tasks ADD COLUMN {column} TEXT")
            preference_columns = {row["name"] for row in conn.execute("PRAGMA table_info(scheduling_preferences)")}
            if preference_columns and "daily_work_minutes" not in preference_columns:
                conn.execute("ALTER TABLE scheduling_preferences ADD COLUMN daily_work_minutes INTEGER "
                             "CHECK(daily_work_minutes BETWEEN 1 AND 1440)")
                conn.execute("ALTER TABLE scheduling_preferences ADD COLUMN transition_minutes INTEGER NOT NULL DEFAULT 0 "
                             "CHECK(transition_minutes BETWEEN 0 AND 120)")
                for column in ("group_context", "balance_workload"):
                    conn.execute(f"ALTER TABLE scheduling_preferences ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0 "
                                 f"CHECK({column} IN (0, 1))")
            conn.execute("DROP INDEX IF EXISTS idx_events_task_id")
            conn.execute("DROP INDEX IF EXISTS idx_task_history_work_report")
            task_history_exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'task_history'"
            ).fetchone()
            if task_history_exists:
                task_history_columns = {
                    row["name"] for row in conn.execute("PRAGMA table_info(task_history)")
                }
                if "undone_at" not in task_history_columns:
                    conn.execute("ALTER TABLE task_history ADD COLUMN undone_at TEXT")
            before_schema = "DROP TRIGGER IF EXISTS cleanup_old_history;\n"
            after_schema = ""
            if conn.execute("PRAGMA foreign_key_list(task_history)").fetchone():
                before_schema += """
                    ALTER TABLE task_history RENAME TO old_task_history;
                    DROP INDEX IF EXISTS idx_task_history_task;
                    DROP INDEX IF EXISTS idx_task_history_time_choice;
                    DROP INDEX IF EXISTS idx_task_history_block_learning;
                """
                after_schema = """
                    INSERT INTO task_history
                        (id, task_id, operation, snapshot, undone_at, timestamp)
                    SELECT id, task_id, operation, snapshot, undone_at, timestamp
                    FROM old_task_history;
                    UPDATE sqlite_sequence SET seq = MAX(seq, COALESCE(
                        (SELECT seq FROM sqlite_sequence WHERE name = 'old_task_history'), 0
                    )) WHERE name = 'task_history';
                    INSERT INTO sqlite_sequence (name, seq)
                    SELECT 'task_history', seq FROM sqlite_sequence WHERE name = 'old_task_history'
                        AND NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'task_history');
                    DROP TABLE old_task_history;
                """
            self._apply_schema(conn, before_schema + schema_sql + after_schema)
            self._migrate_legacy_floating_tasks(conn)
            if table_exists:
                self._normalize_event_timestamps(conn)
            # Version 3 retires scores and goals. The snapshot above retains both.
            conn.execute("DROP TABLE IF EXISTS score_history")
            conn.execute("DROP TABLE IF EXISTS goals")
            conn.execute("DELETE FROM planning_previews")
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _apply_schema(conn, script):
        statement = ""
        for line in script.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                conn.execute(statement)
                statement = ""
        if statement.strip():
            raise RuntimeError("Incomplete database schema statement")

    @staticmethod
    def _normalize_event_timestamps(conn):
        events = conn.execute("SELECT id, start_time, end_time FROM events").fetchall()
        for event in events:
            original = (event["start_time"], event["end_time"])
            start, end = (allocation_endpoint(value)[1].isoformat() for value in original)
            if original != (start, end):
                conn.execute("UPDATE events SET start_time = ?, end_time = ? WHERE id = ?", (start, end, event["id"]))

    def save_snapshot(self, reason):
        """Save the committed calendar while the caller holds its write reservation."""
        path = Path(self.db_path).resolve()
        # A separate read connection avoids backing up the open write transaction.
        with tempfile.NamedTemporaryFile(prefix=f"tempora-before-{reason}-", suffix=".tmp",
                                         dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
        target = temporary.with_suffix(".sqlite3")
        try:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source, \
                    closing(sqlite3.connect(temporary)) as backup:
                source.backup(backup)
                if backup.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise sqlite3.DatabaseError("The SQLite copy failed its integrity check")
                backup.execute("PRAGMA journal_mode = DELETE")
            with temporary.open("rb+") as file:
                os.fsync(file.fileno())
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        return target

    def _migrate_legacy_floating_tasks(self, conn):
        """Create durable tasks for legacy floating events without duplicating them."""
        floating = conn.execute(
            "SELECT * FROM events WHERE type = 'floating' AND task_id IS NULL"
        ).fetchall()
        for event in floating:
            duration = event["duration"]
            if not isinstance(duration, int) or duration <= 0:
                try:
                    duration = elapsed_minutes(event["start_time"], event["end_time"])
                except ValueError:
                    start = parse_datetime(event["start_time"])
                    end = parse_datetime(event["end_time"])
                    duration = int((end - start).total_seconds() / 60)
            conn.execute(
                """
                INSERT INTO tasks (
                    title, notes, priority, category, duration,
                    earliest_start, deadline, preferred_time, legacy_event_id,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(legacy_event_id) DO NOTHING
                """,
                (
                    event["title"], event["notes"] or "", event["priority"],
                    event["category"], max(1, duration),
                    event["earliest_start"], event["deadline"],
                    event["preferred_time"], event["id"],
                    event["created_at"] or datetime.now().isoformat(),
                    event["updated_at"] or datetime.now().isoformat(),
                ),
            )
            task = conn.execute(
                "SELECT id FROM tasks WHERE legacy_event_id = ?", (event["id"],)
            ).fetchone()
            if task:
                conn.execute(
                    "UPDATE events SET task_id = ? WHERE id = ?",
                    (task["id"], event["id"]),
                )

    def get_all_events(self):
        """Retrieve all events from database as list of dictionaries."""
        with self.get_connection() as conn:
            events = [self._project_task_metadata(conn, self._row_to_dict(row)) for row in conn.execute(
                "SELECT * FROM events"
            )]
            return sorted(events, key=lambda event: parse_datetime(event["start"]))
    
    def get_future_events(self, from_date=None):
        """
        Retrieve only future events (end_time >= from_date).
        Used for optimized conflict checking - past events can't conflict.
        
        Args:
            from_date: ISO format datetime string (default: now)
        
        Returns:
            List of event dictionaries with end_time >= from_date
        """
        cutoff = parse_datetime(from_date) if from_date else datetime.now()
        if cutoff is None:
            raise ValueError("from_date must be a valid datetime")
        with self.get_connection() as conn:
            events = [self._row_to_dict(row) for row in conn.execute(
                "SELECT * FROM events"
            )]
            future = [
                event for event in events
                if parse_datetime(event["end"]) >= cutoff
            ]
            return sorted((self._project_task_metadata(conn, event) for event in future),
                          key=lambda event: parse_datetime(event["start"]))
    
    def get_event_by_id(self, event_id):
        """Retrieve a single event by ID."""
        with self.get_connection() as conn:
            cursor = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,))
            row = cursor.fetchone()
            return self._project_task_metadata(conn, self._row_to_dict(row)) if row else None

    @staticmethod
    def _project_task_metadata(conn, event):
        if not event or not event.get("task_id"):
            return event
        task = conn.execute(
            "SELECT title, notes, priority, category, earliest_start, "
            "deadline, preferred_time, status FROM tasks WHERE id = ?",
            (event["task_id"],),
        ).fetchone()
        if not task:
            return event
        if task["status"] != "open":
            event["task_status"] = task["status"]
        for field in ("title", "notes", "priority", "category",
                      "earliest_start", "deadline"):
            event[field] = task[field]
        event["preferred_time"] = json.loads(task["preferred_time"]) if task["preferred_time"] else None
        return event
    
    def _insert_event(self, conn, event_dict, history_operation=None):
        if event_dict.get("task_id") is not None:
            raise ValueError("Task allocations must be created through the task service")
        preferred_time = event_dict.get('preferred_time')
        if isinstance(preferred_time, dict):
            preferred_time = json.dumps(preferred_time) if preferred_time else None
        query = """
            INSERT INTO events (
                title, priority, type, category, start_time, end_time, locked,
                parent_id, series_id, duration, frequency, earliest_start, deadline,
                preferred_time, notes, task_id, all_day, import_key
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        start = event_dict.get("start", event_dict.get("start_time"))
        end = event_dict.get("end", event_dict.get("end_time"))
        _, start_dt = allocation_endpoint(start)
        _, end_dt = allocation_endpoint(end)
        if end_dt <= start_dt:
            raise ValueError("Events require a valid interval with end after start")
        start = start_dt.isoformat()
        end = end_dt.isoformat()
        values = (
            event_dict.get('title'),
            event_dict.get('priority'),
            event_dict.get('type'),
            event_dict.get('category', 'Personal'),
            start,
            end,
            1 if event_dict.get('locked', False) else 0,
            event_dict.get('parent_id'),
            event_dict.get('series_id'),
            event_dict.get('duration'),
            event_dict.get('frequency'),
            event_dict.get('earliest_start'),
            event_dict.get('deadline'),
            preferred_time,
            event_dict.get('notes', ''),
            event_dict.get('task_id'),
            int(event_dict.get('all_day', False)),
            event_dict.get('import_key'),
        )
        if self._has_conflict(conn, start, end):
            raise EventConflictError("Time slot is occupied")
        cursor = conn.execute(query, values)
        event_id = cursor.lastrowid
        if history_operation:
            snapshot = dict(conn.execute(
                "SELECT * FROM events WHERE id = ?", (event_id,)
            ).fetchone())
            conn.execute(
                "INSERT INTO event_history (event_id, operation, snapshot) "
                "VALUES (?, ?, ?)",
                (event_id, history_operation, json.dumps(snapshot)),
            )
        return event_id

    @staticmethod
    def _record_batch_history(conn, operation, snapshots):
        if not snapshots:
            return
        conn.execute(
            "INSERT INTO event_history "
            "(event_id, operation, snapshot, operation_details) "
            "VALUES (?, ?, ?, ?)",
            (
                snapshots[0]["id"],
                operation,
                json.dumps(snapshots[0]),
                json.dumps({"affected_events": snapshots}),
            ),
        )

    def create_event(self, event_dict, history_operation=None):
        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            event_id = self._insert_event(conn, event_dict, history_operation)
        return self.get_event_by_id(event_id)

    def create_event_batch(self, event_dicts, history_operation=None):
        if not event_dicts:
            return []
        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            event_ids = [self._insert_event(conn, event) for event in event_dicts]
            if history_operation:
                snapshots = [
                    dict(conn.execute(
                        "SELECT * FROM events WHERE id = ?", (event_id,)
                    ).fetchone())
                    for event_id in event_ids
                ]
                self._record_batch_history(conn, history_operation, snapshots)
        return [self.get_event_by_id(event_id) for event_id in event_ids]

    def update_recurring_series(self, event_id, updates, scope):
        allowed_fields = {"title", "priority", "category", "notes", "duration"}
        invalid_fields = set(updates) - allowed_fields
        if invalid_fields:
            raise ValueError(f"Unsupported recurring event fields: {sorted(invalid_fields)}")
        if scope not in {"this", "future", "all"}:
            raise ValueError("Invalid recurring event scope")
        if "duration" in updates:
            updates = {**updates, "duration": positive_integer(updates["duration"], "duration")}

        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            event = conn.execute(
                "SELECT * FROM events WHERE id = ?", (event_id,)
            ).fetchone()
            if event is None:
                return {"success": False, "error": "Event not found"}

            if scope == "this":
                rows = [event]
            elif event["series_id"]:
                rows = conn.execute(
                    "SELECT * FROM events WHERE series_id = ? ORDER BY start_time, id",
                    (event["series_id"],),
                ).fetchall()
            elif event["parent_id"] or event["type"] == "recurring":
                parent_id = event["parent_id"] or event["id"]
                rows = conn.execute(
                    "SELECT * FROM events WHERE id = ? OR parent_id = ? "
                    "ORDER BY start_time, id",
                    (parent_id, parent_id),
                ).fetchall()
            else:
                rows = [event]

            if scope == "future":
                event_start = parse_datetime(event["start_time"])
                rows = [
                    row for row in rows
                    if parse_datetime(row["start_time"]) >= event_start
                ]

            if not rows or not updates:
                return {"success": True, "updated_count": len(rows), "scope": scope}

            row_ids = {row["id"] for row in rows}
            changes = []
            intervals_changed = False
            for row in rows:
                start = parse_datetime(row["start_time"])
                end = parse_datetime(row["end_time"])
                if start is None or end is None or end <= start:
                    raise ValueError(f"Event {row['id']} has an invalid stored interval")
                row_updates = dict(updates)
                if "duration" in row_updates:
                    _, end = allocation_endpoint(start + timedelta(minutes=row_updates["duration"]))
                    allocation_endpoint(start)
                    row_updates["end_time"] = end.isoformat()
                if end <= start:
                    raise ValueError("Events require an interval with end after start")
                interval_changed = end.isoformat() != parse_datetime(
                    row["end_time"]
                ).isoformat()
                if interval_changed and row["locked"]:
                    raise LockedEventError("Locked events cannot be moved")
                intervals_changed = intervals_changed or interval_changed
                changes.append((row, row_updates, start, end))

            if intervals_changed:
                existing = [
                    row for row in conn.execute(
                        "SELECT id, start_time, end_time FROM events"
                    )
                    if row["id"] not in row_ids
                ]
                planned = []
                for row, _, start, end in changes:
                    for existing_row in existing:
                        existing_start = parse_datetime(existing_row["start_time"])
                        existing_end = parse_datetime(existing_row["end_time"])
                        if (
                            existing_start and existing_end
                            and start < existing_end and end > existing_start
                        ):
                            raise EventConflictError("Time slot is occupied")
                    for other_id, other_start, other_end in planned:
                        if (
                            other_id != row["id"]
                            and start < other_end and end > other_start
                        ):
                            raise EventConflictError("Recurring instances would overlap")
                    planned.append((row["id"], start, end))

            self._record_batch_history(
                conn, "update", [dict(row) for row in rows]
            )
            updated_at = datetime.now().isoformat(timespec="microseconds")
            for row, row_updates, _, _ in changes:
                set_clauses = [f"{key} = ?" for key in row_updates]
                values = list(row_updates.values())
                set_clauses.append("updated_at = ?")
                values.extend((updated_at, row["id"]))
                conn.execute(
                    f"UPDATE events SET {', '.join(set_clauses)} WHERE id = ?",
                    values,
                )
            return {"success": True, "updated_count": len(rows), "scope": scope}
    
    def delete_event(self, event_id, history_operation=None):
        """
        Delete an event by ID.
        Cascades to delete recurring instances due to foreign key constraint.
        Returns the number of deleted events.
        """
        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            event = conn.execute(
                "SELECT * FROM events WHERE id = ?", (event_id,)
            ).fetchone()
            if event is None:
                return 0

            if event["series_id"]:
                rows = conn.execute(
                    "SELECT * FROM events WHERE series_id = ? ORDER BY id",
                    (event["series_id"],),
                ).fetchall()
            elif event["type"] == "recurring" or event["parent_id"]:
                parent_id = event["parent_id"] or event_id
                rows = conn.execute(
                    "SELECT * FROM events WHERE id = ? OR parent_id = ? ORDER BY id",
                    (parent_id, parent_id),
                ).fetchall()
            else:
                rows = [event]

            if any(row["locked"] for row in rows):
                raise LockedEventError("Locked events must be unlocked before deletion")
            if any(row["task_id"] is not None for row in rows):
                raise ValueError("Task allocations must be updated through the task service")
            if history_operation:
                snapshots = [dict(row) for row in rows]
                if len(snapshots) > 1:
                    self._record_batch_history(conn, history_operation, snapshots)
                else:
                    conn.execute(
                        "INSERT INTO event_history (event_id, operation, snapshot) "
                        "VALUES (?, ?, ?)",
                        (event_id, history_operation, json.dumps(snapshots[0])),
                    )
            for row in reversed(rows):
                conn.execute("DELETE FROM events WHERE id = ?", (row["id"],))
            return len(rows)
    
    def update_event(self, event_id, updates, history_operation=None, expected_interval=None):
        """
        Update an existing event with the provided fields.
        
        Args:
            event_id: ID of the event to update
            updates: Dictionary of fields to update (e.g., {'title': 'New Title', 'notes': 'Some notes'})
        
        Returns:
            True if updated successfully, False otherwise
        """
        if not updates:
            return True  # Nothing to update

        allowed_fields = {
            "title", "priority", "category", "start_time", "end_time",
            "locked", "duration", "frequency", "earliest_start",
            "deadline", "preferred_time", "notes",
        }
        invalid_fields = set(updates) - allowed_fields
        if invalid_fields:
            raise ValueError(f"Unsupported event fields: {sorted(invalid_fields)}")

        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute(
                "SELECT * FROM events WHERE id = ?",
                (event_id,),
            ).fetchone()
            if current is None:
                return False

            if current["task_id"] is not None:
                raise ValueError("Task allocations must be updated through the task service")
            current_start = parse_datetime(current["start_time"])
            current_end = parse_datetime(current["end_time"])
            if expected_interval is not None and (current_start, current_end) != expected_interval:
                raise EventConflictError("Event time has changed. Refresh and try again.")
            if current_start is None or current_end is None or current_end <= current_start:
                raise ValueError(f"Event {event_id} has an invalid stored interval")
            start_dt = current_start
            end_dt = current_end
            if "start_time" in updates:
                _, start_dt = allocation_endpoint(updates["start_time"])
            if "end_time" in updates:
                _, end_dt = allocation_endpoint(updates["end_time"])
            elif "duration" in updates and "start_time" not in updates:
                _, end_dt = allocation_endpoint(
                    start_dt + timedelta(minutes=positive_integer(updates["duration"], "duration"))
                )
            if start_dt is None or end_dt is None or end_dt <= start_dt:
                raise ValueError("Events require a valid interval with end after start")
            start = start_dt.isoformat()
            end = end_dt.isoformat()
            interval_changed = (
                start != current_start.isoformat() or end != current_end.isoformat()
            )
            if interval_changed and current["locked"]:
                raise LockedEventError("Locked events cannot be moved")
            if interval_changed and self._has_conflict(
                conn, start, end, exclude_id=event_id
            ):
                raise EventConflictError("Time slot is occupied")
            if history_operation:
                conn.execute(
                    "INSERT INTO event_history (event_id, operation, snapshot) "
                    "VALUES (?, ?, ?)",
                    (event_id, history_operation, json.dumps(dict(current))),
                )

            normalized_updates = dict(updates)
            if interval_changed or "start_time" in normalized_updates or "end_time" in normalized_updates:
                normalized_updates["start_time"] = start
                normalized_updates["end_time"] = end
            if interval_changed and current["type"] in ("recurring", "recurring_instance"):
                normalized_updates["duration"] = int((end_dt - start_dt).total_seconds() / 60)
            if interval_changed and current["all_day"] and (start_dt.time() != datetime.min.time() or end_dt.time() != datetime.min.time()):
                normalized_updates["all_day"] = 0
            set_clauses = [f"{key} = ?" for key in normalized_updates]
            values = list(normalized_updates.values())
            set_clauses.append("updated_at = ?")
            values.append(datetime.now().isoformat(timespec="microseconds"))
            values.append(event_id)
            query = f"UPDATE events SET {', '.join(set_clauses)} WHERE id = ?"
            cursor = conn.execute(query, values)
            return cursor.rowcount > 0

    @staticmethod
    def _has_conflict(conn, start_time, end_time, exclude_id=None):
        start = parse_datetime(start_time)
        end = parse_datetime(end_time)
        if start is None or end is None or end <= start:
            raise ValueError("A valid interval is required for conflict checking")
        for event in conn.execute("SELECT id, start_time, end_time FROM events"):
            if exclude_id is not None and event["id"] == exclude_id:
                continue
            event_start = parse_datetime(event["start_time"])
            event_end = parse_datetime(event["end_time"])
            if event_start and event_end and start < event_end and end > event_start:
                return True
        return False
    
    def delete_recurring_instance(self, event_id, history_operation=None):
        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            event = conn.execute(
                "SELECT * FROM events WHERE id = ? AND type = 'recurring_instance'",
                (event_id,),
            ).fetchone()
            if event is None:
                return False
            if event["locked"]:
                raise LockedEventError("Locked events must be unlocked before deletion")
            if history_operation:
                conn.execute(
                    "INSERT INTO event_history (event_id, operation, snapshot) "
                    "VALUES (?, ?, ?)",
                    (event_id, history_operation, json.dumps(dict(event))),
                )
            cursor = conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
            return cursor.rowcount > 0

    def delete_future_recurring_instances(self, event_id, history_operation=None):
        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            event = conn.execute(
                "SELECT * FROM events WHERE id = ? AND type = 'recurring_instance'",
                (event_id,),
            ).fetchone()
            if event is None:
                return 0

            if event["series_id"]:
                rows = conn.execute(
                    "SELECT * FROM events WHERE series_id = ? "
                    "AND type = 'recurring_instance' "
                    "ORDER BY start_time, id",
                    (event["series_id"],),
                ).fetchall()
            elif event["parent_id"]:
                rows = conn.execute(
                    "SELECT * FROM events WHERE parent_id = ? "
                    "AND type = 'recurring_instance' "
                    "ORDER BY start_time, id",
                    (event["parent_id"],),
                ).fetchall()
            else:
                rows = [event]

            cutoff = parse_datetime(event["start_time"])
            rows = [row for row in rows if parse_datetime(row["start_time"]) >= cutoff]
            if any(row["locked"] for row in rows):
                raise LockedEventError("Locked events must be unlocked before deletion")
            snapshots = [dict(row) for row in rows]
            if history_operation:
                if len(snapshots) > 1:
                    self._record_batch_history(conn, history_operation, snapshots)
                elif snapshots:
                    conn.execute(
                        "INSERT INTO event_history (event_id, operation, snapshot) "
                        "VALUES (?, ?, ?)",
                        (event_id, history_operation, json.dumps(snapshots[0])),
                    )
            for row in rows:
                conn.execute("DELETE FROM events WHERE id = ?", (row["id"],))
            return len(rows)

    def get_future_recurring_instances(self, event_id):
        with self.get_connection() as conn:
            event = conn.execute(
                "SELECT * FROM events WHERE id = ? AND type = 'recurring_instance'",
                (event_id,),
            ).fetchone()
            if event is None:
                return []

            if event["series_id"]:
                rows = conn.execute(
                    "SELECT id FROM events WHERE series_id = ? "
                    "AND type = 'recurring_instance' "
                    "ORDER BY start_time, id",
                    (event["series_id"], event["start_time"]),
                ).fetchall()
            elif event["parent_id"]:
                rows = conn.execute(
                    "SELECT id FROM events WHERE parent_id = ? "
                    "AND type = 'recurring_instance' "
                    "ORDER BY start_time, id",
                    (event["parent_id"], event["start_time"]),
                ).fetchall()
            else:
                rows = [event]
            return [row["id"] for row in rows]
    
    def check_conflicts(self, start_time, end_time, exclude_id=None):
        """
        Check if a time slot conflicts with existing events.
        Uses half-open interval boundaries: adjacent events do not conflict.
        
        Args:
            start_time: ISO format datetime string
            end_time: ISO format datetime string
            exclude_id: Optional event ID to exclude from conflict check (for updates)
        
        Returns:
            True if conflict exists, False if slot is free
        """
        with self.get_connection() as conn:
            return self._has_conflict(
                conn, start_time, end_time, exclude_id=exclude_id
            )
    
    def toggle_lock(self, event_id):
        """
        Toggle the locked status of an event.
        Returns the updated event or None if not found.
        """
        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
            if row is None:
                return None
            if row["task_id"] is not None:
                raise ValueError("Task allocations must be updated through the task service")
            conn.execute(
                "UPDATE events SET locked = ?, updated_at = ? WHERE id = ?",
                (int(not row["locked"]), datetime.now().isoformat(timespec="microseconds"), event_id),
            )
            return self._row_to_dict(conn.execute(
                "SELECT * FROM events WHERE id = ?", (event_id,)
            ).fetchone())


    def _row_to_dict(self, row):
        """
        Convert SQLite Row object to dictionary matching app.py's event format.
        Maps database field names back to app field names.
        """
        if not row:
            return None
        
        event = {
            'id': row['id'],
            'title': row['title'],
            'priority': row['priority'],
            'type': row['type'],
            'category': row['category'],  # Add category field
            'start': row['start_time'],  # Map back from start_time → start
            'end': row['end_time'],      # Map back from end_time → end
            'locked': bool(row['locked'])
        }
        
        event['notes'] = row['notes'] or ''
        if row['all_day']:
            event['all_day'] = True
        
        # Add optional fields only if they're not NULL
        if row['parent_id'] is not None:
            event['parent_id'] = row['parent_id']
        if row['series_id'] is not None:
            event['series_id'] = row['series_id']
        if row['duration'] is not None:
            event['duration'] = row['duration']
        if row['frequency'] is not None:
            event['frequency'] = row['frequency']
        if row['earliest_start'] is not None:
            event['earliest_start'] = row['earliest_start']
        if row['deadline'] is not None:
            event['deadline'] = row['deadline']
        if row['preferred_time'] is not None:
            event['preferred_time'] = json.loads(row['preferred_time'])
        if row['task_id'] is not None:
            event['task_id'] = row['task_id']
            event['work_outcome'] = row['work_outcome']
            event['work_actual_minutes'] = row['work_actual_minutes']
        
        return event
    
    def get_events_in_range(self, start_date, end_date, *, conn=None):
        """Return events overlapping the half-open interval [start_date, end_date)."""
        if conn is None:
            with self.get_connection() as read_conn:
                return self.get_events_in_range(start_date, end_date, conn=read_conn)
        start = parse_datetime(start_date)
        end = parse_datetime(end_date)
        if start is None or end is None or end <= start:
            raise ValueError("A valid date interval is required")
        events = (self._row_to_dict(row) for row in conn.execute("SELECT * FROM events"))
        matching = [event for event in events if parse_datetime(event["start"]) < end
                    and parse_datetime(event["end"]) > start]
        return sorted((self._project_task_metadata(conn, event) for event in matching),
                      key=lambda event: parse_datetime(event["start"]))
    
    @staticmethod
    def _preferences(conn, *, versioned=False):
        preferences = dict(conn.execute(
            "SELECT availability, sleep_start, sleep_end, round_to_minutes, updated_at, daily_work_minutes, "
            "transition_minutes, group_context, balance_workload "
            "FROM scheduling_preferences WHERE id = 1"
        ).fetchone())
        preferences["availability"] = json.loads(preferences["availability"])
        for key in ("group_context", "balance_workload"):
            preferences[key] = bool(preferences[key])
        if not versioned:
            preferences.pop("updated_at")
        return preferences

    def get_user_preferences(self):
        with self.get_connection() as conn:
            return self._preferences(conn)

    def update_user_preferences(self, preferences):
        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            saved = self._preferences(conn)
            if unknown := preferences.keys() - saved.keys():
                raise ValueError(f"Unknown preference: {min(unknown)}")
            updated = {**saved, **preferences}
            updated["availability"] = normalize_availability(updated["availability"])
            for key in ("sleep_start", "sleep_end"):
                updated[key] = parse_time_string(updated[key]).strftime("%H:%M")
            rounding = updated["round_to_minutes"]
            if type(rounding) is not int or rounding not in (5, 10, 15, 30):
                raise ValueError("round_to_minutes must be 5, 10, 15, or 30")
            cap = updated["daily_work_minutes"]
            if cap is not None and (type(cap) is not int or not 1 <= cap <= 1440):
                raise ValueError("Daily work limit must be between 1 and 1440 minutes")
            transition = updated["transition_minutes"]
            if type(transition) is not int or not 0 <= transition <= 120:
                raise ValueError("Transition buffer must be between 0 and 120 minutes")
            if any(type(updated[key]) is not bool for key in ("group_context", "balance_workload")):
                raise ValueError("Workload and grouping preferences must be booleans")
            if saved == updated:
                return saved
            conn.execute(
                "UPDATE scheduling_preferences SET sleep_start = :sleep_start, sleep_end = :sleep_end, "
                "availability = :availability, round_to_minutes = :round_to_minutes, "
                "daily_work_minutes = :daily_work_minutes, transition_minutes = :transition_minutes, "
                "group_context = :group_context, balance_workload = :balance_workload, "
                "updated_at = :updated_at WHERE id = 1",
                {**updated, "availability": json.dumps(updated["availability"]),
                 "updated_at": datetime.now().isoformat(timespec="microseconds")},
            )
            return updated

    def execute_query(self, query, params=None):
        """
        Execute a custom SQL query and return results as list of dictionaries.
        
        Args:
            query: SQL query string
            params: Tuple or list of parameters for the query (optional)
        
        Returns:
            List of event dictionaries
        """
        with self.get_connection() as conn:
            if params:
                cursor = conn.execute(query, params)
            else:
                cursor = conn.execute(query)
            rows = cursor.fetchall()
            return [
                self._row_to_dict(row)
                if {"start_time", "end_time", "type"}.issubset(row.keys())
                else dict(row)
                for row in rows
            ]

    def execute_update(self, query, params=None):
        """Execute one statement and return its affected-row count."""
        with self.get_connection() as conn:
            cursor = conn.execute(query, params or ())
            return cursor.rowcount


# Global database instance
db = DatabaseManager()
