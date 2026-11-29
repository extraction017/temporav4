from datetime import datetime, timedelta

from database import db
from utils.datetime_utils import parse_datetime, parse_time_string


def _minutes(start, end):
    return max(0, int((end - start).total_seconds() / 60))


def _within_sleep(start, end, preferences):
    sleep_start = parse_time_string(preferences["sleep_start"])
    sleep_end = parse_time_string(preferences["sleep_end"])

    def in_sleep(value):
        value_time = value.time()
        if sleep_start > sleep_end:
            return value_time >= sleep_start or value_time < sleep_end
        return sleep_start <= value_time < sleep_end

    return in_sleep(start) or in_sleep(end)


def _daily_load(schedule, day):
    total = 0
    for event in schedule:
        start = parse_datetime(event["start"])
        end = parse_datetime(event["end"])
        if start and start.date() == day:
            total += _minutes(start, end)
    return total


def _buffer_score(cursor, slot_end, schedule):
    nearest_gap = None
    for event in schedule:
        start = parse_datetime(event["start"])
        end = parse_datetime(event["end"])
        if not start or not end:
            continue
        if end <= cursor:
            nearest_gap = min(nearest_gap if nearest_gap is not None else 24 * 60,
                              int((cursor - end).total_seconds() / 60))
        elif start >= slot_end:
            nearest_gap = min(nearest_gap if nearest_gap is not None else 24 * 60,
                              int((start - slot_end).total_seconds() / 60))
    if nearest_gap is not None and nearest_gap < 15:
        return -20
    if nearest_gap is not None and nearest_gap >= 15:
        return 10
    return 5


def _candidate_slots(task, anchor_events, preferences, horizon_end):
    earliest = parse_datetime(task["earliest_start"]) or parse_datetime(task["start"])
    deadline = parse_datetime(task["deadline"])
    duration = timedelta(minutes=int(task.get("duration") or _minutes(
        parse_datetime(task["start"]), parse_datetime(task["end"])
    )))

    if earliest is None:
        earliest = datetime.now()
    if deadline is None:
        deadline = horizon_end

    work_start = parse_time_string(preferences["work_start"])
    work_end = parse_time_string(preferences["work_end"])
    interval = max(15, int(preferences["round_to_minutes"]))
    now = datetime.now()
    earliest = max(earliest, now)

    cursor = earliest.replace(second=0, microsecond=0)
    cursor -= timedelta(minutes=cursor.minute % interval)
    candidates = []

    while cursor + duration <= deadline and cursor <= horizon_end:
        slot_end = cursor + duration
        in_work = work_start <= cursor.time() < work_end
        if not in_work or _within_sleep(cursor, slot_end, preferences):
            cursor += timedelta(minutes=interval)
            continue

        conflict = False
        for anchor in anchor_events:
            anchor_start = parse_datetime(anchor["start"])
            anchor_end = parse_datetime(anchor["end"])
            if anchor_start and anchor_end and cursor < anchor_end and slot_end > anchor_start:
                conflict = True
                break
        if conflict:
            cursor += timedelta(minutes=interval)
            continue

        preferred = task.get("preferred_time") or {}
        preferred_score = 0
        if preferred.get("enabled") and preferred.get("start") and preferred.get("end"):
            pref_start = parse_time_string(preferred["start"])
            pref_end = parse_time_string(preferred["end"])
            if pref_start <= cursor.time() < pref_end:
                preferred_score = 30

        slack_minutes = max(0, _minutes(cursor, deadline))
        urgent = slack_minutes <= 24 * 60
        urgency_score = 140 if urgent and slack_minutes <= 4 * 60 else (
            100 if urgent else max(0, 60 - slack_minutes / (24 * 60))
        )
        priority_score = {"high": 40, "medium": 20, "low": 8}.get(task.get("priority"), 20)
        load_score = max(0, 50 - (_daily_load(anchor_events, cursor.date()) / 12))
        buffer_score = _buffer_score(cursor, slot_end, anchor_events)
        category_score = 0
        for anchor in anchor_events:
            anchor_start = parse_datetime(anchor["start"])
            if anchor_start and anchor_start.date() == cursor.date() and anchor.get("category") == task.get("category"):
                category_score += 4

        stability_score = 0
        current_start = parse_datetime(task["start"])
        if current_start:
            movement_days = abs((cursor.date() - current_start.date()).days)
            stability_score = max(0, 20 - movement_days * 5)
            if cursor == current_start:
                stability_score += 500

        score = preferred_score + urgency_score + priority_score + load_score + category_score + buffer_score + stability_score
        candidates.append((score, cursor, slot_end))
        cursor += timedelta(minutes=interval)

    return candidates


def plan_tasks(horizon_days=14):
    preferences = db.get_user_preferences()
    now = datetime.now()
    horizon_end = now + timedelta(days=horizon_days)
    events = db.get_all_events()

    anchors = [
        event for event in events
        if event["type"] != "floating" and parse_datetime(event["end"]) >= now
    ]
    tasks = [
        event for event in events
        if event["type"] == "floating"
        and (parse_datetime(event["deadline"]) or parse_datetime(event["end"])) >= now
    ]

    priority_grace = {"high": 48 * 60, "medium": 24 * 60, "low": 12 * 60}

    def effective_deadline(task):
        deadline = parse_datetime(task["deadline"]) or horizon_end
        grace = priority_grace.get(task.get("priority"), 24 * 60)
        return deadline - timedelta(minutes=grace)

    tasks.sort(key=lambda task: (
        effective_deadline(task),
        parse_datetime(task["deadline"]) or horizon_end,
    ))

    planned_moves = []
    infeasible = []
    simulation = [dict(event) for event in anchors]

    for task in tasks:
        candidates = _candidate_slots(task, simulation, preferences, horizon_end)
        if not candidates:
            infeasible.append({
                "id": task["id"],
                "title": task["title"],
                "reason": "No available work-time slot before its deadline",
            })
            continue

        score, start, end = max(candidates, key=lambda candidate: candidate[0])
        old_start = parse_datetime(task["start"])
        if old_start != start:
            planned_moves.append({
                "id": task["id"],
                "title": task["title"],
                "old_start": task["start"],
                "old_end": task["end"],
                "new_start": start.isoformat(),
                "new_end": end.isoformat(),
                "reason": _move_reason(task, score),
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


def _move_reason(task, score):
    deadline = parse_datetime(task["deadline"])
    if deadline:
        hours = max(0, int((deadline - datetime.now()).total_seconds() / 3600))
        if hours <= 24:
            return "Moved to protect an urgent deadline"
    if score >= 180:
        return "Placed in a protected, low-load work window"
    return "Moved to reduce conflicts and balance workload"
