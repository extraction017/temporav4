from database import db
from scheduling.core import find_candidate_slots


def find_available_slot(start_time, end_time, duration, interval_minutes=None,
                        additional_events=None, *, now=None, preferences=None, occupied=None):
    if preferences is None:
        preferences = db.get_user_preferences()
    if occupied is None:
        occupied = db.get_all_events()
    task = {
        "duration": int(duration.total_seconds() / 60),
        "priority": "medium",
        "category": "Personal",
    }
    candidates = find_candidate_slots(
        task,
        [*occupied, *(additional_events or ())],
        {**preferences, "round_to_minutes": interval_minutes or preferences["round_to_minutes"]},
        start_time,
        end_time,
        now or start_time,
    )
    if candidates:
        _, start, end = candidates[0]
        return start, end
    return None
