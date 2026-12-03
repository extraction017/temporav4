import json
from datetime import date, datetime, time, timedelta

from utils.datetime_utils import get_schedule_timezone, local_datetime_to_utc
from utils.scheduling_validation import positive_integer, validate_metadata


def get_recurrences(conn):
    return [{**json.loads(row["settings"]), "id": row["id"]}
            for row in conn.execute("SELECT id, settings FROM task_recurrences ORDER BY id")]


def recurrence_context(conn, now):
    rules = get_recurrences(conn)
    if not rules:
        return None
    local_now = local_datetime_to_utc(now).astimezone(get_schedule_timezone()).replace(tzinfo=None)
    keys = [row["occurrence_key"] for row in conn.execute("""
        SELECT occurrence_key FROM tasks WHERE recurrence_id IS NOT NULL AND occurrence_end > ? ORDER BY occurrence_key
    """, (local_now.isoformat(),))]
    return {"rules": rules, "keys": keys}


def later_start(explicit_start, occurrence_start):
    if explicit_start and occurrence_start:
        return max(explicit_start, occurrence_start, key=local_datetime_to_utc)
    return explicit_start or occurrence_start


def normalize_recurrence(data):
    defaults = {"title": "", "start_date": "", "frequency": "weekly", "interval": 1,
                "weekdays": [], "sessions": 1, "enabled": True, "duration": 60,
                "category": "Work", "priority": "medium", "max_blocks": 1, "min_block_minutes": 30}
    if data.keys() - defaults.keys():
        raise ValueError("Unsupported recurrence fields")
    settings = {**defaults, **data}
    validate_metadata(settings)
    try:
        start = date.fromisoformat(settings["start_date"])
    except (ValueError, TypeError):
        raise ValueError("Choose a start date for the recurrence") from None
    if not 2 <= start.year <= 9998:
        raise ValueError("Choose a recurrence date between years 2 and 9998")
    settings["start_date"] = start.isoformat()
    settings["title"] = settings["title"].strip()
    if type(settings["enabled"]) is not bool or settings["frequency"] not in ("daily", "weekly", "monthly"):
        raise ValueError("Choose a supported frequency and whether the recurrence is active")
    for key, maximum in (("interval", 52), ("sessions", 7), ("max_blocks", 12),
                         ("duration", 31 * 24 * 60), ("min_block_minutes", 31 * 24 * 60)):
        settings[key] = positive_integer(settings[key], key, maximum)
    weekdays = settings["weekdays"]
    if (not isinstance(weekdays, list) or any(type(day) is not int or not 0 <= day <= 6 for day in weekdays)
            or len(weekdays) != len(set(weekdays))):
        raise ValueError("Choose distinct weekdays")
    if settings["frequency"] != "weekly" and (weekdays or settings["sessions"] != 1):
        raise ValueError("Weekdays and multiple sessions apply to weekly recurrence")
    if weekdays and settings["sessions"] != 1:
        raise ValueError("Choose weekly sessions or select weekdays")
    settings["weekdays"] = sorted(weekdays)
    return settings


def save_recurrence(conn, data, recurrence_id=None):
    row = conn.execute("SELECT settings FROM task_recurrences WHERE id = ?", (recurrence_id,)).fetchone()
    if recurrence_id is not None and row is None:
        return None
    before = json.loads(row["settings"]) if row else None
    settings = normalize_recurrence({**(before or {}), **data})
    start = date.fromisoformat(settings["start_date"])
    if before and any(before[field] != settings[field] for field in ("start_date", "frequency", "interval", "sessions", "weekdays")):
        latest_end = conn.execute("SELECT MAX(occurrence_end) FROM tasks WHERE recurrence_id = ?", (recurrence_id,)).fetchone()[0]
        if latest_end and start < datetime.fromisoformat(latest_end).date():
            raise ValueError(f"Set a start date on or after {latest_end[:10]} to change the pattern")

    if before != settings:
        payload = json.dumps(settings, sort_keys=True)
        if recurrence_id is None:
            recurrence_id = conn.execute("INSERT INTO task_recurrences (settings) VALUES (?)", (payload,)).lastrowid
        else:
            conn.execute("UPDATE task_recurrences SET settings = ? WHERE id = ?", (payload, recurrence_id))
        details = {"recurrence_change": {"id": recurrence_id, "before": before, "after": settings}}
        conn.execute("INSERT INTO event_history (event_id, operation, snapshot, operation_details) VALUES (0, 'update', ?, ?)",
                     (json.dumps({"title": settings["title"]}), json.dumps(details)))
    return {**settings, "id": recurrence_id}


def restore_recurrence(conn, change):
    recurrence_id = change["id"]
    row = conn.execute("SELECT settings FROM task_recurrences WHERE id = ?", (recurrence_id,)).fetchone()
    if row is None or json.loads(row["settings"]) != change["after"]:
        raise ValueError("The recurrence has changed since this operation")
    if change["before"] is None:
        if conn.execute("SELECT 1 FROM tasks WHERE recurrence_id = ?", (recurrence_id,)).fetchone():
            raise ValueError("The recurrence has recorded occurrences")
        conn.execute("DELETE FROM task_recurrences WHERE id = ?", (recurrence_id,))
    else:
        conn.execute("UPDATE task_recurrences SET settings = ? WHERE id = ?",
                     (json.dumps(change["before"], sort_keys=True), recurrence_id))


def _periods(rule, first_day, last_day):
    start = date.fromisoformat(rule["start_date"])
    lower = max(start, first_day)
    step = rule["interval"]
    day = timedelta(days=1)
    if rule["frequency"] == "daily":
        cursor = lower + ((-(lower - start).days) % step) * day
        while cursor <= last_day:
            yield cursor, cursor + day, 1
            cursor += step * day
    elif rule["frequency"] == "weekly":
        cursor = lower - lower.weekday() * day
        first_week = start - start.weekday() * day
        while cursor <= last_day:
            if ((cursor - first_week).days // 7) % step == 0:
                if rule["weekdays"]:
                    for weekday in rule["weekdays"]:
                        current = cursor + weekday * day
                        if current >= start:
                            yield current, current + day, 1
                else:
                    yield max(start, cursor), cursor + 7 * day, rule["sessions"]
            cursor += 7 * day
    else:
        cursor = lower.replace(day=1)
        while cursor <= last_day:
            offset = (cursor.year - start.year) * 12 + cursor.month - start.month
            month_after = (cursor.replace(day=28) + 4 * day).replace(day=1)
            if offset % step == 0:
                yield max(start, cursor), month_after, 1
            cursor = month_after


def pending_occurrences(rules, existing_keys, now, horizon_end):
    zone = get_schedule_timezone()
    local_now = local_datetime_to_utc(now).astimezone(zone)
    last_day = horizon_end.astimezone(zone).date()
    result = {}
    for rule in rules:
        if not rule["enabled"]:
            continue
        for start_day, end_day, count in _periods(rule, local_now.date(), last_day):
            first = datetime.combine(start_day, time.min)
            end = datetime.combine(end_day, time.min)
            if local_datetime_to_utc(first) >= horizon_end or local_datetime_to_utc(end) <= local_now:
                continue
            for session in range(1, count + 1):
                key = f"repeat:{rule['id']}:{start_day.isoformat()}:{session}"
                if key in existing_keys:
                    continue
                task = {field: rule[field] for field in ("title", "category", "priority", "duration", "max_blocks", "min_block_minutes")}
                task.update(id=key, task_id=None, type="floating", _unscheduled=True,
                            recurrence_id=rule["id"], occurrence_key=key, earliest_start=first.isoformat(),
                            deadline=end.isoformat())
                result[key] = task
    return result
