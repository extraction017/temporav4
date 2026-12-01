import json
from datetime import datetime

from database import EventConflictError, db
from utils.datetime_utils import parse_datetime, resolve_local_datetime


_PRIORITIES = {"high", "medium", "low"}
_CATEGORIES = {"Work", "Meeting", "Personal", "Recreational", "Meal"}
_STATUSES = {"open", "completed", "cancelled"}


def _validate_payload(data, partial=False):
    if not isinstance(data, dict):
        raise ValueError("Request body must be an object")
    if not partial and not str(data.get("title", "")).strip():
        raise ValueError("title is required")
    if "title" in data and not str(data["title"]).strip():
        raise ValueError("title is required")
    if "priority" in data and data["priority"] not in _PRIORITIES:
        raise ValueError("Invalid priority value")
    if "category" in data and data["category"] not in _CATEGORIES:
        raise ValueError("Invalid category value")
    if "notes" in data and len(data["notes"]) > 200:
        raise ValueError("Notes must be 200 characters or less")
    if "duration" in data:
        try:
            if int(data["duration"]) <= 0:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError("Duration must be a positive integer") from None
    for field in ("earliest_start", "deadline"):
        if field in data and data[field]:
            value = parse_datetime(data[field])
            if value is None:
                raise ValueError(f"Invalid {field}")
            resolve_local_datetime(value, ambiguous="reject")
    if "status" in data and data["status"] not in _STATUSES:
        raise ValueError("Invalid task status")


def _task_row(conn, task_id):
    row = conn.execute(
        """
        SELECT t.*, e.id AS allocation_id, e.start_time AS allocation_start,
               e.end_time AS allocation_end, e.locked AS allocation_locked
        FROM tasks t
        LEFT JOIN events e ON e.task_id = t.id
        WHERE t.id = ?
        """,
        (task_id,),
    ).fetchone()
    if not row:
        return None
    task = {key: row[key] for key in row.keys() if not key.startswith("allocation_")}
    if task["preferred_time"]:
        task["preferred_time"] = json.loads(task["preferred_time"])
    allocation = None
    if row["allocation_id"] is not None:
        allocation = {
            "id": row["allocation_id"],
            "start": row["allocation_start"],
            "end": row["allocation_end"],
            "locked": bool(row["allocation_locked"]),
        }
    task["allocation"] = allocation
    task["scheduled"] = allocation is not None
    return task


def list_tasks(status=None):
    with db.get_connection() as conn:
        query = "SELECT id FROM tasks"
        params = ()
        if status:
            if status not in _STATUSES:
                raise ValueError("Invalid task status")
            query += " WHERE status = ?"
            params = (status,)
        query += " ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END, deadline IS NULL, deadline, id"
        ids = [row["id"] for row in conn.execute(query, params)]
        return [_task_row(conn, task_id) for task_id in ids]


def get_task(task_id):
    with db.get_connection() as conn:
        return _task_row(conn, task_id)


def create_task(data):
    _validate_payload(data)
    now = datetime.now().isoformat(timespec="microseconds")
    preferred = data.get("preferred_time")
    if isinstance(preferred, dict):
        preferred = json.dumps(preferred)
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO tasks (
                title, notes, priority, category, duration, earliest_start,
                deadline, preferred_time, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(data["title"]).strip(), data.get("notes", ""),
                data.get("priority", "medium"), data.get("category", "Personal"),
                int(data.get("duration", 60)), data.get("earliest_start"),
                data.get("deadline"), preferred, now, now,
            ),
        )
        task_id = cursor.lastrowid
        snapshot = _task_row(conn, task_id)
        conn.execute(
            "INSERT INTO task_history (task_id, operation, snapshot) VALUES (?, 'create', ?)",
            (task_id, json.dumps(snapshot)),
        )
        return snapshot


def update_task(task_id, data):
    _validate_payload(data, partial=True)
    allowed = {
        "title", "notes", "priority", "category", "duration",
        "earliest_start", "deadline", "preferred_time",
    }
    invalid = set(data) - allowed
    if invalid:
        raise ValueError(f"Unsupported task fields: {sorted(invalid)}")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _task_row(conn, task_id)
        if not current:
            return None
        changes = dict(data)
        if "title" in changes:
            changes["title"] = str(changes["title"]).strip()
        if "duration" in changes:
            changes["duration"] = int(changes["duration"])
        if isinstance(changes.get("preferred_time"), dict):
            changes["preferred_time"] = json.dumps(changes["preferred_time"])
        snapshot = json.dumps(current)
        set_clause = ", ".join(f"{key} = ?" for key in changes)
        if set_clause:
            values = list(changes.values()) + [
                datetime.now().isoformat(timespec="microseconds"), task_id
            ]
            conn.execute(
                f"UPDATE tasks SET {set_clause}, updated_at = ? WHERE id = ?",
                values,
            )
            conn.execute(
                "INSERT INTO task_history (task_id, operation, snapshot) VALUES (?, 'update', ?)",
                (task_id, snapshot),
            )
        return _task_row(conn, task_id)


def _delete_allocation(conn, task_id, operation):
    row = conn.execute("SELECT * FROM events WHERE task_id = ?", (task_id,)).fetchone()
    if not row:
        return None
    conn.execute(
        "INSERT INTO task_history (task_id, operation, snapshot) VALUES (?, ?, ?)",
        (task_id, operation, json.dumps(dict(row))),
    )
    conn.execute("DELETE FROM events WHERE id = ?", (row["id"],))
    return dict(row)


def unschedule_task(task_id):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        task = _task_row(conn, task_id)
        if not task:
            return None
        _delete_allocation(conn, task_id, "unschedule")
        conn.execute(
            "UPDATE tasks SET updated_at = ? WHERE id = ?",
            (datetime.now().isoformat(timespec="microseconds"), task_id),
        )
        return _task_row(conn, task_id)


def schedule_task(task_id, start, end=None, locked=False):
    start_dt = parse_datetime(start)
    if start_dt is None:
        raise ValueError("Invalid allocation start")
    if end:
        end_dt = parse_datetime(end)
    else:
        end_dt = start_dt + __import__("datetime").timedelta(minutes=1)
    if end_dt is None or end_dt <= start_dt:
        raise ValueError("Allocation end must be after start")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        task = _task_row(conn, task_id)
        if not task:
            return None
        if task["status"] != "open":
            raise ValueError("Only open tasks can be scheduled")
        if task["allocation"]:
            raise ValueError("Task already has an allocation")
        if end is None:
            end_dt = start_dt + __import__("datetime").timedelta(minutes=task["duration"])
        start_value, end_value = start_dt.isoformat(), end_dt.isoformat()
        if db._has_conflict(conn, start_value, end_value):
            raise EventConflictError("Time slot is occupied")
        cursor = conn.execute(
            """
            INSERT INTO events (
                title, priority, type, category, start_time, end_time, locked,
                duration, earliest_start, deadline, preferred_time, notes, task_id
            ) VALUES (?, ?, 'floating', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task["title"], task["priority"], task["category"], start_value,
                end_value, 1 if locked else 0, task["duration"],
                task["earliest_start"], task["deadline"],
                json.dumps(task["preferred_time"]) if task["preferred_time"] else None,
                task["notes"], task_id,
            ),
        )
        conn.execute(
            "INSERT INTO task_history (task_id, operation, snapshot) VALUES (?, 'schedule', ?)",
            (task_id, json.dumps({"event_id": cursor.lastrowid, "start": start_value, "end": end_value})),
        )
        return _task_row(conn, task_id)


def transition_task(task_id, status, actual_duration=None):
    if status not in {"completed", "cancelled", "open"}:
        raise ValueError("Invalid lifecycle transition")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        task = _task_row(conn, task_id)
        if not task:
            return None
        if status == "open" and task["status"] != "completed":
            raise ValueError("Only completed tasks can be reopened")
        operation = "reopen" if status == "open" else (
            "complete" if status == "completed" else "cancel"
        )
        conn.execute(
            "INSERT INTO task_history (task_id, operation, snapshot) VALUES (?, ?, ?)",
            (task_id, operation, json.dumps(task)),
        )
        if status in {"completed", "cancelled"}:
            _delete_allocation(conn, task_id, operation)
        completed_at = datetime.now().isoformat(timespec="microseconds") if status == "completed" else None
        conn.execute(
            "UPDATE tasks SET status = ?, completed_at = ?, actual_duration = ?, updated_at = ? WHERE id = ?",
            (status, completed_at, actual_duration, datetime.now().isoformat(timespec="microseconds"), task_id),
        )
        return _task_row(conn, task_id)


def delete_task(task_id):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        task = _task_row(conn, task_id)
        if not task:
            return False
        _delete_allocation(conn, task_id, "delete")
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return True
