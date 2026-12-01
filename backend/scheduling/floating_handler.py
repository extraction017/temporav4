from utils.datetime_utils import (
    parse_datetime,
    resolve_local_datetime,
    schedule_now,
)
from database import db
from scheduling.core import find_candidate_slots


def handle_floating_event(data, new_event):
    """Schedule a flexible task deterministically inside work hours."""
    duration_minutes = int(data["duration"])
    if duration_minutes <= 0:
        return False
    
    earliest_start = parse_datetime(data["earliest_start"])
    deadline = parse_datetime(data["deadline"])
    if not earliest_start or not deadline or deadline <= earliest_start:
        return False
    resolve_local_datetime(earliest_start, ambiguous="reject")

    now = schedule_now()
    if deadline < now:
        return False
    prefs = db.get_user_preferences()
    preferred = data.get("preferred_time", {})
    task = {
        "duration": duration_minutes,
        "earliest_start": earliest_start.isoformat(),
        "deadline": deadline.isoformat(),
        "preferred_time": preferred,
        "priority": new_event.get("priority", "medium"),
        "category": new_event.get("category", "Personal"),
    }
    candidates = find_candidate_slots(
        task,
        db.get_all_events(),
        prefs,
        earliest_start,
        deadline,
        now,
    )
    if not candidates:
        return False

    _, best_start, best_end = candidates[0]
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
