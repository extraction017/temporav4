import hashlib
import json
from datetime import datetime, timedelta

from database import db
from utils.datetime_utils import parse_datetime
from scheduling.core import find_candidate_slots, within_work_hours, overlaps_sleep


class PlanRejected(Exception):
    def __init__(self, message, rejected):
        super().__init__(message)
        self.rejected = rejected


def _read_schedule(conn):
    rows = conn.execute("SELECT * FROM events ORDER BY id").fetchall()
    events = []
    for row in rows:
        event = db._row_to_dict(row)
        event["_version"] = row["updated_at"]
        events.append(event)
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


def _preview_id(snapshot_id, moves):
    preview = json.dumps(
        {"snapshot_id": snapshot_id, "moves": _move_signature(moves)},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(preview.encode("utf-8")).hexdigest()


def _minutes(start, end):
    return max(0, int((end - start).total_seconds() / 60))


def _candidate_slots(task, schedule, preferences, horizon_end, now):
    earliest = parse_datetime(task.get("earliest_start")) or parse_datetime(task["start"]) or now
    deadline = parse_datetime(task.get("deadline")) or horizon_end
    return find_candidate_slots(
        task,
        schedule,
        preferences,
        earliest,
        min(deadline, horizon_end),
        now,
        horizon_end,
    )


def _move_reason(task, score, now):
    deadline = parse_datetime(task.get("deadline"))
    if deadline and (deadline - now).total_seconds() <= 24 * 60 * 60:
        return "Moved to protect an urgent deadline"
    if score >= 180:
        return "Placed in a protected, low-load work window"
    return "Moved to reduce conflicts and balance workload"


def _build_plan(events, preferences, horizon_days, now):
    horizon_end = now + timedelta(days=horizon_days)
    anchors = [
        event for event in events
        if (event["type"] != "floating" or event.get("locked"))
        and (parse_datetime(event["end"]) or now) >= now
    ]
    tasks = [
        event for event in events
        if event["type"] == "floating" and not event.get("locked")
    ]

    priority_grace = {"high": 48 * 60, "medium": 24 * 60, "low": 12 * 60}

    def effective_deadline(task):
        deadline = parse_datetime(task.get("deadline")) or horizon_end
        grace = priority_grace.get(task.get("priority"), 24 * 60)
        return deadline - timedelta(minutes=grace)

    tasks.sort(key=lambda task: (
        effective_deadline(task),
        parse_datetime(task.get("deadline")) or horizon_end,
        task["id"],
    ))

    planned_moves = []
    infeasible = []
    simulation = [dict(event) for event in anchors]

    for task in tasks:
        candidates = _candidate_slots(
            task, simulation, preferences, horizon_end, now
        )
        if not candidates:
            infeasible.append({
                "id": task["id"],
                "title": task["title"],
                "reason": "No available work-time slot before its deadline",
            })
            continue

        score, start, end = candidates[0]
        old_start = parse_datetime(task["start"])
        old_end = parse_datetime(task["end"])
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

    return {
        "moves": planned_moves,
        "infeasible": infeasible,
        "task_count": len(tasks),
        "horizon_days": horizon_days,
    }


def plan_tasks(horizon_days=14, now=None):
    now = now or datetime.now()
    with db.get_connection() as conn:
        conn.execute("BEGIN")
        events, preferences = _read_schedule(conn)
        result = _build_plan(events, preferences, horizon_days, now)
        snapshot_id = _plan_id(events, preferences)

    plan_id = _preview_id(snapshot_id, result["moves"])
    if result["moves"]:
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
                    json.dumps(_move_signature(result["moves"]), sort_keys=True),
                ),
            )
    result["plan_id"] = plan_id
    return result


def _validate_moves(events, preferences, moves, now):
    by_id = {event["id"]: event for event in events}
    updates = []
    rejected = []
    seen = set()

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
            old_start = parse_datetime(move["old_start"])
            old_end = parse_datetime(move["old_end"])
            start = parse_datetime(move["new_start"])
            end = parse_datetime(move["new_end"])
        except (TypeError, ValueError):
            rejected.append(event_id)
            continue
        current_start = parse_datetime(event["start"])
        current_end = parse_datetime(event["end"])
        if (
            not old_start
            or not old_end
            or not start
            or not end
            or old_start != current_start
            or old_end != current_end
            or end <= start
            or start < now
            or start == current_start and end == current_end
        ):
            rejected.append(event_id)
            continue

        duration = int(event.get("duration") or _minutes(current_start, current_end))
        deadline = parse_datetime(event.get("deadline"))
        earliest = parse_datetime(event.get("earliest_start"))
        if (
            _minutes(start, end) != duration
            or (deadline and end > deadline)
            or (earliest and start < earliest)
            or not within_work_hours(start, end, preferences)
            or overlaps_sleep(start, end, preferences)
        ):
            rejected.append(event_id)
            continue
        updates.append({
            "id": event_id,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "parsed_start": start,
            "parsed_end": end,
        })

    moving_ids = {update["id"] for update in updates}
    for update in updates:
        for event in events:
            if event["id"] in moving_ids:
                continue
            start = parse_datetime(event["start"])
            end = parse_datetime(event["end"])
            if (
                start
                and end
                and update["parsed_start"] < end
                and update["parsed_end"] > start
            ):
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


def apply_plan(plan_id, moves, now=None):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        now = now or datetime.now()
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

        expected_moves = json.loads(preview["moves_json"])
        if plan_id != _preview_id(snapshot_id, expected_moves):
            raise PlanRejected("The preview is stale; create a new preview", [
                move.get("id") for move in moves
            ])

        try:
            submitted_signature = _move_signature(moves)
        except (KeyError, TypeError):
            submitted_signature = None
        if submitted_signature != expected_moves:
            raise PlanRejected("The preview changes were modified; create a new preview", [
                move.get("id") for move in moves
            ])

        updates, rejected = _validate_moves(events, preferences, moves, now)
        if rejected:
            raise PlanRejected("The proposed schedule is no longer valid", rejected)

        snapshots = []
        for update in updates:
            row = conn.execute(
                "SELECT id, start_time, end_time FROM events WHERE id = ?",
                (update["id"],),
            ).fetchone()
            snapshots.append(dict(row))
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
        if snapshots:
            details = json.dumps({"affected_events": snapshots})
            conn.execute(
                "INSERT INTO event_history "
                "(event_id, operation, snapshot, operation_details) "
                "VALUES (?, 'optimize', ?, ?)",
                (
                    snapshots[0]["id"],
                    json.dumps({"title": "Schedule plan"}),
                    details,
                ),
            )
        conn.execute(
            "DELETE FROM planning_previews WHERE plan_id = ?",
            (plan_id,),
        )
        return len(updates)
