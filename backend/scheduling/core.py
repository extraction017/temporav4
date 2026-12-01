from datetime import datetime, time, timedelta, timezone

from utils.datetime_utils import (
    get_schedule_timezone,
    parse_datetime,
    parse_time_string,
    resolve_local_datetime,
    schedule_now,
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
    start_aware = resolve_local_datetime(start, ambiguous="reject")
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
    day = start.date() - timedelta(days=1)
    while day <= end.date():
        sleep_begin = datetime.combine(day, sleep_start)
        sleep_finish = datetime.combine(
            day + timedelta(days=1) if sleep_end_is_next_day else day,
            sleep_end,
        )
        if sleep_finish <= sleep_begin:
            sleep_finish += timedelta(days=1)
        if start < sleep_finish and end > sleep_begin:
            return True
        day += timedelta(days=1)
    return False


def _instant(value):
    aware = resolve_local_datetime(value, ambiguous="reject")
    if aware is None:
        raise ValueError("A timestamp is required")
    return aware.astimezone(timezone.utc)


def _bound(value, *, allow_nonexistent=False):
    if isinstance(value, str):
        normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
        parsed = datetime.fromisoformat(normalized)
    else:
        parsed = value
    if parsed is None:
        return None, None
    if parsed.tzinfo is None:
        try:
            aware = resolve_local_datetime(parsed, ambiguous="reject")
        except ValueError as error:
            if allow_nonexistent and "Nonexistent local time" in str(error):
                return parsed, None
            raise
    else:
        aware = resolve_local_datetime(parsed)
    return (
        aware.astimezone(get_schedule_timezone()).replace(tzinfo=None),
        aware.astimezone(timezone.utc),
    )


def overlaps_events(start, end, events, exclude_id=None):
    start_utc = _instant(start)
    end_utc = _instant(end)
    for event in events:
        if exclude_id is not None and event.get("id") == exclude_id:
            continue
        try:
            event_start_utc = _instant(event.get("start"))
            event_end_utc = _instant(event.get("end"))
        except (TypeError, ValueError):
            return True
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
    day_start_utc = _instant(day_start)
    day_end_utc = _instant(day_end)
    for event in events:
        try:
            start_utc = _instant(event.get("start"))
            end_utc = _instant(event.get("end"))
        except (TypeError, ValueError):
            continue
        if end_utc > start_utc:
            overlap_start = max(start_utc, day_start_utc)
            overlap_end = min(end_utc, day_end_utc)
            if overlap_end > overlap_start:
                total += int((overlap_end - overlap_start).total_seconds() / 60)
    return total


def score_candidate(task, start, end, schedule, preferences, deadline):
    preferred = preferred_time_score(start, task.get("preferred_time"))
    start_utc = _instant(start)
    end_utc = _instant(end)
    slack_minutes = max(
        0, int((_instant(deadline) - start_utc).total_seconds() / 60)
    )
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
        try:
            event_start = _instant(event.get("start"))
            event_end = _instant(event.get("end"))
        except (TypeError, ValueError):
            continue
        if event_end <= start_utc:
            gap = int((start_utc - event_end).total_seconds() / 60)
        elif event_start >= end_utc:
            gap = int((event_start - end_utc).total_seconds() / 60)
        else:
            continue
        nearest_gap = gap if nearest_gap is None else min(nearest_gap, gap)
    buffer_score = -20 if nearest_gap is not None and nearest_gap < 15 else (
        10 if nearest_gap is not None else 5
    )

    category_score = 0
    for event in schedule:
        if event.get("category") != task.get("category") or not event.get("start"):
            continue
        try:
            event_day, _ = _bound(event["start"])
        except (TypeError, ValueError):
            continue
        if event_day.date() == start.date():
            category_score += 4

    stability_score = 0
    if task.get("_existing_start"):
        try:
            current_start, current_start_utc = _bound(task["_existing_start"])
        except (TypeError, ValueError):
            current_start = current_start_utc = None
    else:
        current_start = current_start_utc = None
    if current_start:
        stability_score = max(0, 20 - abs((start.date() - current_start.date()).days) * 5)
        if start_utc == current_start_utc:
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
    try:
        current_start, current_start_utc = (
            _bound(task.get("start")) if task.get("start") else (None, None)
        )
        current_end, current_end_utc = (
            _bound(task.get("end")) if task.get("end") else (None, None)
        )
        earliest, earliest_utc = _bound(earliest, allow_nonexistent=True)
        deadline, deadline_utc = _bound(deadline)
        now, now_utc = _bound(now or schedule_now())
        horizon_end, horizon_end_utc = _bound(horizon_end)
    except (TypeError, ValueError):
        return []

    earliest = earliest or current_start or now
    if earliest_utc is None:
        earliest = max(earliest, now)
    elif now_utc is not None and earliest_utc < now_utc:
        earliest = now
        earliest_utc = now_utc
    deadline = deadline or horizon_end
    deadline_utc = deadline_utc or horizon_end_utc
    if horizon_end and deadline:
        if (
            deadline_utc is not None
            and horizon_end_utc is not None
            and horizon_end_utc < deadline_utc
        ) or (
            deadline_utc is None
            and horizon_end_utc is not None
            and deadline > horizon_end
        ):
            deadline = horizon_end
            deadline_utc = horizon_end_utc
    if not deadline or (
        earliest_utc is None and earliest > deadline
    ) or (
        earliest_utc is not None
        and deadline_utc is not None
        and earliest_utc > deadline_utc
    ):
        return []

    duration = task.get("duration")
    try:
        duration_minutes = int(duration) if duration is not None else int(
            (current_end_utc - current_start_utc).total_seconds() / 60
        )
    except (TypeError, ValueError):
        return []
    if duration_minutes <= 0:
        return []
    interval = max(1, int(preferences.get("round_to_minutes", 15)))
    candidates = []

    day = earliest.date()
    while day <= deadline.date():
        work_start = datetime.combine(
            day, parse_time_string(preferences.get("work_start", "09:00"))
        )
        cursor = ceil_to_interval(max(work_start, earliest), interval)
        day_end = datetime.combine(
            day, parse_time_string(preferences.get("work_end", "18:00"))
        )
        while cursor <= day_end and cursor <= deadline:
            try:
                start_aware = resolve_local_datetime(cursor, ambiguous="reject")
                slot_end_aware = (
                    start_aware.astimezone(timezone.utc)
                    + timedelta(minutes=duration_minutes)
                ).astimezone(get_schedule_timezone())
                slot_end = slot_end_aware.replace(tzinfo=None)
                resolve_local_datetime(slot_end, ambiguous="reject")
            except ValueError:
                cursor += timedelta(minutes=interval)
                continue
            start_utc = start_aware.astimezone(timezone.utc)
            end_utc = slot_end_aware.astimezone(timezone.utc)
            if (
                earliest_utc is not None and start_utc < earliest_utc
            ) or (
                now_utc is not None and start_utc < now_utc
            ):
                cursor += timedelta(minutes=interval)
                continue
            if deadline_utc is not None and end_utc > deadline_utc:
                cursor += timedelta(minutes=interval)
                continue
            if slot_end > min(day_end, deadline):
                cursor += timedelta(minutes=interval)
                continue
            if (
                within_work_hours(cursor, slot_end, preferences)
                and not overlaps_sleep(cursor, slot_end, preferences)
                and not overlaps_events(cursor, slot_end, schedule)
            ):
                score = score_candidate(
                    task,
                    cursor,
                    slot_end,
                    schedule,
                    preferences,
                    deadline_utc or deadline,
                )
                candidates.append((score, cursor, slot_end, start_utc))
            cursor += timedelta(minutes=interval)
        day += timedelta(days=1)

    candidates.sort(key=lambda candidate: (-candidate[0], candidate[3]))
    return [(score, start, end) for score, start, end, _ in candidates]
