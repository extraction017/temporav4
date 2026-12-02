from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime, time, timedelta, timezone
from typing import NamedTuple

from scheduling.availability import (
    WeeklyAvailability, _day_offsets, _project_windows, interval_minutes,
    merge_intervals, sleep_intervals, subtract_intervals,
)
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
    start_utc, end_utc = _instant(start), _instant(end)
    day, last_day = wall_datetime(start).date(), wall_datetime(end).date()
    while day <= last_day:
        if any(start_utc < finish and end_utc > begin for begin, finish in
               _project_windows(day, tuple(sleep_intervals(day, day, sleep_start, sleep_end)))):
            return True
        day += timedelta(days=1)
    return False


def _instant(value):
    aware = resolve_local_datetime(value, ambiguous="reject")
    if aware is None:
        raise ValueError("A timestamp is required")
    return aware.astimezone(timezone.utc)


def _bound(value):
    if isinstance(value, str):
        normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
        parsed = datetime.fromisoformat(normalized)
    else:
        parsed = value
    if parsed is None:
        return None, None
    if parsed.tzinfo is None:
        aware = resolve_local_datetime(parsed, ambiguous="reject")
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


def within_availability(start, end, preferences, *, include_sleep=False):
    return WeeklyAvailability(preferences).contains(
        _instant(start), _instant(end), wall_datetime(start).date(), include_sleep=include_sleep
    )


def _preferred_window(preferred):
    if not isinstance(preferred, dict) or not preferred.get("enabled"):
        return None
    try:
        return parse_time_string(preferred["start"]), parse_time_string(preferred["end"])
    except (KeyError, TypeError, ValueError):
        return None


def preferred_time_score(slot_start, window):
    if window is None:
        return 0
    preferred_start, preferred_end = window
    slot_time = slot_start.time()
    if preferred_start <= preferred_end:
        return 30 if preferred_start <= slot_time < preferred_end else 0
    return 30 if slot_time >= preferred_start or slot_time < preferred_end else 0


class ScheduleIntervals:
    def __init__(self, events):
        intervals = []
        self.categories = Counter()
        self.invalid = False
        for event in events:
            start, end = event.get("start"), event.get("end")
            try:
                local_start, _ = _bound(start)
                if local_start is not None:
                    self.categories[local_start.date(), event.get("category")] += 1
                first, last = _instant(start), _instant(end)
                if last <= first:
                    self.invalid = True
                intervals.append((first, last))
            except (TypeError, ValueError):
                self.invalid = True
        self.intervals = sorted(intervals)
        self.occupied = merge_intervals(intervals)
        self.starts = []
        self.ends = sorted(end for _, end in intervals)
        self.max_ends = []
        for start, end in self.intervals:
            self.starts.append(start)
            self.max_ends.append(max(end, self.max_ends[-1]) if self.max_ends else end)
        self.loads = {}

    def free(self, windows):
        return [] if self.invalid else subtract_intervals(windows, self.occupied)

    def overlaps(self, start, end):
        index = bisect_left(self.starts, end) - 1
        return self.invalid or (index >= 0 and self.max_ends[index] > start)

    def buffer_score(self, start, end):
        before = bisect_right(self.ends, start) - 1
        after = bisect_left(self.starts, end)
        gaps = []
        if before >= 0:
            gaps.append(start - self.ends[before])
        if after < len(self.starts):
            gaps.append(self.starts[after] - end)
        if not gaps:
            return 5
        return -20 if min(gaps) < timedelta(minutes=15) else 10

    def daily_load(self, day):
        if day not in self.loads:
            day_start = _instant(datetime.combine(day, time.min))
            day_end = _instant(datetime.combine(day + timedelta(days=1), time.min))
            self.loads[day] = interval_minutes(
                (max(start, day_start), min(end, day_end))
                for start, end in self.occupied if start < day_end and end > day_start
            )
        return self.loads[day]


def daily_load(events, day):
    return ScheduleIntervals(events).daily_load(day)


def score_candidate(task, start, end, schedule, preferences, deadline):
    return _score_candidate(
        task, start, _instant(start), _instant(end), ScheduleIntervals(schedule),
        _instant(deadline), _existing_slot(task), _preferred_window(task.get("preferred_time")),
    )


def _existing_slot(task):
    try:
        return _bound(task.get("_existing_start") or None)
    except (TypeError, ValueError):
        return None, None


def _score_candidate(task, start, start_utc, end_utc, schedule, deadline, existing, window):
    preferred = preferred_time_score(start, window)
    slack_minutes = max(
        0, int((deadline - start_utc).total_seconds() / 60)
    )
    urgency_score = (
        140 if slack_minutes <= 4 * 60
        else 100 if slack_minutes <= 24 * 60
        else max(0, 60 - slack_minutes / (24 * 60))
    )
    priority_score = {"high": 40, "medium": 20, "low": 8}.get(
        task.get("priority"), 20
    )
    load_score = max(0, 50 - schedule.daily_load(start.date()) / 12)
    buffer_score = schedule.buffer_score(start_utc, end_utc)
    category_score = 4 * schedule.categories[start.date(), task.get("category")]
    current_start, current_start_utc = existing
    stability_score = 0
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


class Placement(NamedTuple):
    start: datetime
    end: datetime
    start_utc: datetime
    end_utc: datetime


def candidate_placements(task, schedule, availability, interval, earliest, deadline, now,
                         horizon_end=None):
    try:
        current_start, current_start_utc = (
            _bound(task.get("start")) if task.get("start") else (None, None)
        )
        current_end, current_end_utc = (
            _bound(task.get("end")) if task.get("end") else (None, None)
        )
        earliest, earliest_utc = _bound(earliest)
        deadline, deadline_utc = _bound(deadline)
        now, now_utc = _bound(
            now or schedule_now(preserve_instant=True)
        )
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
    if duration_minutes <= 0 or duration_minutes > (deadline_utc - now_utc).total_seconds() / 60:
        return []
    candidates = []
    if schedule.invalid:
        return []
    step = timedelta(minutes=interval)
    duration_delta = timedelta(minutes=duration_minutes)
    zone = get_schedule_timezone()
    lower_bound = max(earliest_utc or now_utc, now_utc)

    day = lower_bound.astimezone(zone).date()
    while day <= deadline.date():
        offsets = _day_offsets(day)
        for free_start, free_end in schedule.free(availability.day(day)):
            first = max(free_start, lower_bound)
            last_start = min(free_end, deadline_utc) - duration_delta
            for segment_start, segment_end, offset in offsets:
                segment_first = max(first, segment_start)
                if segment_first > last_start:
                    continue
                cursor = ceil_to_interval((segment_first + offset).replace(tzinfo=None), interval)
                start_utc = (cursor - offset).replace(tzinfo=timezone.utc)
                while start_utc <= last_start and start_utc < segment_end:
                    end_utc = start_utc + duration_delta
                    slot_end = end_utc.astimezone(zone).replace(tzinfo=None)
                    try:
                        if len(offsets) != 1:
                            resolve_local_datetime(cursor)
                            resolve_local_datetime(slot_end)
                    except ValueError:
                        pass
                    else:
                        candidates.append(Placement(cursor, slot_end, start_utc, end_utc))
                    start_utc += step
                    cursor += step
        day += timedelta(days=1)

    return candidates


def find_candidate_slots(task, schedule, preferences, earliest, deadline, now,
                         horizon_end=None):
    schedule = ScheduleIntervals(schedule)
    placements = candidate_placements(
        task, schedule, WeeklyAvailability(preferences), preferences.get("round_to_minutes", 15),
        earliest, deadline, now, horizon_end,
    )
    if not placements:
        return []
    latest = min(_instant(bound) for bound in (deadline, horizon_end) if bound is not None)
    existing = _existing_slot(task)
    window = _preferred_window(task.get("preferred_time"))
    candidates = [
        (_score_candidate(task, start, first, last, schedule, latest, existing, window), start, end, first)
        for start, end, first, last in placements
    ]
    candidates.sort(key=lambda candidate: (-candidate[0], candidate[3]))
    return [(score, start, end) for score, start, end, _ in candidates]
