from datetime import datetime, time, timedelta, timezone

from utils.datetime_utils import (
    get_schedule_timezone,
    parse_datetime,
    parse_time_string,
    resolve_local_datetime,
)


def wall_datetime(value):
    if isinstance(value, str):
        value = parse_datetime(value)
    if value is None:
        return None
    if getattr(value, "tzinfo", None) is not None:
        value = value.astimezone(get_schedule_timezone()).replace(tzinfo=None)
    return value


def add_elapsed_minutes(start, duration_minutes):
    start_aware = resolve_local_datetime(wall_datetime(start), ambiguous="reject")
    if start_aware is None:
        return None
    return (start_aware.astimezone(timezone.utc) + timedelta(minutes=duration_minutes)).astimezone(
        get_schedule_timezone()
    )


def to_serializable_wall(value):
    value = wall_datetime(value)
    return value.isoformat() if value is not None else None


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
    sleep_end_is_next_day = sleep_end <= sleep_start
    current = start
    while current < end:
        day = current.date()
        sleep_begin = datetime.combine(day, sleep_start)
        sleep_finish = datetime.combine(
            day + timedelta(days=1) if sleep_end_is_next_day else day,
            sleep_end,
        )
        if sleep_finish <= sleep_begin:
            sleep_finish += timedelta(days=1)
        if current < sleep_finish and end > sleep_begin:
            return True
        current = datetime.combine(day + timedelta(days=1), time.min)
    return False


def overlaps_events(start, end, events, exclude_id=None):
    start_utc = resolve_local_datetime(wall_datetime(start), ambiguous="earlier").astimezone(timezone.utc)
    end_utc = resolve_local_datetime(wall_datetime(end), ambiguous="earlier").astimezone(timezone.utc)
    for event in events:
        if exclude_id is not None and event.get("id") == exclude_id:
            continue
        event_start = parse_datetime(event.get("start"))
        event_end = parse_datetime(event.get("end"))
        if event_start and event_end:
            event_start_utc = resolve_local_datetime(wall_datetime(event_start), ambiguous="earlier").astimezone(timezone.utc)
            event_end_utc = resolve_local_datetime(wall_datetime(event_end), ambiguous="earlier").astimezone(timezone.utc)
            if start_utc < event_end_utc and end_utc > event_start_utc:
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
    day_start = datetime.combine(day, time.min)
    day_end = datetime.combine(day + timedelta(days=1), time.min)
    day_start_utc = resolve_local_datetime(day_start).astimezone(timezone.utc)
    day_end_utc = resolve_local_datetime(day_end).astimezone(timezone.utc)
    for event in events:
        start = parse_datetime(event.get("start"))
        end = parse_datetime(event.get("end"))
        if start and end:
            start_utc = resolve_local_datetime(start).astimezone(timezone.utc)
            end_utc = resolve_local_datetime(end).astimezone(timezone.utc)
            overlap_start = max(start_utc, day_start_utc)
            overlap_end = min(end_utc, day_end_utc)
            if overlap_end > overlap_start:
                total += int((overlap_end - overlap_start).total_seconds() / 60)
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
    current_start = parse_datetime(task.get("_existing_start")) if task.get("_existing_start") else None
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
    now = wall_datetime(now or datetime.now())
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
        while True:
            try:
                cursor = resolve_local_datetime(
                    cursor, ambiguous="earlier"
                ).replace(tzinfo=None)
                slot_end_aware = add_elapsed_minutes(cursor, duration_minutes)
                slot_end = slot_end_aware.replace(tzinfo=None)
            except ValueError:
                next_candidate = resolve_local_datetime(
                    wall_datetime(cursor) + timedelta(minutes=interval),
                    ambiguous="earlier",
                )
                if next_candidate is None:
                    break
                cursor = next_candidate.replace(tzinfo=None)
                continue
            if wall_datetime(slot_end) > min(day_end, deadline):
                break
            if (
                within_work_hours(cursor, slot_end, preferences)
                and not overlaps_sleep(cursor, slot_end, preferences)
                and not overlaps_events(cursor, slot_end, schedule)
            ):
                score = score_candidate(
                    task, cursor, slot_end, schedule, preferences, deadline
                )
                candidates.append((score, cursor, slot_end))
            next_cursor = add_elapsed_minutes(cursor, interval)
            if next_cursor is None:
                break
            cursor = next_cursor.replace(tzinfo=None)
        day += timedelta(days=1)

    candidates.sort(key=lambda candidate: (
        -candidate[0],
        candidate[1],
        candidate[2],
    ))
    return candidates
