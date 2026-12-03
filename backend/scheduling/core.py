from bisect import bisect_left, bisect_right
from datetime import datetime, time, timedelta, timezone
from typing import NamedTuple

from scheduling.availability import (
    WeeklyAvailability, _day_offsets, _project_windows, interval_minutes,
    merge_intervals, sleep_intervals, subtract_intervals,
)
from utils.datetime_utils import (
    get_schedule_timezone,
    local_datetime_to_utc as _instant,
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


def task_time_bounds(earliest, deadline, *, now=None, horizon_end=None):
    first = max((_instant(value) for value in (earliest, now) if value not in (None, "")), default=None)
    last = min((_instant(value) for value in (deadline, horizon_end) if value not in (None, "")), default=None)
    return first, last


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


def accepted_interval_issue(start, end, earliest, deadline, now, availability):
    if (earliest and start < _instant(earliest)) or (deadline and end > _instant(deadline)):
        return "An accepted work block falls outside the task's scheduling window."
    if start >= now and not availability.contains(start, end, start.astimezone(get_schedule_timezone()).date()):
        return "An accepted work block falls outside current availability."
    return None


def _preferred_window(preferred):
    if not isinstance(preferred, dict) or not preferred.get("enabled"):
        return None
    try:
        return parse_time_string(preferred["start"]), parse_time_string(preferred["end"])
    except (KeyError, TypeError, ValueError):
        return None


def matches_preferred_time(slot_start, window):
    if window is None:
        return False
    preferred_start, preferred_end = window
    slot_time = slot_start.time()
    if preferred_start <= preferred_end:
        return preferred_start <= slot_time < preferred_end
    return slot_time >= preferred_start or slot_time < preferred_end


class ScheduleIntervals:
    def __init__(self, events):
        intervals = []
        self.invalid = False
        for event in events:
            start, end = event.get("start"), event.get("end")
            try:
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

    def has_spacing(self, start, end):
        before = bisect_right(self.ends, start) - 1
        after = bisect_left(self.starts, end)
        gaps = []
        if before >= 0:
            gaps.append(start - self.ends[before])
        if after < len(self.starts):
            gaps.append(self.starts[after] - end)
        return all(gap >= timedelta(minutes=15) for gap in gaps)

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


class Placement(NamedTuple):
    start: datetime
    end: datetime
    start_utc: datetime
    end_utc: datetime


def candidate_placements(task, schedule, availability, interval, earliest, deadline, now,
                         horizon_end=None, *, diagnostics=None):
    try:
        lower_bound, deadline_utc = task_time_bounds(
            earliest, deadline, now=now or schedule_now(preserve_instant=True), horizon_end=horizon_end,
        )
        duration = task.get("duration")
        duration_minutes = int(duration) if duration is not None else int(
            (_instant(task.get("end")) - _instant(task.get("start"))).total_seconds() / 60
        )
    except (TypeError, ValueError):
        return []
    if (schedule.invalid or deadline_utc is None or duration_minutes <= 0
            or duration_minutes > (deadline_utc - lower_bound).total_seconds() / 60):
        return []
    candidates = []
    step = timedelta(minutes=interval)
    duration_delta = timedelta(minutes=duration_minutes)
    zone = get_schedule_timezone()
    day = lower_bound.astimezone(zone).date()
    last_day = deadline_utc.astimezone(zone).date()
    while day <= last_day:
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
                        if diagnostics is not None:
                            diagnostics.add("ambiguous_endpoint")
                    else:
                        candidates.append(Placement(cursor, slot_end, start_utc, end_utc))
                    start_utc += step
                    cursor += step
        if day == last_day:
            break
        day += timedelta(days=1)

    return candidates


def find_candidate_slots(task, schedule, preferences, earliest, deadline, now,
                         horizon_end=None):
    schedule = ScheduleIntervals(schedule)
    placements = candidate_placements(
        task, schedule, WeeklyAvailability(preferences), preferences.get("round_to_minutes", 15),
        earliest, deadline, now, horizon_end,
    )
    window = _preferred_window(task.get("preferred_time"))
    candidates = [
        ((matches_preferred_time(start, window), schedule.has_spacing(first, last), -schedule.daily_load(start.date())),
         start, end)
        for start, end, first, last in placements
    ]
    candidates.sort(key=lambda candidate: candidate[0], reverse=True)
    return candidates
