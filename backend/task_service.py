import json
from datetime import datetime, timedelta, timezone

from database import EventConflictError, LockedEventError, db
from scheduling.core import (
    ceil_to_interval, find_candidate_slots, overlaps_events, task_time_bounds, wall_datetime, within_availability,
)
from utils.datetime_utils import (
    allocation_endpoint, resolve_local_datetime, schedule_now,
)


from utils.scheduling_validation import (
    positive_integer, validate_metadata, validate_optional_timestamp, validate_preferred_time,
)


_STATUSES = {"open", "completed", "cancelled"}


def _validate_payload(data, partial=False):
    if not isinstance(data, dict):
        raise ValueError("Request body must be an object")
    if not partial and "title" not in data:
        raise ValueError("title is required")
    validate_metadata(data)
    if "duration" in data:
        positive_integer(data["duration"], "duration")
    if "preferred_time" in data:
        validate_preferred_time(data["preferred_time"])
    earliest, deadline = (
        validate_optional_timestamp(data.get(field))
        for field in ("earliest_start", "deadline")
    )
    if earliest is not None and deadline is not None:
        if deadline.astimezone(timezone.utc) <= earliest.astimezone(timezone.utc):
            raise ValueError("deadline must be after earliest_start")
    if "status" in data and data["status"] not in ("open", "completed", "cancelled"):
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


def _allocation_bounds(task, start, end, preferences, events, now=None, check_now=True,
                       *, horizon_end=None, automatic=False, restoring=False):
    if task.get("status", "open") != "open":
        raise ValueError("Only open tasks can have an allocation")
    start_aware, start_wall = allocation_endpoint(start)
    end_aware, end_wall = allocation_endpoint(end)
    start_utc = start_aware.astimezone(timezone.utc)
    end_utc = end_aware.astimezone(timezone.utc)
    if end_utc <= start_utc:
        raise ValueError("Allocation end must be after start")
    if (end_utc - start_utc).total_seconds() != 60 * int(task["duration"]):
        raise ValueError("Allocation duration must match task duration")
    if check_now:
        now_aware = resolve_local_datetime(now or schedule_now(preserve_instant=True))
        if start_utc < now_aware.astimezone(timezone.utc):
            raise ValueError("Allocation cannot start in the past")
    earliest, deadline = task_time_bounds(task.get("earliest_start"), task.get("deadline"))
    if earliest and start_utc < earliest:
        raise ValueError("Allocation starts before the earliest permissible time")
    if deadline and end_utc > deadline:
        raise ValueError("Allocation ends after the deadline")
    if horizon_end is not None and end_utc > horizon_end:
        raise ValueError("Allocation ends beyond the planning horizon")
    if automatic and ceil_to_interval(start_wall, preferences["round_to_minutes"]) != start_wall:
        raise ValueError("Allocation must start on the scheduling interval")
    if not restoring and not within_availability(start_utc, end_utc, preferences):
        raise ValueError("Allocation is outside scheduling availability")
    if overlaps_events(start_utc, end_utc, events):
        raise EventConflictError("Time slot is occupied")
    return start_wall, end_wall


def task_state(conn, task_id):
    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    allocation = conn.execute(
        "SELECT * FROM events WHERE task_id = ?", (task_id,)
    ).fetchone()
    return {
        "task": dict(task) if task else None,
        "allocation": dict(allocation) if allocation else None,
    }


def record_task_fact(conn, task_id, operation, snapshot):
    return conn.execute(
        "INSERT INTO task_history (task_id, operation, snapshot) VALUES (?, ?, ?)",
        (task_id, operation, json.dumps(snapshot)),
    ).lastrowid


def record_task_operation(conn, operation, title, changes, fact_ids):
    changes = [change for change in changes if change["before"] != change["after"]]
    if not changes:
        return
    first = changes[0]["after"]["allocation"] or changes[0]["before"]["allocation"]
    conn.execute(
        "INSERT INTO event_history (event_id, operation, snapshot, operation_details) "
        "VALUES (?, ?, ?, ?)",
        (
            first["id"] if first else 0,
            "optimize" if operation == "optimize" else "update",
            json.dumps({"title": title}),
            json.dumps({
                "task_operation": operation,
                "task_changes": changes,
                "task_fact_ids": fact_ids,
            }),
        ),
    )


def _record_change(conn, task_id, operation, before, fact_ids):
    after = task_state(conn, task_id)
    title = (after["task"] or before["task"])["title"]
    record_task_operation(conn, operation, title, [
        {"before": before, "after": after},
    ], fact_ids)


def restore_task_operation(conn, changes, fact_ids):
    pairs = [(change["before"], change["after"]) for change in changes]
    replaced_ids = set()
    for before, after in pairs:
        task = after["task"] or before["task"]
        allocation = after["allocation"] or before["allocation"]
        if task:
            current = task_state(conn, task["id"])
        else:
            row = conn.execute("SELECT * FROM events WHERE id = ?", (allocation["id"],)).fetchone()
            current = {"task": None, "allocation": dict(row) if row else None}
        if current != after:
            raise EventConflictError("The task or allocation has changed since this operation")
        current_allocation = current["allocation"]
        target = before["allocation"]
        if current_allocation:
            replaced_ids.add(current_allocation["id"])
            if current_allocation["locked"] and (
                not target or any(
                    current_allocation[field] != target[field]
                    for field in ("id", "task_id", "start_time", "end_time")
                )
            ):
                raise LockedEventError("Cannot undo a change to a locked allocation")
        if target:
            occupant = conn.execute("SELECT task_id FROM events WHERE id = ?", (target["id"],)).fetchone()
            if occupant and (
                not current_allocation or current_allocation["id"] != target["id"]
            ):
                raise EventConflictError("The previous allocation ID is occupied")
            if target["type"] != "floating" or target["task_id"] != (task["id"] if task else None):
                raise ValueError("Invalid allocation identity")

    events = [
        {"start": row["start_time"], "end": row["end_time"]}
        for row in conn.execute("SELECT id, start_time, end_time FROM events")
        if row["id"] not in replaced_ids
    ]
    for before, _ in pairs:
        allocation = before["allocation"]
        if allocation:
            task = before["task"]
            if not task and allocation["task_id"] is not None:
                raise ValueError("The previous task is missing")
            if task:
                _validate_payload({
                    **task,
                    "preferred_time": json.loads(task["preferred_time"]) if task["preferred_time"] else None,
                }, partial=True)
            _allocation_bounds(
                task or allocation, allocation["start_time"], allocation["end_time"],
                None, events, check_now=False, restoring=True,
            )
            events.append({"start": allocation["start_time"], "end": allocation["end_time"]})

    for before, after in pairs:
        if after["allocation"] and not before["allocation"]:
            conn.execute("DELETE FROM events WHERE id = ?", (after["allocation"]["id"],))
        if before["task"]:
            _restore_row(conn, "tasks", before["task"])
        elif after["task"]:
            conn.execute("DELETE FROM tasks WHERE id = ?", (after["task"]["id"],))
        if before["allocation"]:
            _restore_row(conn, "events", before["allocation"])
    conn.executemany(
        "UPDATE task_history SET undone_at = CURRENT_TIMESTAMP WHERE id = ?",
        [(fact_id,) for fact_id in fact_ids],
    )


def _restore_row(conn, table, row):
    columns = ", ".join(row)
    placeholders = ", ".join("?" for _ in row)
    assignments = ", ".join(f"{key} = excluded.{key}" for key in row if key != "id")
    conn.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({placeholders}) "
        f"ON CONFLICT(id) DO UPDATE SET {assignments}",
        tuple(row.values()),
    )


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


def create_task(data, auto_allocate=False):
    _validate_payload(data)
    if "status" in data:
        raise ValueError("Use a task lifecycle action to change status")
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
        fact_ids = [record_task_fact(conn, task_id, "create", snapshot)]
        if auto_allocate:
            schedule_start = schedule_now(preserve_instant=True)
            earliest = wall_datetime(snapshot["earliest_start"]) or wall_datetime(schedule_start)
            horizon_start = max(earliest, wall_datetime(schedule_start))
            horizon = timedelta(days=30)
            horizon_end = min(horizon_start, datetime.max - horizon) + horizon
            candidates = find_candidate_slots(
                snapshot, db.get_all_events(), db.get_user_preferences(),
                snapshot["earliest_start"], snapshot["deadline"],
                schedule_start, horizon_end,
            )
            if candidates:
                _, start, end = candidates[0]
                fact_ids.append(_schedule_allocation(conn, snapshot, start, end, False))
        _record_change(
            conn, task_id, "create", {"task": None, "allocation": None}, fact_ids
        )
        return _task_row(conn, task_id)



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


def mutate_task_and_allocation(task_id, data, start=None, end=None, locked=None,
                               allocation_id=None, toggle_lock=False, expected_interval=None):
    changes = _normalize_task_changes(data)
    times_requested = start is not None or end is not None
    if locked is not None and not isinstance(locked, bool):
        raise ValueError("locked must be a boolean")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _task_row(conn, task_id)
        if not current:
            return None
        before = task_state(conn, task_id)
        allocation = current["allocation"]
        if allocation_id is not None and (
            not allocation or allocation["id"] != allocation_id
        ):
            raise EventConflictError("Task allocation has changed")
        if expected_interval is not None and (
            not allocation or tuple(
                allocation_endpoint(allocation[field])[1] for field in ("start", "end")
            ) != expected_interval
        ):
            raise EventConflictError("Event time has changed. Refresh and try again.")
        if toggle_lock:
            locked = not allocation["locked"]
        if (times_requested or locked is not None) and not allocation:
            raise ValueError("Task has no allocation")
        projected = {**current, **changes}
        _validate_payload({**projected, "preferred_time": data.get(
            "preferred_time", current["preferred_time"]
        )}, partial=True)
        temporal_change = any(
            field in changes for field in ("duration", "earliest_start", "deadline")
        )
        allocation_removed = False
        proposed_start = start if start is not None else (allocation or {}).get("start")
        proposed_end = end if end is not None else (allocation or {}).get("end")
        if allocation and allocation["locked"]:
            if locked is False and (changes or times_requested):
                raise LockedEventError("Unlock the allocation in a separate action")
            if times_requested and any(
                allocation_endpoint(proposed)[0].astimezone(timezone.utc)
                != allocation_endpoint(allocation[field])[0].astimezone(timezone.utc)
                for field, proposed in (("start", proposed_start), ("end", proposed_end))
            ):
                raise LockedEventError("Locked allocations cannot be moved or resized")

        fact_ids = []
        if allocation and (times_requested or temporal_change):
            try:
                start_wall, end_wall = _allocation_bounds(
                    projected, proposed_start, proposed_end,
                    db.get_user_preferences(),
                    [event for event in db.get_all_events() if event["id"] != allocation["id"]],
                    check_now=times_requested,
                )
            except (ValueError, EventConflictError):
                if allocation["locked"]:
                    raise ValueError("This edit would invalidate a locked allocation") from None
                if times_requested:
                    raise
                fact_ids.append(record_task_fact(conn, task_id, "unschedule", before["allocation"]))
                conn.execute("DELETE FROM events WHERE task_id = ?", (task_id,))
                allocation_removed = True

        set_clause = ", ".join(f"{key} = ?" for key in changes)
        if set_clause:
            values = list(changes.values()) + [
                datetime.now().isoformat(timespec="microseconds"), task_id
            ]
            conn.execute(
                f"UPDATE tasks SET {set_clause}, updated_at = ? WHERE id = ?",
                values,
            )
        if allocation and not allocation_removed and (changes or times_requested or locked is not None):
            event_values = {
                field: projected[field] for field in (
                    "title", "priority", "category", "duration", "earliest_start",
                    "deadline", "preferred_time", "notes",
                ) if field in changes
            }
            if times_requested:
                event_values.update(start_time=start_wall.isoformat(), end_time=end_wall.isoformat())
            if locked is not None:
                event_values["locked"] = int(locked)
            set_event_fields = ", ".join(f"{key} = ?" for key in event_values)
            values = list(event_values.values())
            values.extend([datetime.now().isoformat(timespec="microseconds"), task_id])
            conn.execute(
                f"UPDATE events SET {set_event_fields}, updated_at = ? WHERE task_id = ?",
                values,
            )
        if changes or times_requested or locked is not None:
            fact_ids.append(record_task_fact(conn, task_id, "update", current))
            operation = "update" if locked is None or changes or times_requested else (
                "lock" if locked else "unlock"
            )
            _record_change(conn, task_id, operation, before, fact_ids)
        result = _task_row(conn, task_id)
        if allocation_removed:
            result["allocation_removed"] = True
        return result


def update_task(task_id, data):
    return mutate_task_and_allocation(task_id, data)


def unschedule_task(task_id, allocation_id=None):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        task = _task_row(conn, task_id)
        if not task:
            return None
        if allocation_id is not None and (task["allocation"] or {}).get("id") != allocation_id:
            raise EventConflictError("Task allocation has changed")
        if not task["allocation"]:
            return task
        if task["allocation"]["locked"]:
            raise ValueError("Locked allocations cannot be removed")
        before = task_state(conn, task_id)
        fact_id = record_task_fact(conn, task_id, "unschedule", before["allocation"])
        conn.execute("DELETE FROM events WHERE task_id = ?", (task_id,))
        conn.execute(
            "UPDATE tasks SET updated_at = ? WHERE id = ?",
            (datetime.now().isoformat(timespec="microseconds"), task_id),
        )
        _record_change(conn, task_id, "unschedule", before, [fact_id])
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
        before = task_state(conn, task_id)
        fact_id = _schedule_allocation(conn, task, start, end, locked)
        _record_change(conn, task_id, "schedule", before, [fact_id])
        return _task_row(conn, task_id)


def _schedule_allocation(conn, task, start, end, locked):
    start_aware, _ = allocation_endpoint(start)
    if end is None:
        end = start_aware.astimezone(timezone.utc) + timedelta(minutes=task["duration"])
    start_wall, end_wall = _allocation_bounds(
        task, start, end, db.get_user_preferences(), db.get_all_events(),
    )
    start_value, end_value = start_wall.isoformat(), end_wall.isoformat()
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
            task["notes"], task["id"],
        ),
    )
    return record_task_fact(conn, task["id"], "schedule", {
        "event_id": cursor.lastrowid, "start": start_value, "end": end_value,
    })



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
        if status != "open" and task["status"] != "open":
            raise ValueError("Only open tasks can be completed or cancelled")
        operation = "reopen" if status == "open" else (
            "complete" if status == "completed" else "cancel"
        )
        before = task_state(conn, task_id)
        fact_id = record_task_fact(conn, task_id, operation, task)
        if status in {"completed", "cancelled"}:
            conn.execute("DELETE FROM events WHERE task_id = ?", (task_id,))
        completed_at = datetime.now().isoformat(timespec="microseconds") if status == "completed" else None
        conn.execute(
            "UPDATE tasks SET status = ?, completed_at = ?, actual_duration = ?, updated_at = ? WHERE id = ?",
            (status, completed_at, actual_duration, datetime.now().isoformat(timespec="microseconds"), task_id),
        )
        _record_change(conn, task_id, operation, before, [fact_id])
        return _task_row(conn, task_id)


def delete_task(task_id):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        task = _task_row(conn, task_id)
        if not task:
            return False
        if task["allocation"] and task["allocation"]["locked"]:
            raise ValueError("Locked allocations must be unlocked before deletion")
        before = task_state(conn, task_id)
        fact_id = record_task_fact(conn, task_id, "delete", task)
        conn.execute("DELETE FROM events WHERE task_id = ?", (task_id,))
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        _record_change(conn, task_id, "delete", before, [fact_id])
        return True
