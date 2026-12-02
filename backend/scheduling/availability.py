from datetime import datetime, time, timedelta, timezone
from functools import lru_cache

from utils.datetime_utils import get_schedule_timezone, parse_time_string


def normalize_availability(week):
    if not isinstance(week, list) or len(week) != 7:
        raise ValueError("Availability must contain seven days, Monday through Sunday")
    result = []
    for day in week:
        if not isinstance(day, list):
            raise ValueError("Each day must contain a list of availability windows")
        windows = []
        for window in day:
            if not isinstance(window, list) or len(window) != 2:
                raise ValueError("Each availability window needs a start and end")
            start, end = [parse_time_string(value).strftime("%H:%M") for value in window]
            if start >= end:
                raise ValueError("Availability must end after it starts on the same day")
            windows.append([start, end])
        merged = []
        for start, end in sorted(windows):
            if merged and start < merged[-1][1]:
                raise ValueError("Availability windows cannot overlap")
            if merged and start == merged[-1][1]:
                merged[-1][1] = end
            else:
                merged.append([start, end])
        result.append(merged)
    return result


def merge_intervals(intervals):
    merged = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def subtract_intervals(windows, occupied):
    free = []
    for start, end in windows:
        for busy_start, busy_end in occupied:
            if busy_end <= start:
                continue
            if busy_start >= end:
                break
            if busy_start > start:
                free.append((start, busy_start))
            start = max(start, busy_end)
            if start >= end:
                break
        if start < end:
            free.append((start, end))
    return free


def interval_minutes(intervals):
    return sum((end - start).total_seconds() for start, end in intervals) / 60


def sleep_intervals(first_day, last_day, sleep_start, sleep_end):
    if sleep_start == sleep_end:
        return
    overnight = sleep_end < sleep_start
    day = first_day - timedelta(days=1) if overnight else first_day
    while day <= last_day:
        yield (
            datetime.combine(day, sleep_start),
            datetime.combine(day + timedelta(days=overnight), sleep_end),
        )
        day += timedelta(days=1)


@lru_cache(maxsize=256)
def _day_offsets(day):
    """Split the Berlin day into UTC segments with a constant wall-clock offset."""
    zone = get_schedule_timezone()
    start = datetime.combine(day, time.min, zone).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
    offset = start.astimezone(zone).utcoffset()
    final_offset = (end - timedelta(microseconds=1)).astimezone(zone).utcoffset()
    if offset == final_offset:
        return ((start, end, offset),)
    # Berlin offset changes occur at whole UTC seconds.
    low, high = 0, int((end - start).total_seconds())
    while high - low > 1:
        middle = (low + high) // 2
        if (start + timedelta(seconds=middle)).astimezone(zone).utcoffset() == offset:
            low = middle
        else:
            high = middle
    transition = start + timedelta(seconds=high)
    return (start, transition, offset), (transition, end, final_offset)


def _project_windows(day, wall_windows):
    projected = []
    for segment_start, segment_end, offset in _day_offsets(day):
        for start, end in wall_windows:
            first = max(segment_start, (start - offset).replace(tzinfo=timezone.utc))
            last = min(segment_end, (end - offset).replace(tzinfo=timezone.utc))
            if first < last:
                projected.append((first, last))
    return merge_intervals(projected)


class WeeklyAvailability:
    def __init__(self, preferences):
        self.week = tuple(
            tuple((parse_time_string(start), parse_time_string(end)) for start, end in day)
            for day in preferences["availability"]
        )
        self.sleep_start = parse_time_string(preferences.get("sleep_start", "23:00"))
        self.sleep_end = parse_time_string(preferences.get("sleep_end", "07:00"))
        self._days = {}

    def day(self, day, *, include_sleep=False):
        key = day, include_sleep
        if key not in self._days:
            windows = [(datetime.combine(day, start), datetime.combine(day, end))
                       for start, end in self.week[day.weekday()]]
            if windows and not include_sleep:
                windows = subtract_intervals(
                    windows, tuple(sleep_intervals(day, day, self.sleep_start, self.sleep_end))
                )
            self._days[key] = _project_windows(day, windows) if windows else []
        return self._days[key]

    def contains(self, start, end, day, *, include_sleep=False):
        return any(first <= start and end <= last
                   for first, last in self.day(day, include_sleep=include_sleep))
