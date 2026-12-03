from collections import Counter
from bisect import bisect_left
from datetime import datetime, time, timedelta, timezone

from utils.datetime_utils import get_schedule_timezone, local_datetime_to_utc


def seconds_by_day(start, end):
    zone = get_schedule_timezone()
    day = start.astimezone(zone).date()
    while start < end:
        next_day = day + timedelta(days=1)
        midnight = datetime.combine(next_day, time.min, tzinfo=zone).astimezone(timezone.utc)
        boundary = min(end, midnight)
        yield day, (boundary - start).total_seconds()
        start, day = boundary, next_day


def reserved_work(events):
    usage = Counter()
    for event in events:
        if event.get("type") != "floating" or event.get("work_outcome") == "missed":
            continue
        start, end = map(local_datetime_to_utc, (event["start"], event["end"]))
        for day, seconds in seconds_by_day(start, end):
            usage[day] += seconds
    return usage


def pad_intervals(events, minutes):
    if not minutes:
        return events
    gap = timedelta(minutes=minutes)
    return [{**event, "start": local_datetime_to_utc(event["start"]) - gap,
             "end": local_datetime_to_utc(event["end"]) + gap} for event in events]


class DailyWorkload:
    def __init__(self, maximum, fixed):
        self.maximum = maximum * 60
        self.reserved = reserved_work(fixed)
        self._loads = {}

    def available(self, day, used=0):
        return max(0, self.maximum - self.reserved[day] - used) / 60

    def load(self, blocks):
        if blocks not in self._loads:
            counts = Counter()
            for block in blocks:
                for day, seconds in seconds_by_day(block.start_utc, block.end_utc):
                    counts[day] += seconds
            self._loads[blocks] = counts
        return self._loads[blocks]

    def admit(self, booked, blocks):
        addition = self.load(blocks)
        if any(self.reserved[day] + booked.get(day, 0) + seconds > self.maximum for day, seconds in addition.items()):
            return None
        return {**booked, **{day: booked.get(day, 0) + seconds for day, seconds in addition.items()}}


def validate_workload(start, end, preferences, events):
    if minutes := preferences.get("transition_minutes"):
        gap = timedelta(minutes=minutes)
        if any(start < local_datetime_to_utc(event["end"]) + gap
               and end > local_datetime_to_utc(event["start"]) - gap for event in events):
            raise ValueError("This block would violate the transition buffer")
    if cap := preferences.get("daily_work_minutes"):
        usage = reserved_work(events)
        if any(usage[day] + seconds > cap * 60 for day, seconds in seconds_by_day(start, end)):
            raise ValueError("This block would exceed the daily work limit")


def accepted_workload_issues(events, preferences, now):
    """Report retained work affected by policy or commitment changes."""
    cap = preferences.get("daily_work_minutes")
    transition = preferences.get("transition_minutes")
    if not (cap or transition):
        return {}
    intervals = sorted(
        ((local_datetime_to_utc(event["start"]), local_datetime_to_utc(event["end"]), event)
         for event in events if not event.get("_unscheduled")),
        key=lambda item: (item[0], item[1]),
    )
    usage = reserved_work(event for _, _, event in intervals) if cap else {}
    issues = {}
    previous_end = None
    gap = timedelta(minutes=transition or 0)
    for index, (start, end, event) in enumerate(intervals):
        if (start >= now and event["type"] == "floating" and event.get("work_outcome", "planned") == "planned"
                and event.get("task_status", "open") == "open"):
            if cap and any(usage[day] > cap * 60 for day, _ in seconds_by_day(start, end)):
                issues[event["id"]] = "An accepted work block exceeds the daily work limit."
            elif transition and ((previous_end is not None and start < previous_end + gap)
                                 or (index + 1 < len(intervals) and intervals[index + 1][0] < end + gap)):
                issues[event["id"]] = "An accepted work block falls inside a transition buffer."
        previous_end = max(previous_end, end) if previous_end else end
    return issues


def _context(task):
    if task["type"] != "floating":
        return None
    if project := task.get("_project"):
        return ("project", project["id"])
    return ("category", task.get("category"))


def _work_style_score(blocks, context, nearby, booked, group, balance, zone):
    switches, matches, gap = 0, 0, 0
    if group:
        for block in blocks:
            day = block.start_utc.astimezone(zone).date()
            events = nearby.get(day, ())
            index = bisect_left(events, block.start_utc, key=lambda event: event[0])
            previous = events[index - 1] if index else None
            following = events[index] if index < len(events) else None
            if previous and following and previous[2] and following[2] and previous[2] != following[2]:
                switches += 1
            for neighbor, distance in ((previous, block.start_utc - previous[1] if previous else None),
                                       (following, following[0] - block.end_utc if following else None)):
                if neighbor and neighbor[2]:
                    if context == neighbor[2]:
                        matches += 1
                        gap -= distance.total_seconds()
                    else:
                        switches -= 1

    concentration = 0
    if balance:
        added = Counter()
        for block in blocks:
            for day, seconds in seconds_by_day(block.start_utc, block.end_utc):
                added[day] += seconds
        concentration = -sum(seconds * (2 * booked[day] + seconds) for day, seconds in added.items())
    return switches, matches, gap, concentration


def refine_work_style(tasks, events, chosen, preferences, dependency_tasks, workload, now, horizon_end, budget):
    group = preferences.get("group_context")
    balance = preferences.get("balance_workload")
    if not chosen or not (group or balance):
        return {}
    calendar = {}
    zone = get_schedule_timezone()
    for event in events:
        if event.get("_unscheduled") or event["id"] in chosen or event.get("work_outcome") == "missed":
            continue
        start, end = map(local_datetime_to_utc, (event["start"], event["end"]))
        if now < end and start < horizon_end:
            calendar[event["id"]] = [(start, end, _context(event))]
    occupied = 0
    for item in tasks:
        key = item.task["id"]
        option = chosen.get(key)
        occupied |= option.mask if option else item.retained_mask
        if option:
            calendar[key] = [(block.start_utc, block.end_utc, _context(item.task)) for block in option.blocks]

    def neighborhood(key):
        nearby, booked = {}, Counter()
        for other, intervals in calendar.items():
            if other == key:
                continue
            for start, end, category in intervals:
                if group:
                    nearby.setdefault(start.astimezone(zone).date(), []).append((start, end, category))
                if balance and category:
                    for day, seconds in seconds_by_day(start, end):
                        booked[day] += seconds
        for day in nearby.values():
            day.sort(key=lambda event: event[0])
        return nearby, booked

    changed = {}
    max_candidates = max(1, budget // len(chosen))
    for item in tasks:
        key = item.task["id"]
        original = chosen.get(key)
        if not original or not item.task.get("_unscheduled") or item.task.get("task_id") in dependency_tasks:
            continue
        context = _context(item.task)
        nearby, booked = neighborhood(key)
        others = occupied ^ original.mask
        work = workload.load(tuple(block for other, option in chosen.items() if other != key
                                   for block in option.blocks)) if workload else None
        best = original
        score = _work_style_score(original.blocks, context, nearby, booked, group, balance, zone)
        stride = max(1, (len(item.options) + max_candidates - 1) // max_candidates)
        for index in range(0, len(item.options), stride):
            option = item.options[index]
            if option.score != original.score or option.mask & others:
                continue
            strength = _work_style_score(option.blocks, context, nearby, booked, group, balance, zone)
            if strength > score and (not workload or workload.admit(work, option.blocks) is not None):
                best, score = option, strength
        if best is not original:
            chosen[key] = best
            occupied = others | best.mask
            calendar[key] = [(block.start_utc, block.end_utc, context) for block in best.blocks]
            changed[key] = (context, original)
    reasons = {}
    for key, (context, original) in changed.items():
        final = chosen[key]
        if original.mask & (occupied ^ final.mask):
            continue
        nearby, booked = neighborhood(key)
        before = _work_style_score(original.blocks, context, nearby, booked, group, balance, zone)
        after = _work_style_score(final.blocks, context, nearby, booked, group, balance, zone)
        if after[:3] > before[:3]:
            reasons[key] = ("grouped_context", "Groups related work on the calendar.")
        elif after > before:
            reasons[key] = ("balanced_workload", "Spreads planned work across available days.")
    return reasons
