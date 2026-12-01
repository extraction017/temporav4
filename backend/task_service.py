import json
from datetime import datetime, timedelta, timezone

from database import EventConflictError, db
from scheduling.core import overlaps_sleep, within_work_hours
from utils.datetime_utils import (
    elapsed_minutes, parse_datetime, resolve_local_datetime, schedule_now,
)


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
    if "notes" in data and not isinstance(data["notes"], str):
        raise ValueError("notes must be text")
    if "notes" in data and len(data["notes"]) > 200:
        raise ValueError("Notes must be 200 characters or less")
    if "duration" in data:
        try:
            if int(data["duration"]) <= 0:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError("Duration must be a positive integer") from None
    bounds = {}
    for field in ("earliest_start", "deadline"):
        if field in data and data[field]:
            value = parse_datetime(data[field])
            if value is None:
                raise ValueError(f"Invalid {field}")
            resolve_local_datetime(value, ambiguous="reject")
            bounds[field] = value
    if bounds.get("earliest_start") and bounds.get("deadline"):
        if bounds["deadline"] <= bounds["earliest_start"]:
            raise ValueError("deadline must be after earliest_start")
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


def _allocation_bounds(task, start, end, preferences, events, now=None, check_now=True):
    start_aware = resolve_local_datetime(start, ambiguous="reject")
    end_aware = resolve_local_datetime(end, ambiguous="reject")
    if start_aware is None or end_aware is None:
        raise ValueError("Allocation timestamps are required")
    start_utc = start_aware.astimezone(timezone.utc)
    end_utc = end_aware.astimezone(timezone.utc)
    if end_utc <= start_utc:
        raise ValueError("Allocation end must be after start")
    if elapsed_minutes(start_aware, end_aware) != int(task["duration"]):
        raise ValueError("Allocation duration must match task duration")
    if check_now:
        now_aware = resolve_local_datetime(now or schedule_now(preserve_instant=True))
        if start_utc < now_aware.astimezone(timezone.utc):
            raise ValueError("Allocation cannot start in the past")
    earliest = task.get("earliest_start")
    if earliest and start_utc < resolve_local_datetime(earliest).astimezone(timezone.utc):
        raise ValueError("Allocation starts before the earliest permissible time")
    deadline = task.get("deadline")
    if deadline and end_utc > resolve_local_datetime(deadline).astimezone(timezone.utc):
        raise ValueError("Allocation ends after the deadline")
    start_wall = start_aware.astimezone(resolve_local_datetime(start_aware).tzinfo).replace(tzinfo=None)
    end_wall = end_aware.astimezone(resolve_local_datetime(end_aware).tzinfo).replace(tzinfo=None)
    if not within_work_hours(start_wall, end_wall, preferences) or overlaps_sleep(
        start_wall, end_wall, preferences
    ):
        raise ValueError("Allocation is outside permitted work hours")
    for event in events:
        event_start = resolve_local_datetime(event["start"])
        event_end = resolve_local_datetime(event["end"])
        if start_utc < event_end.astimezone(timezone.utc) and end_utc > event_start.astimezone(timezone.utc):
            raise EventConflictError("Time slot is occupied")
    return start_aware, end_aware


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


def _normalize_task_changes(data):
    _validate_payload(data, partial=True)
    allowed = {
        "title", "notes", "priority", "category", "duration",
        "earliest_start", "deadline", "preferred_time",
    }
    invalid = set(data) - allowed
    if invalid:
        raise ValueError(f"Unsupported task fields: {sorted(invalid)}")
    changes = dict(data)
    if "title" in changes:
        changes["title"] = str(changes["title"]).strip()
    if "duration" in changes:
        changes["duration"] = int(changes["duration"])
    if isinstance(changes.get("preferred_time"), dict):
        changes["preferred_time"] = json.dumps(changes["preferred_time"])
    return changes


def mutate_task_and_allocation(task_id, data, start=None, end=None, locked=None):
    changes = _normalize_task_changes(data)
    allocation_requested = start is not None or end is not None or locked is not None
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _task_row(conn, task_id)
        if not current:
            return None
        allocation = current["allocation"]
        projected = dict(current)
        projected.update(changes)
        _validate_payload({
            "earliest_start": projected.get("earliest_start"),
            "deadline": projected.get("deadline"),
        }, partial=True)
        proposed_start = start if start is not None else (allocation or {}).get("start")
        proposed_end = end if end is not None else (allocation or {}).get("end")
        proposed_locked = bool(locked) if locked is not None else (
            allocation or {}
        ).get("locked", False)
        temporal_change = any(
            field in changes for field in ("duration", "earliest_start", "deadline")
        )
        allocation_removed = False
        if allocation and (allocation_requested or temporal_change):
            if allocation_requested and not proposed_start:
                raise ValueError("Allocation start is required")
            try:
                _allocation_bounds(
                    projected, proposed_start, proposed_end,
                    db.get_user_preferences(),
                    [
                        event for event in db.get_all_events()
                        if event["id"] != allocation["id"]
                    ],
                    check_now=start is not None or end is not None,
                )
            except (ValueError, EventConflictError):
                if allocation["locked"] and (allocation_requested or temporal_change):
                    raise ValueError(
                        "This edit would invalidate a locked allocation"
                    ) from None
                if allocation_requested:
                    raise
                _delete_allocation(conn, task_id, "unschedule")
                allocation_removed = True
        elif allocation_requested and not allocation:
            raise ValueError("Task has no allocation")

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
        if allocation and not allocation_removed and conn.execute(
                "SELECT 1 FROM events WHERE task_id = ?", (task_id,)
            ).fetchone():
            event_values = {
                "title": projected["title"],
                "priority": projected["priority"],
                "category": projected["category"],
                "duration": projected["duration"],
                "earliest_start": projected.get("earliest_start"),
                "deadline": projected.get("deadline"),
                "preferred_time": projected.get("preferred_time"),
                "notes": projected["notes"],
            }
            if isinstance(event_values["preferred_time"], dict):
                event_values["preferred_time"] = json.dumps(event_values["preferred_time"])
            allocation_updates = ""
            if allocation_requested:
                allocation_updates = ", start_time = ?, end_time = ?, locked = ?"
            values = list(event_values.values())
            if allocation_requested:
                values.extend([
                    resolve_local_datetime(proposed_start, ambiguous="reject").replace(tzinfo=None).isoformat(),
                    resolve_local_datetime(proposed_end, ambiguous="reject").replace(tzinfo=None).isoformat(),
                    int(proposed_locked),
                ])
            values.extend([datetime.now().isoformat(timespec="microseconds"), task_id])
            conn.execute(
                    """
                    UPDATE events SET title = ?, priority = ?, category = ?,
                    duration = ?, earliest_start = ?, deadline = ?,
                    preferred_time = ?, notes = ?""" + allocation_updates + """,
                    updated_at = ?
                    WHERE task_id = ?
                    """,
                    values,
            )
        result = _task_row(conn, task_id)
        if allocation_removed:
            result["allocation_removed"] = True
        return result


def update_task(task_id, data):
    return mutate_task_and_allocation(task_id, data)


def _delete_allocation(conn, task_id, operation, record_history=True):
    row = conn.execute("SELECT * FROM events WHERE task_id = ?", (task_id,)).fetchone()
    if not row:
        return None
    if record_history:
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
        if not task["allocation"]:
            return task
        if task["allocation"]["locked"]:
            raise ValueError("Locked allocations cannot be removed")
        _delete_allocation(conn, task_id, "unschedule")
        conn.execute(
            "UPDATE tasks SET updated_at = ? WHERE id = ?",
            (datetime.now().isoformat(timespec="microseconds"), task_id),
        )
        return _task_row(conn, task_id)


def schedule_task(task_id, start, end=None, locked=False):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        task = _task_row(conn, task_id)
        if not task:
            return None
        if task["status"] != "open":
            raise ValueError("Only open tasks can be scheduled")
        if task["allocation"]:
            raise ValueError("Task already has an allocation")
        if not isinstance(start, str):
            raise ValueError("Allocation start is required")
        start_dt = resolve_local_datetime(start, ambiguous="reject")
        end_dt = (
            resolve_local_datetime(end, ambiguous="reject")
            if end is not None else
            (start_dt.astimezone(timezone.utc) + timedelta(minutes=task["duration"])).astimezone(
                resolve_local_datetime(start_dt).tzinfo
            )
        )
        events = db.get_all_events()
        start_dt, end_dt = _allocation_bounds(
            task, start_dt, end_dt, db.get_user_preferences(),
            events,
        )
        start_value, end_value = (
            start_dt.astimezone(resolve_local_datetime(start_dt).tzinfo).replace(tzinfo=None).isoformat(),
            end_dt.astimezone(resolve_local_datetime(end_dt).tzinfo).replace(tzinfo=None).isoformat(),
        )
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
        if task["status"] == status:
            return task
        if status in {"completed", "cancelled"} and task["allocation"] and task["allocation"]["locked"]:
            raise ValueError("Locked allocations must be unlocked before this action")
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
            _delete_allocation(conn, task_id, operation, record_history=False)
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
        if task["allocation"] and task["allocation"]["locked"]:
            raise ValueError("Locked allocations must be unlocked before deletion")
        _delete_allocation(conn, task_id, "delete")
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return True
