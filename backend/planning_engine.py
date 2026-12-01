import hashlib
import json
from datetime import datetime, timedelta, timezone

from database import EventConflictError, db
from utils.datetime_utils import (
    allocation_endpoint,
    get_schedule_timezone,
    parse_datetime,
    resolve_local_datetime,
    schedule_now,
)
from scheduling.core import find_candidate_slots
from task_service import _allocation_bounds, record_task_fact, record_task_operation, task_state


class PlanRejected(Exception):
    def __init__(self, message, rejected):
        super().__init__(message)
        self.rejected = rejected


def _read_schedule(conn):
    rows = conn.execute("""
        SELECT e.*, t.id AS linked_task_id, t.title AS task_title, t.notes AS task_notes,
               t.priority AS task_priority, t.category AS task_category, t.duration AS task_duration,
               t.earliest_start AS task_earliest_start, t.deadline AS task_deadline,
               t.preferred_time AS task_preferred_time, t.status AS task_status,
               t.updated_at AS task_version
        FROM events e LEFT JOIN tasks t ON e.task_id = t.id
        ORDER BY e.id
    """)
    events = []
    for row in rows:
        event = db._row_to_dict(row)
        if row["linked_task_id"] is not None:
            for field in ("title", "notes", "priority", "category", "duration", "earliest_start", "deadline"):
                event[field] = row[f"task_{field}"]
            preferred = row["task_preferred_time"]
            event["preferred_time"] = json.loads(preferred) if preferred else None
            event["task_status"] = row["task_status"]
            event["_task_version"] = row["task_version"]
        event["_version"] = row["updated_at"]
        events.append(event)
    tasks = conn.execute(
        "SELECT * FROM tasks WHERE status = 'open' AND id NOT IN "
        "(SELECT task_id FROM events WHERE task_id IS NOT NULL) ORDER BY id"
    ).fetchall()
    for row in tasks:
        events.append({
            "id": f"task:{row['id']}",
            "task_id": row["id"],
            "title": row["title"],
            "notes": row["notes"],
            "priority": row["priority"],
            "category": row["category"],
            "duration": row["duration"],
            "earliest_start": row["earliest_start"],
            "deadline": row["deadline"],
            "preferred_time": json.loads(row["preferred_time"]) if row["preferred_time"] else None,
            "type": "floating",
            "_unscheduled": True,
            "_version": row["updated_at"],
        })
    row = conn.execute(
        "SELECT sleep_start, sleep_end, work_start, work_end, round_to_minutes, updated_at "
        "FROM user_preferences WHERE user_id = ?",
        (1,),
    ).fetchone()
    preferences = {
        "sleep_start": row["sleep_start"],
        "sleep_end": row["sleep_end"],
        "work_start": row["work_start"],
        "work_end": row["work_end"],
        "round_to_minutes": row["round_to_minutes"],
        "_version": row["updated_at"],
    } if row else {
        "sleep_start": "23:00",
        "sleep_end": "07:00",
        "work_start": "09:00",
        "work_end": "18:00",
        "round_to_minutes": 5,
        "_version": None,
    }
    return events, preferences


def _plan_id(events, preferences):
    snapshot = json.dumps(
        {"events": events, "preferences": preferences},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(snapshot.encode("utf-8")).hexdigest()


def _move_signature(moves):
    fields = ("id", "old_start", "old_end", "new_start", "new_end")
    return [{field: move[field] for field in fields} for move in moves]


def _preview_id(snapshot_id, moves, new_allocations=None):
    preview = json.dumps(
        {
            "snapshot_id": snapshot_id,
            "moves": _move_signature(moves),
            "new_allocations": new_allocations or [],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(preview.encode("utf-8")).hexdigest()


def _minutes(start, end):
    return max(0, int((end - start).total_seconds() / 60))


def _schedule_instant(value):
    aware = resolve_local_datetime(value, ambiguous="reject")
    if aware is None:
        raise ValueError("A timestamp is required")
    return aware.astimezone(timezone.utc)


def _allocation_timestamp(value):
    aware, wall = allocation_endpoint(value)
    return aware.astimezone(timezone.utc), wall



def _candidate_slots(task, schedule, preferences, horizon_end, now):
    earliest = task.get("earliest_start") or task.get("start") or now
    deadline = task.get("deadline") or horizon_end
    return find_candidate_slots(
        task,
        schedule,
        preferences,
        earliest,
        deadline,
        now,
        horizon_end,
    )


def _move_reason(task, score, now):
    deadline = task.get("deadline")
    if deadline and (
        _schedule_instant(deadline) - _schedule_instant(now)
    ).total_seconds() <= 24 * 60 * 60:
        return "Moved to protect an urgent deadline"
    if score >= 180:
        return "Placed in a protected, low-load work window"
    return "Moved to reduce conflicts and balance workload"


def _build_plan(events, preferences, horizon_days, now):
    now_wall = (
        now.astimezone(get_schedule_timezone()).replace(tzinfo=None)
        if now.tzinfo is not None else now
    )
    horizon_end = now_wall + timedelta(days=horizon_days)
    anchors = [
        event for event in events
        if (event["type"] != "floating" or event.get("locked")
            or event.get("task_status", "open") != "open")
        and (parse_datetime(event.get("end")) or now_wall) >= now_wall
    ]
    tasks = [
        dict(event) for event in events
        if event["type"] == "floating" and not event.get("locked")
        and event.get("task_status", "open") == "open"
    ]

    priority_grace = {"high": 48 * 60, "medium": 24 * 60, "low": 12 * 60}

    def effective_deadline(task):
        deadline = parse_datetime(task.get("deadline")) or horizon_end
        grace = priority_grace.get(task.get("priority"), 24 * 60)
        return deadline - timedelta(minutes=grace)

    tasks.sort(key=lambda task: (
        effective_deadline(task),
        parse_datetime(task.get("deadline")) or horizon_end,
        str(task["id"]),
    ))

    retained = set()
    while True:
        moves, allocations, failures = _simulate_plan(
            tasks, anchors, retained, preferences, horizon_end, now
        )
        newly_retained = {
            task["id"] for task in failures
            if not task.get("_unscheduled") and _schedule_instant(task["end"]) > _schedule_instant(now)
        } - retained
        if not newly_retained:
            break
        retained.update(newly_retained)

    return {
        "moves": moves,
        "new_allocations": allocations,
        "infeasible": [{
            "id": task["id"], "title": task["title"],
            "reason": "No available work-time slot before its deadline",
        } for task in failures],
        "task_count": len(tasks),
        "horizon_days": horizon_days,
    }


def _simulate_plan(tasks, anchors, retained, preferences, horizon_end, now):
    planned_moves = []
    new_allocations = []
    infeasible = []
    simulation = [*anchors, *(task for task in tasks if task["id"] in retained)]
    for task in tasks:
        if task["id"] in retained:
            infeasible.append(task)
            continue
        task["_existing_start"] = task.get("start")
        candidates = _candidate_slots(task, simulation, preferences, horizon_end, now)
        if not candidates:
            infeasible.append(task)
            continue

        score, start, end = candidates[0]
        old_start = parse_datetime(task.get("start"))
        old_end = parse_datetime(task.get("end"))
        if task.get("_unscheduled"):
            new_allocations.append({
                "task_id": task.get("task_id", task["id"]),
                "title": task["title"],
                "new_start": start.isoformat(),
                "new_end": end.isoformat(),
                "reason": "Placed in the first feasible work window",
            })
            simulation.append({
                "id": task["id"], "title": task["title"],
                "category": task["category"], "priority": task["priority"],
                "start": start.isoformat(), "end": end.isoformat(),
            })
            continue
        if old_start != start or old_end != end:
            planned_moves.append({
                "id": task["id"],
                "title": task["title"],
                "old_start": task["start"],
                "old_end": task["end"],
                "new_start": start.isoformat(),
                "new_end": end.isoformat(),
                "reason": _move_reason(task, score, now),
            })

        simulation.append({
            "id": task["id"],
            "title": task["title"],
            "category": task["category"],
            "priority": task["priority"],
            "start": start.isoformat(),
            "end": end.isoformat(),
        })

    return planned_moves, new_allocations, infeasible


def plan_tasks(horizon_days=14, now=None):
    now = now or schedule_now(preserve_instant=True)
    with db.get_connection() as conn:
        conn.execute("BEGIN")
        events, preferences = _read_schedule(conn)
    result = _build_plan(events, preferences, horizon_days, now)
    snapshot_id = _plan_id(events, preferences)
    plan_id = _preview_id(
        snapshot_id, result["moves"], result.get("new_allocations")
    )
    if result["moves"] or result.get("new_allocations"):
        with db.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current_events, current_preferences = _read_schedule(conn)
            if _plan_id(current_events, current_preferences) == snapshot_id:
                conn.execute(
                    "DELETE FROM planning_previews WHERE snapshot_id != ?",
                    (snapshot_id,),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO planning_previews "
                    "(plan_id, snapshot_id, moves_json) VALUES (?, ?, ?)",
                    (
                        plan_id,
                        snapshot_id,
                        json.dumps({
                            "moves": _move_signature(result["moves"]),
                            "new_allocations": result.get("new_allocations", []),
                        }, sort_keys=True),
                    ),
                )
    result["plan_id"] = plan_id
    return result


def _validate_moves(events, preferences, moves, now):
    by_id = {event["id"]: event for event in events}
    updates = []
    rejected = []
    seen = set()
    now_utc = _schedule_instant(now)

    for move in moves:
        event_id = move["id"]
        if event_id in seen:
            rejected.append(event_id)
            continue
        seen.add(event_id)
        event = by_id.get(event_id)
        if not event or event["type"] != "floating" or event.get("locked"):
            rejected.append(event_id)
            continue

        try:
            old_start = _schedule_instant(move["old_start"])
            old_end = _schedule_instant(move["old_end"])
            start_utc, start = _allocation_timestamp(move["new_start"])
            end_utc, end = _allocation_timestamp(move["new_end"])
            current_start = _schedule_instant(event["start"])
            current_end = _schedule_instant(event["end"])
        except (TypeError, ValueError, EventConflictError):
            rejected.append(event_id)
            continue
        if (
            old_start != current_start
            or old_end != current_end
            or end_utc <= start_utc
            or start_utc < now_utc
            or start_utc == current_start and end_utc == current_end
        ):
            rejected.append(event_id)
            continue

        task = {**event, "duration": event.get("duration") or _minutes(current_start, current_end)}
        try:
            _allocation_bounds(task, start, end, preferences, (), now)
        except ValueError:
            rejected.append(event_id)
            continue
        updates.append({
            "id": event_id,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "parsed_start": start_utc,
            "parsed_end": end_utc,
        })

    moving_ids = {update["id"] for update in updates}
    for update in updates:
        for event in events:
            if event["id"] in moving_ids:
                continue
            if event.get("_unscheduled"):
                continue
            try:
                start = _schedule_instant(event["start"])
                end = _schedule_instant(event["end"])
            except (TypeError, ValueError):
                rejected.append(update["id"])
                break
            if update["parsed_start"] < end and update["parsed_end"] > start:
                rejected.append(update["id"])
                break

    for index, update in enumerate(updates):
        if any(
            update["parsed_start"] < other["parsed_end"]
            and update["parsed_end"] > other["parsed_start"]
            for other in updates[index + 1:]
        ):
            rejected.append(update["id"])
            rejected.extend(
                other["id"]
                for other in updates[index + 1:]
                if update["parsed_start"] < other["parsed_end"]
                and update["parsed_end"] > other["parsed_start"]
            )

    if rejected:
        return None, sorted(set(rejected))
    for update in updates:
        update.pop("parsed_start")
        update.pop("parsed_end")
    return updates, []


def apply_plan(plan_id, moves, new_allocations=None, now=None):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        now = now or schedule_now(preserve_instant=True)
        events, preferences = _read_schedule(conn)
        preview = conn.execute(
            "SELECT snapshot_id, moves_json FROM planning_previews WHERE plan_id = ?",
            (plan_id,),
        ).fetchone()
        snapshot_id = _plan_id(events, preferences)
        if not preview or preview["snapshot_id"] != snapshot_id:
            raise PlanRejected("The preview is stale; create a new preview", [
                move.get("id") for move in moves
            ])

        stored = json.loads(preview["moves_json"])
        if isinstance(stored, list):
            expected_moves = stored
            expected_allocations = []
        else:
            expected_moves = stored["moves"]
            expected_allocations = stored.get("new_allocations", [])
        if plan_id != _preview_id(snapshot_id, expected_moves, expected_allocations):
            raise PlanRejected("The preview is stale; create a new preview", [
                move.get("id") for move in moves
            ])

        try:
            submitted_signature = _move_signature(moves)
        except (KeyError, TypeError):
            submitted_signature = None
        submitted_allocations = new_allocations or []
        if submitted_signature != expected_moves or submitted_allocations != expected_allocations:
            raise PlanRejected("The preview changes were modified; create a new preview", [
                move.get("id") for move in moves
            ])

        updates, rejected = _validate_moves(events, preferences, moves, now)
        if rejected:
            raise PlanRejected("The proposed schedule is no longer valid", rejected)

        moving_ids = {update["id"] for update in updates}
        static_events = [
            event for event in events
            if event["id"] not in moving_ids and not event.get("_unscheduled")
        ]
        validated_allocations = []
        for allocation in expected_allocations:
            task = conn.execute(
                "SELECT * FROM tasks WHERE id = ? AND status = 'open'",
                (allocation.get("task_id"),),
            ).fetchone()
            if not task or conn.execute(
                "SELECT 1 FROM events WHERE task_id = ?", (allocation.get("task_id"),)
            ).fetchone():
                raise PlanRejected("A proposed task allocation is no longer valid", [
                    allocation.get("task_id")
                ])
            try:
                task_data = dict(task)
                start = _allocation_timestamp(allocation["new_start"])
                end = _allocation_timestamp(allocation["new_end"])
                _allocation_bounds(
                    task_data, start[1], end[1], preferences, static_events, now
                )
            except (TypeError, ValueError, EventConflictError):
                raise PlanRejected("A proposed task allocation is invalid", [
                    allocation.get("task_id")
                ]) from None
            validated_allocations.append((allocation, task, start, end))
            static_events.append({
                "id": f"task:{allocation['task_id']}",
                "start": start[1].isoformat(),
                "end": end[1].isoformat(),
            })

        final_intervals = [
            (update["id"], _schedule_instant(update["start"]), _schedule_instant(update["end"]))
            for update in updates
        ] + [
            (f"task:{allocation['task_id']}", start[0], end[0])
            for allocation, _, start, end in validated_allocations
        ]
        for index, (_, start, end) in enumerate(final_intervals):
            if any(
                start < other_end and end > other_start
                for _, other_start, other_end in final_intervals[index + 1:]
            ):
                raise PlanRejected("The proposed final schedule contains a conflict", [
                    item[0] for item in final_intervals
                ])

        changes = []
        fact_ids = []
        for update in updates:
            row = dict(conn.execute(
                "SELECT * FROM events WHERE id = ?", (update["id"],)
            ).fetchone())
            task_id = row["task_id"]
            before = task_state(conn, task_id) if task_id is not None else {
                "task": None, "allocation": row,
            }
            if task_id is not None:
                if not before["task"] or before["task"]["status"] != "open":
                    raise PlanRejected("A task is no longer open", [update["id"]])
                fact_ids.append(record_task_fact(conn, task_id, "update", before))
            cursor = conn.execute(
                "UPDATE events SET start_time = ?, end_time = ?, "
                "updated_at = ? "
                "WHERE id = ? AND type = 'floating' AND locked = 0",
                (
                    update["start"],
                    update["end"],
                    datetime.now().isoformat(timespec="microseconds"),
                    update["id"],
                ),
            )
            if cursor.rowcount != 1:
                raise RuntimeError(
                    f"Schedule update lost its target event {update['id']}"
                )
            updated = conn.execute(
                "SELECT * FROM events WHERE id = ?", (update["id"],)
            ).fetchone()
            changes.append({
                "before": before,
                "after": {"task": before["task"], "allocation": dict(updated)},
            })

        for allocation, task, start, end in validated_allocations:
            before = task_state(conn, task["id"])
            cursor = conn.execute(
                """
                INSERT INTO events (
                    title, priority, type, category, start_time, end_time,
                    duration, earliest_start, deadline, preferred_time, notes, task_id
                ) VALUES (?, ?, 'floating', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task["title"], task["priority"], task["category"],
                    start[1].isoformat(), end[1].isoformat(), task["duration"],
                    task["earliest_start"], task["deadline"], task["preferred_time"],
                    task["notes"], task["id"],
                ),
            )
            fact_ids.append(record_task_fact(conn, task["id"], "schedule", {
                "event_id": cursor.lastrowid,
                "start": start[1].isoformat(),
                "end": end[1].isoformat(),
            }))
            changes.append({"before": before, "after": task_state(conn, task["id"])})

        record_task_operation(conn, "optimize", "Schedule plan", changes, fact_ids)
        conn.execute(
            "DELETE FROM planning_previews WHERE plan_id = ?",
            (plan_id,),
        )
        return len(updates) + len(expected_allocations)
