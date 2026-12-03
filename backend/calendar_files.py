"""Bounded iCalendar exchange for calendar commitments and work blocks."""

import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone

from icalendar import Calendar, Event
from icalendar.parser import Contentlines

from database import EventConflictError, db
from utils.datetime_utils import allocation_endpoint, resolve_local_datetime
from utils.scheduling_validation import validate_metadata


CALENDAR_FILE_LIMIT = 512 * 1024
MAX_OCCURRENCES = 256
UTC = timezone.utc


def _read_components(raw):
    # Use IANA rules for named zones. Skip uploaded VTIMEZONE components so their
    # recurrence rules are never expanded by the parser.
    stack = []
    lines = []
    for line in Contentlines.from_ical(raw.decode("utf-8-sig")):
        name, _, value = line.partition(":")
        kind = value.upper()
        if name.upper() == "BEGIN":
            stack.append(kind)
            if len(stack) > 4:
                raise ValueError("The calendar has unsupported nested components")
        if "VTIMEZONE" not in stack:
            lines.append(line)
        if name.upper() == "END":
            if not stack or stack.pop() != kind:
                raise ValueError("The calendar has unbalanced components")
    if stack:
        raise ValueError("The calendar file is incomplete")
    try:
        calendar = Calendar.from_ical("\r\n".join(lines))
    except (ValueError, KeyError, TypeError, OverflowError):
        raise ValueError("Choose a valid iCalendar file") from None
    if not isinstance(calendar, Calendar) or str(calendar.get("VERSION")) != "2.0":
        raise ValueError("Choose an iCalendar 2.0 file")
    if len(calendar.subcomponents) > MAX_OCCURRENCES:
        raise ValueError(f"Import at most {MAX_OCCURRENCES} calendar items at a time")
    return calendar


def _intervals(event):
    start = event.decoded("DTSTART")
    end = event.decoded("DTEND") if "DTEND" in event else None
    all_day = type(start) is date
    if all_day and end is None and "DURATION" not in event:
        end = start + timedelta(days=1)
    if type(start) is not type(end) or not isinstance(start, date):
        raise ValueError("An event needs a matching end date or time")
    if not all_day and any(value.tzinfo is None and "TZID" not in event[key].params
                           for key, value in (("DTSTART", start), ("DTEND", end))):
        raise ValueError("Timed events need UTC or a named timezone")

    count, every = 1, 0
    if "RRULE" in event:
        rule = event["RRULE"]
        if not isinstance(rule, dict) or set(rule) - {"FREQ", "INTERVAL", "COUNT"}:
            raise ValueError("Only counted daily and weekly recurrence is supported")
        freq, = rule.get("FREQ", [""])
        count, = rule.get("COUNT", [0])
        step, = rule.get("INTERVAL", [1])
        if freq not in {"DAILY", "WEEKLY"} or not 1 <= count <= MAX_OCCURRENCES or not 1 <= step <= 52:
            raise ValueError(f"Recurrence needs a count from 1 to {MAX_OCCURRENCES} and a supported interval")
        every = step * (7 if freq == "WEEKLY" else 1)

    def endpoint(key, value):
        if all_day:
            return allocation_endpoint(datetime.combine(value, time.min))[1].isoformat()
        tzid = event[key].params.get("TZID")
        if tzid:
            value = resolve_local_datetime(value.replace(tzinfo=None), tzid)
        return allocation_endpoint(value)[1].isoformat()

    for index in range(count):
        delta = timedelta(days=index * every)
        begin, finish = endpoint("DTSTART", start + delta), endpoint("DTEND", end + delta)
        if finish <= begin:
            raise ValueError("The event ends before or at its start")
        yield begin, finish, all_day


def parse_file(raw):
    try:
        calendar = _read_components(raw)
    except (UnicodeError, RecursionError, TypeError):
        raise ValueError("Choose a valid UTF-8 iCalendar file") from None
    results = []
    skipped = [f"{item.name} entries are unsupported" for item in calendar.subcomponents if item.name != "VEVENT"]
    exceptions = {str(event.get("UID")) for event in calendar.events if "RECURRENCE-ID" in event}
    for event in calendar.events:
        title = str(event.get("SUMMARY", "")).strip()
        uid = str(event.get("UID", "")).strip()
        notes = str(event.get("DESCRIPTION", ""))
        try:
            if not title or len(title) > 200 or not uid or len(uid) > 500:
                raise ValueError("The event needs a title and a valid identifier")
            validate_metadata({"title": title, "notes": notes})
            if uid in exceptions or any(key in event for key in ("EXDATE", "RDATE", "EXRULE", "RECURRENCE-ID")):
                raise ValueError("Recurrence exceptions are unsupported")
            if str(event.get("STATUS")) == "CANCELLED" or str(event.get("TRANSP")) == "TRANSPARENT":
                raise ValueError("Cancelled and free-time events are skipped")
            if any(isinstance(event.get(name), list) for name in ("SUMMARY", "DESCRIPTION", "UID", "DTSTART", "DTEND")):
                raise ValueError("The event contains duplicate properties")
            intervals = list(_intervals(event))
        except (ValueError, TypeError, KeyError, OverflowError) as error:
            reason = str(error) if type(error) is ValueError else "The event contains invalid dates or recurrence"
            skipped.append(f"{title[:100] or 'Untitled event'} — {reason[:150]}")
            continue
        if len(results) + len(intervals) > MAX_OCCURRENCES:
            raise ValueError(f"Import at most {MAX_OCCURRENCES} calendar occurrences at a time")
        for start, end, all_day in intervals:
            key = hashlib.sha256(f"{uid}\0{start}".encode()).hexdigest()
            results.append({
                "title": title, "notes": notes, "start": start, "end": end, "type": "event",
                "category": "Personal", "priority": "medium", "all_day": all_day, "import_key": key,
            })
    return sorted(results, key=lambda event: event["start"]), skipped


def preview_file(conn, entries, raw):
    existing = conn.execute("SELECT title, start_time, end_time, import_key FROM events").fetchall()
    keys = {row["import_key"] for row in existing if row["import_key"]}
    occupied = [(row["start_time"], row["end_time"]) for row in existing]
    same = {(row["title"], row["start_time"], row["end_time"]) for row in existing}
    ready, preview = [], []
    for entry in entries:
        start, end = entry["start"], entry["end"]
        signature = (entry["title"], start, end)
        if entry["import_key"] in keys or signature in same:
            status = "Duplicate"
        elif any(start < other_end and end > other_start for other_start, other_end in occupied):
            status = "Conflict"
        else:
            status = "Ready"
            ready.append(entry)
            keys.add(entry["import_key"])
            same.add(signature)
            occupied.append((start, end))
        preview.append({"title": entry["title"], "start": start, "end": end, "all_day": entry["all_day"], "status": status})
    digest = hashlib.sha256(raw + json.dumps(preview, sort_keys=True).encode()).hexdigest()
    return ready, preview, digest


def import_file(entries, raw, expected):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ready, preview, digest = preview_file(conn, entries, raw)
        if digest != expected:
            raise EventConflictError("The calendar or file changed. Review the import again.")
        if any(event["status"] == "Conflict" for event in preview):
            raise EventConflictError("Resolve the calendar conflicts before importing.")
        if not ready:
            raise ValueError("There are no new events to import")
        ids = [db._insert_event(conn, event) for event in ready]
        snapshots = [dict(conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()) for event_id in ids]
        db._record_batch_history(conn, "create", snapshots)
    return len(ids)


def export_file(start, end):
    if end <= start or end - start > timedelta(days=366):
        raise ValueError("Choose a date range of up to 366 days")
    calendar = Calendar()
    calendar.add("prodid", "-//Tempora//Calendar//EN")
    calendar.add("version", "2.0")
    now = datetime.now(UTC)
    with db.get_connection() as conn:
        conn.execute("BEGIN")
        rows = conn.execute(
            "SELECT * FROM events WHERE start_time < ? AND end_time > ? ORDER BY start_time, id LIMIT 4097",
            (datetime.combine(end, time.min).isoformat(), datetime.combine(start, time.min).isoformat()),
        ).fetchall()
        if len(rows) > 4096:
            raise ValueError("Too many events in this range. Choose a smaller date range.")
        for row in rows:
            event = db._project_task_metadata(conn, db._row_to_dict(row))
            block = Event()
            identity = hashlib.sha256(f'{row["created_at"]}:{row["id"]}'.encode()).hexdigest()
            block.add("uid", f"{identity}@tempora.local")
            block.add("dtstamp", now)
            block.add("summary", event["title"])
            if event["notes"]:
                block.add("description", event["notes"])
            for key, name in (("start", "dtstart"), ("end", "dtend")):
                value = date.fromisoformat(event[key][:10]) if event.get("all_day") else resolve_local_datetime(event[key]).astimezone(UTC)
                block.add(name, value)
            if event["type"] == "floating":
                block.add("categories", ["Work block"])
            calendar.add_component(block)
    return calendar.to_ical()
