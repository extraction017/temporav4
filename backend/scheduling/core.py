from datetime import datetime, time, timedelta

from utils.datetime_utils import parse_datetime, parse_time_string


def ceil_to_interval(value, interval_minutes):
    interval = max(1, int(interval_minutes))
    remainder = value.minute % interval
    if remainder == 0 and value.second == 0 and value.microsecond == 0:
        return value
    return value.replace(second=0, microsecond=0) + timedelta(
        minutes=interval - remainder
    )


def overlaps_sleep(start, end, preferences):
    sleep_start = parse_time_string(preferences.get("sleep_start", "23:00"))
    sleep_end = parse_time_string(preferences.get("sleep_end", "07:00"))
    if sleep_start == sleep_end:
        return False

    for offset in (-1, 0):
        day = start.date() + timedelta(days=offset)
        sleep_begin = datetime.combine(day, sleep_start)
        sleep_finish = datetime.combine(day, sleep_end)
        if sleep_finish <= sleep_begin:
            sleep_finish += timedelta(days=1)
        if start < sleep_finish and end > sleep_begin:
            return True
    return False


def overlaps_events(start, end, events, exclude_id=None):
    for event in events:
        if exclude_id is not None and event.get("id") == exclude_id:
            continue
        event_start = parse_datetime(event.get("start"))
        event_end = parse_datetime(event.get("end"))
        if event_start and event_end and start < event_end and end > event_start:
            return True
    return False


def within_work_hours(start, end, preferences):
    work_start = parse_time_string(preferences.get("work_start", "09:00"))
    work_end = parse_time_string(preferences.get("work_end", "18:00"))
    if work_start >= work_end:
        return False
    if start.date() != end.date():
        return False
    day_start = datetime.combine(start.date(), work_start)
    day_end = datetime.combine(start.date(), work_end)
    return start >= day_start and end <= day_end


def preferred_time_score(slot_start, preferred):
    if not isinstance(preferred, dict) or not preferred.get("enabled"):
        return 0
    try:
        preferred_start = parse_time_string(preferred["start"])
        preferred_end = parse_time_string(preferred["end"])
    except (KeyError, TypeError, ValueError):
        return 0
    slot_time = slot_start.time()
    if preferred_start <= preferred_end:
        return 30 if preferred_start <= slot_time < preferred_end else 0
    return 30 if slot_time >= preferred_start or slot_time < preferred_end else 0


def daily_load(events, day):
    total = 0
    for event in events:
        start = parse_datetime(event.get("start"))
        end = parse_datetime(event.get("end"))
        if start and end and start.date() == day:
            total += max(0, int((end - start).total_seconds() / 60))
    return total


def score_candidate(task, start, end, schedule, preferences, deadline):
    preferred = preferred_time_score(start, task.get("preferred_time"))
    slack_minutes = max(0, int((deadline - start).total_seconds() / 60))
    urgency_score = (
        140 if slack_minutes <= 4 * 60
        else 100 if slack_minutes <= 24 * 60
        else max(0, 60 - slack_minutes / (24 * 60))
    )
    priority_score = {"high": 40, "medium": 20, "low": 8}.get(
        task.get("priority"), 20
    )
    load_score = max(0, 50 - daily_load(schedule, start.date()) / 12)

    nearest_gap = None
    for event in schedule:
        event_start = parse_datetime(event.get("start"))
        event_end = parse_datetime(event.get("end"))
        if not event_start or not event_end:
            continue
        if event_end <= start:
            gap = int((start - event_end).total_seconds() / 60)
        elif event_start >= end:
            gap = int((event_start - end).total_seconds() / 60)
        else:
            continue
        nearest_gap = gap if nearest_gap is None else min(nearest_gap, gap)
    buffer_score = -20 if nearest_gap is not None and nearest_gap < 15 else (
        10 if nearest_gap is not None else 5
    )

    category_score = sum(
        4 for event in schedule
        if parse_datetime(event.get("start")) is not None
        and parse_datetime(event["start"]).date() == start.date()
        and event.get("category") == task.get("category")
    )

    stability_score = 0
    current_start = parse_datetime(task.get("start"))
    if current_start:
        stability_score = max(0, 20 - abs((start.date() - current_start.date()).days) * 5)
        if start == current_start:
            stability_score += 500

    return (
        preferred
        + urgency_score
        + priority_score
        + load_score
        + category_score
        + buffer_score
        + stability_score
    )


def find_candidate_slots(task, schedule, preferences, earliest, deadline, now,
                         horizon_end=None):
    current_start = parse_datetime(task.get("start"))
    current_end = parse_datetime(task.get("end"))
    earliest = parse_datetime(earliest) if isinstance(earliest, str) else earliest
    deadline = parse_datetime(deadline) if isinstance(deadline, str) else deadline
    now = now or datetime.now()
    earliest = earliest or current_start or now
    earliest = max(earliest, now)
    deadline = deadline or horizon_end
    if not deadline or earliest > deadline:
        return []

    duration = task.get("duration")
    try:
        duration_minutes = int(duration) if duration is not None else int(
            (current_end - current_start).total_seconds() / 60
        )
    except (TypeError, ValueError):
        return []
    if duration_minutes <= 0:
        return []
    interval = max(1, int(preferences.get("round_to_minutes", 15)))
    duration_delta = timedelta(minutes=duration_minutes)
    candidates = []

    day = earliest.date()
    while datetime.combine(day, time.min) <= deadline:
        cursor = ceil_to_interval(
            max(datetime.combine(day, parse_time_string(
                preferences.get("work_start", "09:00")
            ),), earliest),
            interval,
        )
        day_end = datetime.combine(
            day, parse_time_string(preferences.get("work_end", "18:00"))
        )
        while cursor + duration_delta <= min(day_end, deadline):
            slot_end = cursor + duration_delta
            if (
                within_work_hours(cursor, slot_end, preferences)
                and not overlaps_sleep(cursor, slot_end, preferences)
                and not overlaps_events(cursor, slot_end, schedule)
            ):
                score = score_candidate(
                    task, cursor, slot_end, schedule, preferences, deadline
                )
                candidates.append((score, cursor, slot_end))
            cursor += timedelta(minutes=interval)
        day += timedelta(days=1)

    candidates.sort(key=lambda candidate: (
        -candidate[0],
        candidate[1],
        candidate[2],
    ))
    return candidates
