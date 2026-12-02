from bisect import bisect_right
from collections import defaultdict
from datetime import timedelta
from itertools import groupby

from scheduling.availability import WeeklyAvailability, interval_minutes, merge_intervals, subtract_intervals
from scheduling.core import ScheduleIntervals, _instant, wall_datetime


class PlanningCapacity:
    def __init__(self, preferences, events, start, end, *, workload=None):
        fixed = ScheduleIntervals(event for event in events if event["type"] != "floating")
        protected = ScheduleIntervals(event for event in events if event["type"] == "floating")
        self.valid = not (fixed.invalid or protected.invalid)
        occupied = merge_intervals([*fixed.occupied, *protected.occupied])
        self.availability = WeeklyAvailability(preferences)
        self.workload = workload
        self.transition = timedelta(minutes=preferences.get("transition_minutes", 0))
        self.days = []
        start_utc, end_utc = _instant(start), _instant(end)
        day = wall_datetime(start).date()
        while day <= wall_datetime(end).date():
            def clipped(windows):
                return [(max(first, start_utc), min(last, end_utc)) for first, last in windows
                        if first < end_utc and last > start_utc]

            configured = clipped(self.availability.day(day, include_sleep=True))
            available = clipped(self.availability.day(day))
            self.days.append((day, configured, available))
            day += timedelta(days=1)

        self.fixed = fixed.occupied
        self.occupied = occupied
        self.free = [
            interval for _, _, windows in self.days
            for interval in subtract_intervals(windows, occupied)
        ] if self.valid else []
        if workload:
            self.daily_free = [(day, subtract_intervals(windows, occupied)) for day, _, windows in self.days]
        self.starts = [start for start, _ in self.free]
        self.elapsed = [0]
        for start, end in self.free:
            self.elapsed.append(self.elapsed[-1] + (end - start).total_seconds())

    def free_between(self, start, end):
        return [(max(first, start), min(last, end)) for first, last in self.free
                if last > start and first < end] if start < end else []

    def has_availability(self, start, end):
        return any(first < end and start < last for _, _, windows in self.days for first, last in windows)

    def minutes_between(self, start, end):
        if self.workload:
            return sum(min(self.workload.available(day), interval_minutes(
                (max(first, start), min(last, end)) for first, last in windows if last > start and first < end
            )) for day, windows in self.daily_free)

        def seconds_before(time):
            index = bisect_right(self.starts, time) - 1
            if index < 0:
                return 0
            first, last = self.free[index]
            return self.elapsed[index] + (min(time, last) - first).total_seconds()

        return (seconds_before(end) - seconds_before(start)) / 60

    def summarize(self, flexible, shortest_duration, placements=(), retained=()):
        flexible_intervals = ScheduleIntervals(flexible).occupied
        retained_intervals = ScheduleIntervals(retained).occupied
        placements = tuple(placements)
        proposed = merge_intervals((p.start_utc - self.transition, p.end_utc + self.transition) for p in placements)
        proposed_load = self.workload.load(placements) if self.workload else {}
        daily = []
        weeks = defaultdict(list)
        for day, configured, windows in self.days:
            if not self.valid:
                break
            after_fixed = subtract_intervals(windows, self.fixed)
            rearrangeable = subtract_intervals(after_fixed, self.occupied)
            free = subtract_intervals(rearrangeable, retained_intervals)
            after_flexible = subtract_intervals(free, flexible_intervals)
            available_minutes = interval_minutes(windows)
            after_fixed_minutes = interval_minutes(after_fixed)
            rearrangeable_minutes = interval_minutes(rearrangeable)
            free_minutes = interval_minutes(free)
            row = {
                "configured_minutes": interval_minutes(configured),
                "sleep_minutes": interval_minutes(configured) - available_minutes,
                "commitment_minutes": available_minutes - after_fixed_minutes,
                "protected_minutes": after_fixed_minutes - rearrangeable_minutes,
                "rearrangeable_minutes": rearrangeable_minutes,
                "retained_minutes": rearrangeable_minutes - free_minutes,
                "free_minutes": free_minutes,
                "flexible_minutes": free_minutes - interval_minutes(after_flexible),
                "remaining_minutes": interval_minutes(subtract_intervals(free, proposed)),
                "fragmented_minutes": interval_minutes(
                    (start, end) for start, end in free if end - start < shortest_duration
                ),
                "longest_free_minutes": max(
                    ((end - start).total_seconds() / 60 for start, end in free), default=0
                ),
            }
            if self.workload:
                cap = self.workload.available(day)
                row.update(
                    workload_limited_minutes=max(0, free_minutes - cap),
                    rearrangeable_minutes=min(rearrangeable_minutes, cap),
                    free_minutes=min(free_minutes, cap),
                    remaining_minutes=min(row["remaining_minutes"], self.workload.available(day, proposed_load.get(day, 0))),
                    fragmented_minutes=min(row["fragmented_minutes"], cap),
                    longest_free_minutes=min(row["longest_free_minutes"], cap),
                )
            daily.append({"date": day.isoformat(), **row})
            weeks[day - timedelta(days=day.weekday())].append(row)

        def aggregate(rows):
            return {
                key: (max if key == "longest_free_minutes" else sum)(row[key] for row in rows)
                for key in daily[0] if key != "date"
            } if rows else {}

        return {
            "valid": self.valid,
            "days": daily,
            "weeks": [{"week_start": day.isoformat(), **aggregate(rows)} for day, rows in weeks.items()],
            **aggregate(daily),
        }


def deadline_capacity(tasks, capacity, horizon_end):
    """Test necessary capacity bounds for work whose full start-to-deadline window is contained."""
    if not capacity.valid:
        return []
    eligible = [
        (task.earliest, min(task.deadline or horizon_end, horizon_end), task.duration, task.task["id"])
        for task in tasks if task.earliest is not None and task.duration > 0
        and task.earliest < min(task.deadline or horizon_end, horizon_end)
    ]
    eligible.sort(key=lambda item: item[0], reverse=True)
    risks = []
    for deadline in sorted({end for _, end, _, _ in eligible}):
        demand = 0
        affected = []
        shortest = None
        best = None
        constrained = (item for item in eligible if item[1] <= deadline)
        for start, group in groupby(constrained, key=lambda item: item[0]):
            for _, _, duration, task_id in group:
                demand += duration
                affected.append(task_id)
                shortest = min(shortest or duration, duration)
            available = capacity.minutes_between(start, deadline)
            headroom = available - demand
            if headroom >= shortest or best and headroom >= best["headroom_minutes"]:
                continue
            best = {
                "start": start.isoformat(), "end": deadline.isoformat(),
                "at_horizon": deadline == horizon_end,
                "available_minutes": available, "demand_minutes": demand,
                "headroom_minutes": headroom,
                "additional_minutes_lower_bound": max(0, -headroom),
                "affected_count": len(affected),
            }
        if best:
            best["affected_ids"] = affected[:best.pop("affected_count")]
            if not risks or best["affected_ids"] != risks[-1]["affected_ids"]:
                risks.append(best)
    return risks
