from datetime import datetime, timedelta
from utils.datetime_utils import parse_datetime, parse_time_string
from database import db


def handle_floating_event(data, new_event):
    """Schedule a flexible task deterministically inside work hours."""
    duration_minutes = int(data["duration"])
    if duration_minutes <= 0:
        return False
    
    duration = timedelta(minutes=duration_minutes)
    earliest_start = parse_datetime(data["earliest_start"])
    deadline = parse_datetime(data["deadline"])
    if not earliest_start or not deadline or deadline <= earliest_start:
        return False

    now = datetime.now()
    if deadline < now:
        return False
    if earliest_start < now:
        earliest_start = now

    prefs = db.get_user_preferences()
    work_start = parse_time_string(prefs.get('work_start', '09:00'))
    work_end = parse_time_string(prefs.get('work_end', '18:00'))
    round_to = max(15, int(prefs.get('round_to_minutes', 15)))
    preferred = data.get("preferred_time", {})

    candidate_slots = []
    current_date = earliest_start.date()

    while current_date <= deadline.date():
        day_start = datetime.combine(current_date, work_start)
        day_end = datetime.combine(current_date, work_end)
        if current_date == earliest_start.date():
            day_start = max(day_start, earliest_start)
        if current_date == deadline.date():
            day_end = min(day_end, deadline)

        cursor = day_start.replace(second=0, microsecond=0)
        cursor -= timedelta(minutes=cursor.minute % round_to)
        while cursor + duration <= day_end:
            slot_end = cursor + duration
            if not db.check_conflicts(cursor.isoformat(), slot_end.isoformat()):
                preferred_score = 0
                if preferred.get("enabled") and preferred.get("start") and preferred.get("end"):
                    preferred_start = parse_time_string(preferred["start"])
                    preferred_end = parse_time_string(preferred["end"])
                    if preferred_start <= cursor.time() < preferred_end:
                        preferred_score = 40

                same_day_events = [
                    event for event in db.get_all_events()
                    if parse_datetime(event["start"]) and parse_datetime(event["start"]).date() == current_date
                ]
                load_score = max(0, 30 - len(same_day_events) * 3)
                deadline_hours = max(1, (deadline - cursor).total_seconds() / 3600)
                urgency_score = 20 if deadline_hours <= 24 else 10
                candidate_slots.append((
                    preferred_score + load_score + urgency_score,
                    cursor,
                    slot_end,
                ))
            cursor += timedelta(minutes=round_to)
        current_date += timedelta(days=1)

    if not candidate_slots:
        return False

    _, best_start, best_end = max(candidate_slots, key=lambda slot: slot[0])
    new_event.update({
        "start": best_start.isoformat(),
        "end": best_end.isoformat(),
        "duration": duration_minutes,
        "earliest_start": earliest_start.isoformat(),
        "deadline": deadline.isoformat(),
        "preferred_time": preferred,
    })
    db.create_event(new_event, history_operation="create")
    return True
