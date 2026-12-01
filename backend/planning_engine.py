import hashlib
import json
from datetime import datetime, time, timedelta

from database import db
from utils.datetime_utils import parse_datetime, parse_time_string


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


def _ceil_to_interval(value, interval):
    minute_offset = value.minute % interval
    has_subminute = value.second != 0 or value.microsecond != 0
    if minute_offset == 0 and not has_subminute:
        return value
    minutes_to_add = interval - minute_offset
    if minute_offset == 0:
        minutes_to_add = interval
    return value.replace(second=0, microsecond=0) + timedelta(minutes=minutes_to_add)


def _overlaps_sleep(start, end, preferences):
    sleep_start = parse_time_string(preferences["sleep_start"])
    sleep_end = parse_time_string(preferences["sleep_end"])
    if sleep_start == sleep_end:
        return False

    for day_offset in (-1, 0):
        day = start.date() + timedelta(days=day_offset)
        sleep_begin = datetime.combine(day, sleep_start)
        sleep_finish = datetime.combine(day, sleep_end)
        if sleep_finish <= sleep_begin:
            sleep_finish += timedelta(days=1)
        if start < sleep_finish and end > sleep_begin:
            return True
    return False


def _daily_load(schedule, day):
    total = 0
    for event in schedule:
        start = parse_datetime(event["start"])
        end = parse_datetime(event["end"])
        if start and end and start.date() == day:
            total += _minutes(start, end)
    return total


def _buffer_score(start, end, schedule):
    nearest_gap = None
    for event in schedule:
        event_start = parse_datetime(event["start"])
        event_end = parse_datetime(event["end"])
        if not event_start or not event_end:
            continue
        if event_end <= start:
            gap = int((start - event_end).total_seconds() / 60)
        elif event_start >= end:
            gap = int((event_start - end).total_seconds() / 60)
        else:
            continue
        nearest_gap = gap if nearest_gap is None else min(nearest_gap, gap)

    if nearest_gap is not None and nearest_gap < 15:
        return -20
    return 10 if nearest_gap is not None else 5


def _candidate_slots(task, schedule, preferences, horizon_end, now):
    current_start = parse_datetime(task["start"])
    current_end = parse_datetime(task["end"])
    earliest = parse_datetime(task.get("earliest_start")) or current_start or now
    deadline = parse_datetime(task.get("deadline")) or horizon_end
    raw_duration = task.get("duration")
    duration_minutes = int(raw_duration) if raw_duration else _minutes(current_start, current_end)
    if duration_minutes <= 0 or earliest > deadline:
        return []

    duration = timedelta(minutes=duration_minutes)
    work_start = parse_time_string(preferences["work_start"])
    work_end = parse_time_string(preferences["work_end"])
    if work_start >= work_end:
        return []
    interval = max(1, int(preferences["round_to_minutes"]))
    last_start = min(deadline, horizon_end)
    if earliest > last_start:
        return []

    candidates = []
    day = max(earliest.date(), now.date())
    while datetime.combine(day, time.min) <= last_start:
        day_start = datetime.combine(day, work_start)
        day_end = datetime.combine(day, work_end)
        cursor = _ceil_to_interval(max(day_start, earliest, now), interval)
        while cursor + duration <= min(day_end, last_start):
            slot_end = cursor + duration
            if not _overlaps_sleep(cursor, slot_end, preferences) and not any(
                (anchor_start := parse_datetime(event["start"])) is not None
                and (anchor_end := parse_datetime(event["end"])) is not None
                and cursor < anchor_end
                and slot_end > anchor_start
                for event in schedule
            ):
                preferred = task.get("preferred_time") or {}
                preferred_score = 0
                if (
                    preferred.get("enabled")
                    and preferred.get("start")
                    and preferred.get("end")
                ):
                    preferred_start = parse_time_string(preferred["start"])
                    preferred_end = parse_time_string(preferred["end"])
                    if preferred_start <= cursor.time() < preferred_end:
                        preferred_score = 30

                slack_minutes = _minutes(cursor, deadline)
                urgent = slack_minutes <= 24 * 60
                urgency_score = (
                    140 if urgent and slack_minutes <= 4 * 60
                    else 100 if urgent
                    else max(0, 60 - slack_minutes / (24 * 60))
                )
                priority_score = {
                    "high": 40,
                    "medium": 20,
                    "low": 8,
                }.get(task.get("priority"), 20)
                load_score = max(
                    0, 50 - (_daily_load(schedule, cursor.date()) / 12)
                )
                buffer_score = _buffer_score(cursor, slot_end, schedule)
                category_score = sum(
                    4
                    for event in schedule
                    if parse_datetime(event["start"])
                    and parse_datetime(event["start"]).date() == cursor.date()
                    and event.get("category") == task.get("category")
                )
                stability_score = 0
                if current_start:
                    movement_days = abs((cursor.date() - current_start.date()).days)
                    stability_score = max(0, 20 - movement_days * 5)
                    if cursor == current_start:
                        stability_score += 500

                score = (
                    preferred_score
                    + urgency_score
                    + priority_score
                    + load_score
                    + category_score
                    + buffer_score
                    + stability_score
                )
                candidates.append((score, cursor, slot_end))
            cursor += timedelta(minutes=interval)
        day += timedelta(days=1)
    return candidates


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

        score, start, end = max(candidates, key=lambda candidate: candidate[0])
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
        work_start = parse_time_string(preferences["work_start"])
        work_end = parse_time_string(preferences["work_end"])
        if (
            _minutes(start, end) != duration
            or (deadline and end > deadline)
            or (earliest and start < earliest)
            or work_start >= work_end
            or start.date() != end.date()
            or start.time() < work_start
            or end.time() > work_end
            or _overlaps_sleep(start, end, preferences)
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
