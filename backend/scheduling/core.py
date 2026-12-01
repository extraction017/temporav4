from bisect import bisect_left, bisect_right
from collections import Counter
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
    return any(
        start < sleep_finish and end > sleep_begin
        for sleep_begin, sleep_finish in _sleep_intervals(
            start.date(), end.date(), sleep_start, sleep_end
        )
    )


def _sleep_intervals(first_day, last_day, sleep_start, sleep_end):
    if sleep_start == sleep_end:
        return
    sleep_end_is_next_day = sleep_end <= sleep_start
    day = first_day - timedelta(days=1) if sleep_end_is_next_day else first_day
    while day <= last_day:
        sleep_begin = datetime.combine(day, sleep_start)
        sleep_finish = datetime.combine(
            day + timedelta(days=1) if sleep_end_is_next_day else day,
            sleep_end,
        )
        yield sleep_begin, sleep_finish
        day += timedelta(days=1)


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
                intervals.append((_instant(start), _instant(end)))
            except (TypeError, ValueError):
                self.invalid = True
        self.intervals = sorted(intervals)
        self.starts = []
        self.ends = sorted(end for _, end in intervals)
        self.max_ends = []
        for start, end in self.intervals:
            self.starts.append(start)
            self.max_ends.append(max(end, self.max_ends[-1]) if self.max_ends else end)
        self.loads = {}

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
            total = 0
            for index in range(bisect_left(self.starts, day_end)):
                start, end = self.intervals[index]
                overlap = min(end, day_end) - max(start, day_start)
                if overlap > timedelta():
                    total += int(overlap.total_seconds() / 60)
            self.loads[day] = total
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


def find_candidate_slots(task, schedule, preferences, earliest, deadline, now,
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
    if duration_minutes <= 0:
        return []
    interval = max(1, int(preferences.get("round_to_minutes", 15)))
    candidates = []
    schedule = ScheduleIntervals(schedule)
    if schedule.invalid:
        return []
    existing = _existing_slot(task)
    window = _preferred_window(task.get("preferred_time"))
    work_start = parse_time_string(preferences.get("work_start", "09:00"))
    work_end = parse_time_string(preferences.get("work_end", "18:00"))
    sleep_start = parse_time_string(preferences.get("sleep_start", "23:00"))
    sleep_end = parse_time_string(preferences.get("sleep_end", "07:00"))
    if work_start >= work_end:
        return []
    step = timedelta(minutes=interval)
    duration_delta = timedelta(minutes=duration_minutes)

    day = earliest.date()
    while day <= deadline.date():
        day_start = datetime.combine(day, work_start)
        cursor = ceil_to_interval(max(day_start, earliest), interval)
        day_end = min(datetime.combine(day, work_end), deadline)
        sleep_intervals = tuple(_sleep_intervals(day, day, sleep_start, sleep_end))
        while cursor <= day_end:
            try:
                start_aware = resolve_local_datetime(cursor, ambiguous="reject")
                start_utc = start_aware.astimezone(timezone.utc)
                end_utc = start_utc + duration_delta
                slot_end_aware = end_utc.astimezone(get_schedule_timezone())
                slot_end = slot_end_aware.replace(tzinfo=None)
                resolve_local_datetime(slot_end, ambiguous="reject")
            except (OverflowError, ValueError):
                cursor += step
                continue
            if (
                earliest_utc is not None and start_utc < earliest_utc
            ) or (
                now_utc is not None and start_utc < now_utc
            ):
                cursor += step
                continue
            if deadline_utc is not None and end_utc > deadline_utc:
                cursor += step
                continue
            if slot_end > day_end:
                cursor += step
                continue
            if (
                not any(cursor < sleep_finish and slot_end > sleep_begin
                        for sleep_begin, sleep_finish in sleep_intervals)
                and not schedule.overlaps(start_utc, end_utc)
            ):
                score = _score_candidate(
                    task, cursor, start_utc, end_utc, schedule, deadline_utc, existing, window,
                )
                candidates.append((score, cursor, slot_end, start_utc))
            cursor += step
        day += timedelta(days=1)

    candidates.sort(key=lambda candidate: (-candidate[0], candidate[3]))
    return [(score, start, end) for score, start, end, _ in candidates]
