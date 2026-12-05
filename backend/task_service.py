import json
from datetime import datetime, timedelta, timezone

from database import EventConflictError, LockedEventError, db
from personalization import derive_profile, duration_recommendation, read_observations, time_comparison, utc_stamp
from project_service import earlier_deadline, get_project, project_placement, read_projects
from scheduling.availability import WeeklyAvailability
from scheduling.core import (
    accepted_interval_issue, ceil_to_interval, find_candidate_slots, overlaps_events, task_time_bounds,
    wall_datetime, within_availability,
)
from scheduling.workload import accepted_workload_issues, pad_intervals, validate_workload
from task_dependencies import DependencyState, read_dependencies, replace_dependencies
from task_recurrences import get_recurrences, later_start, pending_occurrences
from utils.datetime_utils import (
    allocation_endpoint, elapsed_minutes, local_datetime_to_utc, resolve_local_datetime, schedule_now,
)


from utils.scheduling_validation import (
    positive_integer, validate_metadata, validate_optional_timestamp, validate_preferred_time,
)


_STATUSES = {"open", "completed", "cancelled"}
MAX_WORK_BLOCKS = 12


def dependency_state(conn, now, *, edges=None, preferences=None, events=None):
    edges = read_dependencies(conn) if edges is None else edges
    return DependencyState(conn, edges, now, (preferences or db._preferences(conn)) if edges else None, events=events)


def validate_task_fields(data, partial=False):
    if not isinstance(data, dict):
        raise ValueError("Request body must be an object")
    if not partial and "title" not in data:
        raise ValueError("title is required")
    validate_metadata(data)
    if data.get("project_id") is not None and (type(data["project_id"]) is not int or data["project_id"] < 1):
        raise ValueError("Project ID must be a positive integer")
    if "is_milestone" in data and (not isinstance(data["is_milestone"], int) or data["is_milestone"] not in (0, 1)):
        raise ValueError("Milestone must be a boolean")
    normalized = dict(data)
    for field in ("duration", "remaining_minutes", "min_block_minutes"):
        if field in data and (field == "duration" or data[field] is not None):
            normalized[field] = positive_integer(data[field], field)
    if "max_blocks" in data and (type(data["max_blocks"]) is not int or not 1 <= data["max_blocks"] <= MAX_WORK_BLOCKS):
        raise ValueError(f"Maximum work blocks must be between 1 and {MAX_WORK_BLOCKS}")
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
    return normalized


def effort_remaining(task):
    return (task.get("remaining_minutes") or task["duration"]) if task.get("status", "open") == "open" else 0


def _allocation_minutes(allocation):
    return elapsed_minutes(allocation["start_time"], allocation["end_time"])


def _future_work(allocations, now):
    instant = resolve_local_datetime(now).astimezone(timezone.utc)
    return [
        row for row in allocations if row["work_outcome"] == "planned"
        and resolve_local_datetime(row["end_time"]).astimezone(timezone.utc) > instant
    ]


def _has_started(block, now):
    return resolve_local_datetime(block["start_time"]).astimezone(timezone.utc) <= now.astimezone(timezone.utc)


def _task_row(conn, task_id, now=None, dependency_problems=None, *, state=None, projects=None, calendar_policy=None):
    state = task_state(conn, task_id) if state is None else state
    task = state["task"]
    if not task:
        return None
    if task["preferred_time"]:
        task["preferred_time"] = json.loads(task["preferred_time"])
    now = now or schedule_now(preserve_instant=True)
    rows = state["allocations"]
    active_ids = {row["id"] for row in _future_work(rows, now)} if task["status"] == "open" else set()
    task["allocations"] = [
        {
            "id": row["id"], "start": row["start_time"], "end": row["end_time"],
            "locked": bool(row["locked"]), "planned_minutes": _allocation_minutes(row),
            "outcome": row["work_outcome"], "actual_minutes": row["work_actual_minutes"],
            "active": row["id"] in active_ids,
        }
        for row in rows
    ]
    task["original_duration"] = task["original_duration"] or task["duration"]
    task["remaining_minutes"] = effort_remaining(task)
    task["future_allocated_minutes"] = sum(block["planned_minutes"] for block in task["allocations"] if block["active"])
    task["unallocated_minutes"] = max(0, task["remaining_minutes"] - task["future_allocated_minutes"])
    actual = [block["actual_minutes"] for block in task["allocations"] if block["actual_minutes"] is not None]
    reports = unplanned_effort(conn, task_id)
    if reports:
        task["unplanned_effort"] = reports
        actual.extend(report["minutes"] for report in reports)
    task["recorded_actual_minutes"] = task["actual_duration"] or (sum(actual) if actual else None)
    if task["actual_duration"] is not None and task["actual_duration"] < sum(actual):
        task["actual_effort_issue"] = "The task total is lower than its dated work reports."
    task["scheduled"] = bool(active_ids)
    project_id = task["project_id"]
    project = (get_project(conn, project_id) if projects is None else projects.get(project_id)) if project_id else None
    task["effective_deadline"] = earlier_deadline(
        earlier_deadline(task["deadline"], task["occurrence_end"]), project["deadline"] if project else None,
    )
    if active_ids:
        if calendar_policy is None:
            calendar_policy = _calendar_policy(conn, now)
        availability, workload = calendar_policy
        earliest = later_start(task["earliest_start"], task["occurrence_start"])
        instant = local_datetime_to_utc(now)
        for block in task["allocations"]:
            if block["active"]:
                issue = workload.get(block["id"]) or accepted_interval_issue(
                    local_datetime_to_utc(block["start"]), local_datetime_to_utc(block["end"]),
                    earliest, task["effective_deadline"], instant, availability,
                )
                if issue:
                    task["allocation_issue"] = issue
                    break
    if task["occurrence_key"]:
        task["expired"] = task["status"] == "open" and resolve_local_datetime(task["occurrence_end"]) <= resolve_local_datetime(now)
    task["is_milestone"] = bool(task["is_milestone"])
    if prerequisites := state.get("prerequisite_ids"):
        task["prerequisite_ids"] = prerequisites
        if dependency_problems is None:
            dependency_problems = dependency_state(conn, now).project()[1]
        task["dependency_issue"] = dependency_problems.get(task_id)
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
    earliest, deadline = task_time_bounds(
        later_start(task.get("earliest_start"), task.get("occurrence_start")),
        earlier_deadline(task.get("deadline"), task.get("occurrence_end")),
    )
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
    if check_now and (preferences.get("daily_work_minutes") or preferences.get("transition_minutes")):
        validate_workload(start_utc, end_utc, preferences, events)
    return start_wall, end_wall


def task_state(conn, task_id):
    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    allocations = conn.execute(
        "SELECT * FROM events WHERE task_id = ? ORDER BY start_time, id", (task_id,)
    )
    state = {
        "task": dict(task) if task else None,
        "allocations": [dict(allocation) for allocation in allocations],
    }
    if task:
        prerequisites = [row[0] for row in conn.execute(
            "SELECT prerequisite_id FROM task_dependencies WHERE task_id = ? ORDER BY prerequisite_id", (task_id,)
        )]
        if prerequisites:
            state["prerequisite_ids"] = prerequisites
    return state


def record_task_fact(conn, task_id, operation, snapshot):
    return conn.execute(
        "INSERT INTO task_history (task_id, operation, snapshot) VALUES (?, ?, ?)",
        (task_id, operation, json.dumps(snapshot)),
    ).lastrowid


def record_task_operation(conn, operation, title, changes, fact_ids):
    changes = [change for change in changes if change["before"] != change["after"]]
    if not changes:
        return
    blocks = changes[0]["after"]["allocations"] or changes[0]["before"]["allocations"]
    conn.execute(
        "INSERT INTO event_history (event_id, operation, snapshot, operation_details) "
        "VALUES (?, ?, ?, ?)",
        (
            blocks[0]["id"] if blocks else 0,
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
    now = schedule_now(preserve_instant=True)
    dependencies = read_dependencies(conn)
    pairs = [(change["before"], change["after"]) for change in changes]
    replaced_ids = set()
    for before, after in pairs:
        if "allocations" not in before or "allocations" not in after:
            raise ValueError("This undo was recorded before work-block history was introduced")
        for state in (before, after):
            if state["task"]:
                state["task"].setdefault("project_id", None)
                state["task"].setdefault("is_milestone", 0)
                for field in ("recurrence_id", "occurrence_key", "occurrence_start", "occurrence_end"):
                    state["task"].setdefault(field, None)
        task = after["task"] or before["task"]
        if task:
            current = task_state(conn, task["id"])
        else:
            block = (after["allocations"] or before["allocations"])[0]
            row = conn.execute("SELECT * FROM events WHERE id = ?", (block["id"],)).fetchone()
            current = {"task": None, "allocations": [dict(row)] if row else []}
        if current != after:
            raise EventConflictError("The task or its blocks have changed since this operation")
        prior = {block["id"]: block for block in before["allocations"]}
        for block in after["allocations"]:
            block_id = block["id"]
            replaced_ids.add(block_id)
            target = prior.get(block_id)
            if block["locked"] and (not target or any(
                block[field] != target[field] for field in ("task_id", "start_time", "end_time")
            )):
                raise LockedEventError("Cannot undo a change to a locked allocation")

    events = [
        {"start": row["start_time"], "end": row["end_time"]}
        for row in conn.execute("SELECT id, start_time, end_time FROM events")
        if row["id"] not in replaced_ids
    ]
    for before, after in pairs:
        task = before["task"]
        if task:
            _validate_project_membership(conn, task)
            if task["status"] == "open":
                check_block_budget(task, [_allocation_minutes(block) for block in _future_work(before["allocations"], now)])
        current = {block["id"] for block in after["allocations"]}
        for block in before["allocations"]:
            if block["id"] not in current and conn.execute(
                "SELECT 1 FROM events WHERE id = ?", (block["id"],)
            ).fetchone():
                raise EventConflictError("The previous work-block ID is occupied")
            if block["type"] != "floating" or block["task_id"] != (task["id"] if task else None):
                raise ValueError("Invalid allocation identity")
            start, end = block["start_time"], block["end_time"]
            if block["work_outcome"] == "planned" and (not task or task["status"] == "open"):
                _allocation_bounds(
                    {**(task or block), "duration": _allocation_minutes(block)}, start, end,
                    None, events, check_now=False, restoring=True,
                )
            elif _allocation_minutes(block) <= 0 or overlaps_events(start, end, events):
                raise EventConflictError("The previous work block overlaps another commitment")
            events.append({"start": start, "end": end})

    for before, after in pairs:
        prior_ids = {block["id"] for block in before["allocations"]}
        conn.executemany("DELETE FROM events WHERE id = ?", [
            (block["id"],) for block in after["allocations"] if block["id"] not in prior_ids
        ])
        if before["task"]:
            _restore_row(conn, "tasks", before["task"])
        elif after["task"]:
            if any(after["task"]["id"] in ids for ids in dependencies.values()):
                raise EventConflictError("This task is a prerequisite for another task")
            conn.execute("DELETE FROM tasks WHERE id = ?", (after["task"]["id"],))
        for block in before["allocations"]:
            _restore_row(conn, "events", block)
    for before, after in pairs:
        if before["task"] and before.get("prerequisite_ids") != after.get("prerequisite_ids"):
            replace_dependencies(conn, before["task"]["id"], before.get("prerequisite_ids", []))
    conn.executemany(
        "UPDATE task_history SET undone_at = CURRENT_TIMESTAMP WHERE id = ?",
        [(fact_id,) for fact_id in fact_ids],
    )


def _restore_row(conn, table, row):
    allowed = {column["name"] for column in conn.execute(f"PRAGMA table_info({table})")}
    if "id" not in row or not row.keys() <= allowed:
        raise ValueError("The previous record has unsupported fields")
    columns = ", ".join(row)
    placeholders = ", ".join("?" for _ in row)
    assignments = ", ".join(f"{key} = excluded.{key}" for key in row if key != "id")
    conn.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({placeholders}) "
        f"ON CONFLICT(id) DO UPDATE SET {assignments}",
        tuple(row.values()),
    )


def list_tasks(status=None, *, conn=None, now=None, projects=None):
    if conn is None:
        with db.get_connection() as read_conn:
            read_conn.execute("BEGIN")
            return list_tasks(status, conn=read_conn, now=now)
    if status and status not in _STATUSES:
        raise ValueError("Invalid task status")
    where, params = (" WHERE status = ?", (status,)) if status else ("", ())
    rows = conn.execute(f"""SELECT * FROM tasks {where}
                         ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END,
                         deadline IS NULL, deadline, id""", params)
    states = {row["id"]: {"task": dict(row), "allocations": []} for row in rows}
    if not states:
        return []
    for row in conn.execute(f"""SELECT * FROM events WHERE task_id IN (SELECT id FROM tasks {where})
                               ORDER BY start_time, id""", params):
        states[row["task_id"]]["allocations"].append(dict(row))
    now = now or schedule_now(preserve_instant=True)
    edges = read_dependencies(conn)
    problems = dependency_state(conn, now, edges=edges).project()[1]
    projects = read_projects(conn) if projects is None else projects
    for task_id in edges.keys() & states.keys():
        states[task_id]["prerequisite_ids"] = edges[task_id]
    policy = _calendar_policy(conn, now)
    return [_task_row(conn, task_id, now, problems, state=state, projects=projects, calendar_policy=policy)
            for task_id, state in states.items()]


def _validate_project_membership(conn, task):
    project_id = task.get("project_id")
    if project_id is None:
        if task.get("is_milestone"):
            raise ValueError("Select a project for this milestone")
        return
    project = get_project(conn, project_id)
    if not project:
        raise ValueError("The project no longer exists")
    if project["status"] == "completed" and task.get("status", "open") == "open":
        raise ValueError("Reopen the project before adding open work")


def get_task(task_id):
    with db.get_connection() as conn:
        conn.execute("BEGIN")
        now = schedule_now(preserve_instant=True)
        task = _task_row(conn, task_id, now)
        if task and task["status"] == "open":
            profile = derive_profile(read_observations(conn), now)
            if recommendation := duration_recommendation(profile, task):
                task["recommended_duration"] = recommendation
            if task["max_blocks"] > 1 and (block := profile["typical_blocks"].get(task["category"])):
                task["recommended_block"] = block
        return task


def insert_task(conn, data, *, occurrence=None):
    now = datetime.now().isoformat(timespec="microseconds")
    preferred = data.get("preferred_time")
    if isinstance(preferred, dict):
        preferred = json.dumps(preferred)
    occurrence = occurrence or {}
    return conn.execute("""
        INSERT INTO tasks (
            title, notes, priority, category, duration, earliest_start,
            deadline, preferred_time, created_at, updated_at, original_duration,
            remaining_minutes, min_block_minutes, max_blocks, project_id, is_milestone,
            recurrence_id, occurrence_key, occurrence_start, occurrence_end
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        str(data["title"]).strip(), data.get("notes", ""), data.get("priority", "medium"), data.get("category", "Personal"),
        int(data.get("duration", 60)), data.get("earliest_start"), data.get("deadline"), preferred,
        now, now, int(data.get("duration", 60)), data.get("remaining_minutes"), data.get("min_block_minutes"),
        data.get("max_blocks", 1), data.get("project_id"), int(data.get("is_milestone", False)),
        occurrence.get("recurrence_id"), occurrence.get("occurrence_key"), occurrence.get("earliest_start"), occurrence.get("deadline"),
    )).lastrowid


def create_task(data, auto_allocate=False):
    data = validate_task_fields(data)
    if "status" in data:
        raise ValueError("Use a task lifecycle action to change status")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _validate_project_membership(conn, data)
        task_id = insert_task(conn, data)
        if "prerequisite_ids" in data:
            replace_dependencies(conn, task_id, data["prerequisite_ids"])
        snapshot = _task_row(conn, task_id)
        fact_ids = [record_task_fact(conn, task_id, "create", snapshot)]
        if auto_allocate and not snapshot.get("dependency_issue"):
            schedule_start = schedule_now(preserve_instant=True)
            earliest = snapshot["earliest_start"]
            if prerequisites := snapshot.get("prerequisite_ids"):
                finished, _ = dependency_state(conn, schedule_start).project()
                for prerequisite in prerequisites:
                    earliest = later_start(earliest, finished[prerequisite])
            earliest = wall_datetime(earliest) or wall_datetime(schedule_start)
            horizon_start = max(earliest, wall_datetime(schedule_start))
            horizon = timedelta(days=30)
            horizon_end = min(horizon_start, datetime.max - horizon) + horizon
            events, preferences = _calendar_intervals(conn), db._preferences(conn)
            candidates = find_candidate_slots(
                {**snapshot, "duration": effort_remaining(snapshot)}, pad_intervals(events, preferences["transition_minutes"]), preferences,
                earliest, snapshot["effective_deadline"],
                schedule_start, horizon_end,
            )
            for _, start, end in candidates:
                try:
                    validate_workload(resolve_local_datetime(start).astimezone(timezone.utc),
                                      resolve_local_datetime(end).astimezone(timezone.utc), preferences, events)
                except ValueError:
                    continue
                fact_ids.append(_schedule_allocation(conn, snapshot, start, end, False, schedule_start))
                break
        _record_change(
            conn, task_id, "create", {"task": None, "allocations": []}, fact_ids
        )
        return _task_row(conn, task_id)



def _normalize_task_changes(data):
    changes = validate_task_fields(data, partial=True)
    allowed = {
        "title", "notes", "priority", "category", "duration",
        "earliest_start", "deadline", "preferred_time",
        "remaining_minutes", "min_block_minutes", "max_blocks",
        "project_id", "is_milestone",
    }
    invalid = set(data) - allowed
    if invalid:
        raise ValueError(f"Unsupported task fields: {sorted(invalid)}")
    if "project_id" in changes and changes["project_id"] is None:
        changes.setdefault("is_milestone", False)
    if "title" in changes:
        changes["title"] = str(changes["title"]).strip()
    if isinstance(changes.get("preferred_time"), dict):
        changes["preferred_time"] = json.dumps(changes["preferred_time"])
    return changes


def _calendar_intervals(conn, excluding=None):
    return [dict(row) for row in conn.execute(
        """SELECT e.id, start_time AS start, end_time AS end, e.type, work_outcome, t.status AS task_status
           FROM events e LEFT JOIN tasks t ON e.task_id = t.id WHERE e.id IS NOT ?""", (excluding,)
    )]


def _calendar_policy(conn, now):
    preferences = db._preferences(conn)
    workload = accepted_workload_issues(_calendar_intervals(conn), preferences, local_datetime_to_utc(now)) if (
        preferences.get("daily_work_minutes") or preferences.get("transition_minutes")
    ) else {}
    return WeeklyAvailability(preferences), workload


def check_block_budget(task, lengths):
    remaining = effort_remaining(task)
    if len(lengths) > task.get("max_blocks", 1):
        raise ValueError("This task has reached its work-block limit")
    if task.get("max_blocks", 1) == 1 and lengths and lengths[0] != remaining:
        raise ValueError("An uninterrupted block must cover all remaining work")
    minimum = min(task.get("min_block_minutes") or 30, remaining)
    if task.get("max_blocks", 1) > 1 and any(length < minimum for length in lengths):
        raise ValueError(f"Work blocks need at least {minimum} minutes")
    if sum(lengths) > remaining:
        raise ValueError("Planned work blocks exceed the remaining effort")


def mutate_task_and_allocation(task_id, data, start=None, end=None, locked=None,
                               allocation_id=None, toggle_lock=False, expected_interval=None):
    changes = _normalize_task_changes({key: value for key, value in data.items() if key != "prerequisite_ids"})
    times_requested = start is not None or end is not None
    if locked is not None and not isinstance(locked, bool):
        raise ValueError("locked must be a boolean")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before = task_state(conn, task_id)
        current = before["task"]
        if not current:
            return None
        allocation = next((block for block in before["allocations"] if block["id"] == allocation_id), None)
        if allocation_id is not None and allocation is None:
            raise EventConflictError("Task allocation has changed")
        if expected_interval is not None and (
            not allocation or tuple(
                allocation_endpoint(allocation[field])[1] for field in ("start_time", "end_time")
            ) != expected_interval
        ):
            raise EventConflictError("Event time has changed. Refresh and try again.")
        if toggle_lock:
            if not allocation:
                raise ValueError("Select the work block to lock")
            locked = not allocation["locked"]
        if (times_requested or locked is not None) and not allocation:
            raise ValueError("Select the work block to edit")
        now = resolve_local_datetime(schedule_now(preserve_instant=True))
        if times_requested and (allocation["work_outcome"] != "planned" or _has_started(allocation, now)):
            raise ValueError("Work blocks retain their calendar times once they start")
        proposed_start = start if start is not None else (allocation or {}).get("start_time")
        proposed_end = end if end is not None else (allocation or {}).get("end_time")
        if allocation and allocation["locked"]:
            if locked is False and (changes or times_requested):
                raise LockedEventError("Unlock the allocation in a separate action")
            if times_requested and any(
                allocation_endpoint(proposed)[0].astimezone(timezone.utc)
                != allocation_endpoint(allocation[field])[0].astimezone(timezone.utc)
                for field, proposed in (("start_time", proposed_start), ("end_time", proposed_end))
            ):
                raise LockedEventError("Locked allocations cannot be moved or resized")

        projected = {**current, **changes}
        preferred = projected["preferred_time"]
        validate_task_fields({**projected, "preferred_time": json.loads(preferred) if preferred else None}, partial=True)
        if {"project_id", "is_milestone"} & changes.keys():
            _validate_project_membership(conn, projected)
        dependency_edit = "prerequisite_ids" in data and data["prerequisite_ids"] != before.get("prerequisite_ids", [])
        if dependency_edit and current["status"] != "open":
            raise ValueError("Only open tasks can change their prerequisites")
        dependencies = None
        if times_requested or dependency_edit:
            dependencies = dependency_state(conn, now)
        if dependency_edit:
            replace_dependencies(conn, task_id, data["prerequisite_ids"])
        preferences = db._preferences(conn)
        fact_ids = []
        evidence = None
        if times_requested:
            length = _allocation_minutes(allocation)
            if elapsed_minutes(proposed_start, proposed_end) != length:
                raise ValueError("Work blocks cannot be resized. Edit the task or replace the block.")
            occupied = _calendar_intervals(conn, allocation_id)
            start_wall, end_wall = _allocation_bounds(
                {**project_placement(conn, projected), "duration": length}, proposed_start, proposed_end,
                preferences, occupied, now,
            )
            if (current["max_blocks"] == 1 and not allocation["locked"] and not dependency_edit
                    and all(current[key] == value for key, value in changes.items())
                    and conn.execute("SELECT enabled FROM personalization WHERE id = 1").fetchone()[0]):
                old_start = datetime.fromisoformat(allocation["start_time"])
                if comparison := time_comparison(old_start, start_wall):
                    try:
                        if dependencies.project()[1].get(task_id):
                            raise ValueError("The old time no longer satisfies prerequisites")
                        _allocation_bounds({**project_placement(conn, current), "duration": length}, allocation["start_time"],
                                           allocation["end_time"], preferences, occupied, now)
                    except (ValueError, EventConflictError):
                        pass  # The previous time must still have been a real option.
                    else:
                        evidence = {**comparison, "at": utc_stamp(now), "category": current["category"]}
            conn.execute("UPDATE events SET start_time = ?, end_time = ?, duration = ? WHERE id = ?",
                         (start_wall.isoformat(), end_wall.isoformat(), length, allocation_id))
        if locked is not None:
            conn.execute("UPDATE events SET locked = ? WHERE id = ?", (int(locked), allocation_id))

        if {"duration", "remaining_minutes", "min_block_minutes", "max_blocks", "earliest_start", "deadline", "project_id"} & changes.keys():
            fact_ids.extend(_reconcile_future_work(conn, projected, now, preserve_id=allocation_id if times_requested else None))

        if changes:
            set_clause = ", ".join(f"{key} = ?" for key in changes)
            conn.execute(
                f"UPDATE tasks SET original_duration = COALESCE(original_duration, duration), "
                f"{set_clause}, updated_at = ? WHERE id = ?",
                (*changes.values(), datetime.now().isoformat(timespec="microseconds"), task_id),
            )
        if times_requested or locked is not None:
            conn.execute("UPDATE events SET updated_at = ? WHERE id = ?",
                         (datetime.now().isoformat(timespec="microseconds"), allocation_id))
        removed = bool(fact_ids)
        if dependencies is not None:
            dependencies.validate_changes(dependency_state(conn, now, preferences=preferences), (task_id,))
        if changes or dependency_edit or times_requested or locked is not None:
            fact = {**before, "time_choice": evidence} if evidence else before
            fact_ids.append(record_task_fact(conn, task_id, "update", fact))
            operation = "update" if locked is None or changes or times_requested else ("lock" if locked else "unlock")
            _record_change(conn, task_id, operation, before, fact_ids)
        result = _task_row(conn, task_id, now)
        if removed:
            result["allocation_removed"] = True
        return result


def _reconcile_future_work(conn, task, now, preserve_id=None):
    task_id = task["id"]
    project = get_project(conn, task.get("project_id"))
    if project:
        task = {**task, "deadline": earlier_deadline(task["deadline"], project["deadline"])}
    active = _future_work(task_state(conn, task_id)["allocations"], now)
    instant = resolve_local_datetime(now)
    protected = {block["id"] for block in active if block["locked"] or block["id"] == preserve_id
                 or _has_started(block, instant)}
    # Locks and the block explicitly moved by this edit must survive or reject the edit.
    active.sort(key=lambda block: block["id"] not in protected)
    lengths = []
    removed = []
    for block in active:
        begin, end = block["start_time"], block["end_time"]
        length = _allocation_minutes(block)
        try:
            check_block_budget(task, [*lengths, length])
            _allocation_bounds(
                {**task, "duration": length}, begin, end, None, (),
                check_now=False, restoring=True,
            )
        except ValueError:
            if block["id"] in protected:
                raise ValueError("This edit would invalidate a protected work block") from None
            removed.append(record_task_fact(conn, task_id, "unschedule", block))
            conn.execute("DELETE FROM events WHERE id = ?", (block["id"],))
        else:
            lengths.append(length)
    return removed


def update_task(task_id, data):
    return mutate_task_and_allocation(task_id, data)


def set_task_priorities(selection, priority):
    validate_metadata({"priority": priority})
    if not isinstance(selection, list) or not 1 <= len(selection) <= 100:
        raise ValueError("Select between 1 and 100 tasks.")
    versions = {}
    for item in selection:
        if not isinstance(item, dict) or item.keys() != {"id", "updated_at"} or not isinstance(item["updated_at"], str):
            raise ValueError("Select tasks from the current task list.")
        identity = positive_integer(item["id"], "task ID")
        versions[identity] = item["updated_at"]
    if len(versions) != len(selection):
        raise ValueError("Task selection contains duplicates.")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        changes, facts = [], []
        for identity, expected in versions.items():
            before = task_state(conn, identity)
            task = before["task"]
            if not task or task["status"] != "open" or task["updated_at"] != expected:
                raise EventConflictError("A selected task changed. Refresh the task list and try again.")
            if task["priority"] == priority:
                continue
            conn.execute("UPDATE tasks SET priority=?, updated_at=? WHERE id=?", (
                priority, datetime.now().isoformat(timespec="microseconds"), identity,
            ))
            facts.append(record_task_fact(conn, identity, "update", before))
            changes.append({"before": before, "after": task_state(conn, identity)})
        record_task_operation(conn, "update", "Selected task priorities", changes, facts)
        return len(changes)


def unschedule_task(task_id, allocation_id=None):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before = task_state(conn, task_id)
        if not before["task"]:
            return None
        now = resolve_local_datetime(schedule_now(preserve_instant=True))
        blocks = [block for block in before["allocations"] if (
            block["id"] == allocation_id if allocation_id is not None
            else block["work_outcome"] == "planned" and not _has_started(block, now)
        )]
        if allocation_id is not None and not blocks:
            raise EventConflictError("Task allocation has changed")
        if any(block["locked"] or block["work_outcome"] != "planned" or _has_started(block, now) for block in blocks):
            raise ValueError("Only upcoming, unlocked work blocks can be removed")
        fact_ids = []
        for block in blocks:
            fact_ids.append(record_task_fact(conn, task_id, "unschedule", block))
            conn.execute("DELETE FROM events WHERE id = ?", (block["id"],))
        if fact_ids:
            _record_change(conn, task_id, "unschedule", before, fact_ids)
        return _task_row(conn, task_id, now)


def schedule_task(task_id, start, end=None, locked=False, planned_minutes=None):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        task = _task_row(conn, task_id)
        if not task:
            return None
        if task["status"] != "open":
            raise ValueError("Only open tasks can be scheduled")
        if not isinstance(start, str):
            raise ValueError("Allocation start is required")
        if planned_minutes is not None:
            planned_minutes = positive_integer(planned_minutes, "planned_minutes")
        before = task_state(conn, task_id)
        fact_id = _schedule_allocation(conn, task, start, end, locked, planned_minutes=planned_minutes)
        _record_change(conn, task_id, "schedule", before, [fact_id])
        return _task_row(conn, task_id)


def _schedule_allocation(conn, task, start, end, locked, now=None, *, planned_minutes=None):
    now = now or schedule_now(preserve_instant=True)
    active = _future_work(task_state(conn, task["id"])["allocations"], now)
    lengths = [_allocation_minutes(block) for block in active]
    length = planned_minutes
    if end is None:
        length = length if length is not None else effort_remaining(task) - sum(lengths)
        if length <= 0:
            raise ValueError("There is no unallocated remaining work")
        start_aware, _ = allocation_endpoint(start)
        end = start_aware.astimezone(timezone.utc) + timedelta(minutes=length)
    else:
        length = length if length is not None else elapsed_minutes(start, end)
    if length <= 0:
        raise ValueError("Work blocks must have positive duration")
    check_block_budget(task, [*lengths, length])
    start_wall, end_wall = _allocation_bounds(
        {**project_placement(conn, task), "duration": length}, start, end, db._preferences(conn), _calendar_intervals(conn), now,
    )
    edges = read_dependencies(conn)
    dependencies = dependency_state(conn, now, edges=edges)
    fact_id = insert_work_block(conn, task, start_wall, end_wall, length, locked,
                                manual_split=planned_minutes is not None and task["max_blocks"] > 1)
    if task["id"] in dependencies.tasks:
        dependencies.validate_changes(dependency_state(conn, now, edges=edges), (task["id"],))
    return fact_id


def insert_work_block(conn, task, start, end, minutes, locked=False, *, manual_split=False):
    cursor = conn.execute(
        "INSERT INTO events (title, priority, type, category, start_time, end_time, locked, duration, task_id) "
        "VALUES (?, ?, 'floating', ?, ?, ?, ?, ?, ?)",
        (task["title"], task["priority"], task["category"], start.isoformat(), end.isoformat(),
         int(locked), minutes, task["id"]),
    )
    return record_task_fact(conn, task["id"], "schedule", {
        "event_id": cursor.lastrowid, "start": start.isoformat(), "end": end.isoformat(),
        **({"manual_split": True} if manual_split else {}),
    })


def report_work(task_id, block_id, data):
    if data.keys() - {"outcome", "actual_minutes", "remaining_minutes"}:
        raise ValueError("Unsupported work report fields")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before = task_state(conn, task_id)
        now = schedule_now(preserve_instant=True)
        facts = _apply_work_report(conn, before, task_id, block_id, data, now)
        if not facts:
            return None
        _record_change(conn, task_id, "report_work", before, facts)
        return _task_row(conn, task_id, now)


def _apply_work_report(conn, before, task_id, block_id, data, now):
    task = before["task"]
    block = next((block for block in before["allocations"] if block["id"] == block_id), None)
    if not task or not block:
        return []
    if resolve_local_datetime(block["start_time"]).astimezone(timezone.utc) > resolve_local_datetime(now).astimezone(timezone.utc):
        raise ValueError("Work can be reported once its block has started")
    outcome = data.get("outcome", block["work_outcome"])
    actual = data.get("actual_minutes", block["work_actual_minutes"])
    if outcome not in ("completed", "missed"):
        raise ValueError("Report the block as completed or missed")
    if block["work_outcome"] != "planned" and outcome != block["work_outcome"]:
        raise ValueError("Undo the original report before changing its outcome")
    if actual is not None:
        if outcome != "completed":
            raise ValueError("Actual effort requires completed work")
        actual = positive_integer(actual, "actual_minutes")
    if "remaining_minutes" in data and (task["status"] != "open" or outcome != "completed"):
        raise ValueError("Update remaining effort on an open task when reporting completed work")
    version = datetime.now().isoformat(timespec="microseconds")
    conn.execute("UPDATE events SET work_outcome = ?, work_actual_minutes = ?, updated_at = ? WHERE id = ?",
                 (outcome, actual, version, block_id))
    facts = []
    if "remaining_minutes" in data:
        remaining = positive_integer(data["remaining_minutes"], "remaining_minutes")
        facts.extend(_reconcile_future_work(conn, {**task, "remaining_minutes": remaining}, now))
        conn.execute("UPDATE tasks SET remaining_minutes = ?, updated_at = ? WHERE id = ?",
                     (remaining, version, task_id))
    facts.append(record_task_fact(conn, task_id, "update", {
        "event_id": block_id, "outcome": outcome, "actual_minutes": actual,
        **({"block_learning_at": utc_stamp(now), "category": task["category"]}
           if block["work_outcome"] == "planned" and actual is not None
           and conn.execute("SELECT enabled FROM personalization WHERE id = 1").fetchone()[0] else {}),
    }))
    return facts


def transition_task(task_id, status, actual_duration=None):
    if status not in {"completed", "cancelled", "open"}:
        raise ValueError("Invalid lifecycle transition")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before = task_state(conn, task_id)
        task = before["task"]
        if not task or task["status"] == status:
            return _task_row(conn, task_id)
        now = schedule_now(preserve_instant=True)
        operation, fact_id = _apply_task_transition(conn, before, task_id, status, actual_duration, now)
        _record_change(conn, task_id, operation, before, [fact_id])
        return _task_row(conn, task_id)


def _apply_task_transition(conn, before, task_id, status, actual_duration, now):
    task = before["task"]
    now = resolve_local_datetime(now).astimezone(timezone.utc)
    future = [
        block for block in before["allocations"]
        if block["work_outcome"] == "planned"
        and resolve_local_datetime(block["start_time"]).astimezone(timezone.utc) >= now
    ]
    if status in {"completed", "cancelled"} and any(block["locked"] for block in future):
        raise ValueError("Locked allocations must be unlocked before this action")
    if status == "open" and task["status"] != "completed":
        raise ValueError("Only completed tasks can be reopened")
    if status == "open":
        _validate_project_membership(conn, {**task, "status": status})
    if status != "open" and task["status"] != "open":
        raise ValueError("Only open tasks can be completed or cancelled")
    operation = "reopen" if status == "open" else (
        "complete" if status == "completed" else "cancel"
    )
    completed_at = utc_stamp(now) if status == "completed" else None
    evidence = {}
    if (completed_at and actual_duration is not None and task["original_duration"] == task["duration"]
            and conn.execute("SELECT enabled FROM personalization WHERE id = 1").fetchone()[0]):
        evidence["effort_learning_at"] = completed_at
    fact_id = record_task_fact(conn, task_id, operation, {**task, **evidence})
    if status in {"completed", "cancelled"}:
        conn.executemany("DELETE FROM events WHERE id = ?", [(block["id"],) for block in future])
    conn.execute(
        "UPDATE tasks SET status = ?, completed_at = ?, actual_duration = ?, updated_at = ? WHERE id = ?",
        (status, completed_at, actual_duration, datetime.now().isoformat(timespec="microseconds"), task_id),
    )
    return operation, fact_id


def confirm_focus_effort(conn, session, actual, remaining, complete, total, now):
    task_id, block_id = session["task_id"], session["block_id"]
    before = task_state(conn, task_id)
    task = before["task"]
    if not task or task["status"] != "open":
        raise ValueError("The task must still be open to report focus time")
    if block_id is not None:
        block = next((block for block in before["allocations"] if block["id"] == block_id), None)
        if not block or block["work_outcome"] != "planned" or block["updated_at"] != session["block_revision"]:
            raise ValueError("The work block changed. Review the focus session before reporting effort.")
        report = {"outcome": "completed", "actual_minutes": actual}
        if remaining is not None:
            report["remaining_minutes"] = remaining
        facts = _apply_work_report(conn, before, task_id, block_id, report, now)
    else:
        facts = [record_task_fact(conn, task_id, "update", {"unplanned_effort": {
            "at": utc_stamp(datetime.fromtimestamp(session["started_at"], timezone.utc)), "minutes": actual,
        }})]
        if remaining is not None:
            facts.extend(_reconcile_future_work(conn, {**task, "remaining_minutes": remaining}, now))
        conn.execute("UPDATE tasks SET remaining_minutes = ?, updated_at = ? WHERE id = ?", (
            remaining if remaining is not None else task["remaining_minutes"],
            datetime.now().isoformat(timespec="microseconds"), task_id,
        ))
    if complete:
        after_report = task_state(conn, task_id)
        dated_minutes = sum(block["work_actual_minutes"] or 0 for block in after_report["allocations"])
        dated_minutes += sum(report["minutes"] for report in unplanned_effort(conn, task_id))
        if total is not None and total < dated_minutes:
            raise ValueError("Total effort must cover all confirmed work for this task")
        _, fact_id = _apply_task_transition(conn, after_report, task_id, "completed", total, now)
        facts.append(fact_id)
    _record_change(conn, task_id, "report_work", before, facts)


def unplanned_effort(conn, task_id):
    return [json.loads(row[0]) for row in conn.execute(
        """SELECT json_extract(snapshot, '$.unplanned_effort') FROM task_history
           WHERE task_id = ? AND undone_at IS NULL
           AND json_extract(snapshot, '$.unplanned_effort') IS NOT NULL ORDER BY id""",
        (task_id,),
    )]


def correct_actual_effort(task_id, actual_duration):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before = task_state(conn, task_id)
        task = before["task"]
        if not task:
            return None
        if task["status"] != "completed":
            raise ValueError("Complete this task before correcting its total effort")
        if task["actual_duration"] != actual_duration:
            conn.execute("UPDATE tasks SET actual_duration = ?, updated_at = ? WHERE id = ?",
                         (actual_duration, datetime.now().isoformat(timespec="microseconds"), task_id))
            fact = record_task_fact(conn, task_id, "update", task)
            _record_change(conn, task_id, "update", before, [fact])
        return _task_row(conn, task_id)


def delete_task(task_id):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        task = _task_row(conn, task_id)
        if not task:
            return False
        if task["occurrence_key"]:
            raise ValueError("Cancel the occurrence to retain its history")
        if conn.execute("SELECT 1 FROM task_dependencies WHERE prerequisite_id = ?", (task_id,)).fetchone():
            raise ValueError("Remove this task from its successors’ prerequisites before deleting it")
        if any(block["locked"] for block in task["allocations"]):
            raise ValueError("Locked allocations must be unlocked before deletion")
        before = task_state(conn, task_id)
        fact_id = record_task_fact(conn, task_id, "delete", task)
        conn.execute("DELETE FROM events WHERE task_id = ?", (task_id,))
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        _record_change(conn, task_id, "delete", before, [fact_id])
        return True


def skip_occurrence(recurrence_id, key):
    if not isinstance(key, str) or not key.startswith(f"repeat:{recurrence_id}:") or len(key) > 80:
        raise ValueError("Select an occurrence from the planning review")
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT id, status FROM tasks WHERE recurrence_id = ? AND occurrence_key = ?",
                                (recurrence_id, key)).fetchone()
        if existing:
            if existing["status"] != "cancelled":
                raise EventConflictError("This occurrence already has a task. Open it to change its status.")
            return _task_row(conn, existing["id"])
        rule = next((rule for rule in get_recurrences(conn) if rule["id"] == recurrence_id), None)
        now = resolve_local_datetime(schedule_now(preserve_instant=True))
        horizon = (now + timedelta(days=30)).astimezone(timezone.utc)
        occurrence = pending_occurrences([rule], (), now, horizon).get(key) if rule else None
        if occurrence is None:
            raise EventConflictError("That recurrence window is no longer available")
        task_id = insert_task(conn, occurrence, occurrence=occurrence)
        conn.execute("UPDATE tasks SET status = 'cancelled' WHERE id = ?", (task_id,))
        task = _task_row(conn, task_id, now)
        fact_id = record_task_fact(conn, task_id, "cancel", task)
        _record_change(conn, task_id, "cancel", {"task": None, "allocations": []}, [fact_id])
        return task
