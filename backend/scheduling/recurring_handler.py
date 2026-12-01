from datetime import datetime, timedelta
from uuid import uuid4

from utils.scheduling_validation import positive_integer

from database import db
from scheduling.slot_finder import find_available_slot
from utils.datetime_utils import (
    parse_datetime,
    parse_preferred_time,
    parse_time_string,
    resolve_local_datetime,
    schedule_now,
)


def handle_recurring_event(data, new_event):
    duration_minutes = positive_integer(data.get("duration"), "duration")
    frequency = positive_integer(data.get("frequency"), "frequency")

    start_date = parse_datetime(data.get("start_date"))
    if start_date is None:
        raise ValueError("A valid recurring start date is required")

    resolve_local_datetime(start_date)
    now = schedule_now()
    if start_date < now:
        start_date = now.replace(hour=0, minute=0, second=0, microsecond=0)

    preferences = db.get_user_preferences()
    occupied = db.get_all_events()
    work_start = parse_time_string(preferences.get("work_start", "09:00"))
    work_end = parse_time_string(preferences.get("work_end", "18:00"))
    preferred_time = data.get("preferred_time") or {}
    if not isinstance(preferred_time, dict):
        raise ValueError("Preferred time must be an object")
    has_preference = preferred_time.get("enabled", False)
    if has_preference and not (
        preferred_time.get("start") and preferred_time.get("end")
    ):
        raise ValueError("A preferred time requires both start and end times")

    series_id = uuid4().hex
    duration = timedelta(minutes=duration_minutes)
    end_date = start_date + timedelta(days=30)
    current_date = start_date
    scheduled_instances = []

    while current_date <= end_date:
        slot = None
        if has_preference:
            try:
                preferred_start, preferred_end, overnight = parse_preferred_time(
                    f"{preferred_time['start']} - {preferred_time['end']}"
                )
            except ValueError as error:
                raise ValueError(f"Invalid preferred time: {error}") from error

            next_date = current_date.date() + timedelta(days=1)
            window_start = datetime.combine(current_date.date(), preferred_start)
            window_end = datetime.combine(
                next_date if overnight else current_date.date(), preferred_end
            )
            search_windows = [
                (window_start, window_end),
                (window_start - timedelta(hours=1), window_end + timedelta(hours=1)),
                (
                    datetime.combine(current_date.date(), work_start),
                    datetime.combine(current_date.date(), work_end),
                ),
                (
                    current_date.replace(hour=0, minute=0, second=0, microsecond=0),
                    current_date.replace(
                        hour=23, minute=59, second=59, microsecond=0
                    ),
                ),
            ]
        else:
            search_windows = [
                (
                    current_date.replace(hour=0, minute=0, second=0, microsecond=0),
                    current_date.replace(
                        hour=23, minute=59, second=59, microsecond=0
                    ),
                )
            ]

        for window_start, window_end in search_windows:
            slot = find_available_slot(
                window_start,
                window_end,
                duration,
                additional_events=scheduled_instances, now=max(now, start_date),
                preferences=preferences, occupied=occupied,
            )
            if slot:
                break

        if slot is None:
            return False

        scheduled_instances.append({
            "title": data["title"],
            "priority": data["priority"],
            "category": data.get("category", "Personal"),
            "type": "recurring_instance",
            "start": slot[0].isoformat(),
            "end": slot[1].isoformat(),
            "series_id": series_id,
            "duration": duration_minutes,
            "frequency": frequency,
            "preferred_time": preferred_time,
            "notes": data.get("notes", ""),
            "locked": data.get("locked", False),
        })
        if frequency > (end_date - current_date).days:
            break
        current_date += timedelta(days=frequency)

    db.create_event_batch(scheduled_instances, history_operation="create")
    new_event["series_id"] = series_id
    return True
