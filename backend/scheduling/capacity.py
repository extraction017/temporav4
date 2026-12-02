from collections import defaultdict
from datetime import timedelta

from scheduling.availability import WeeklyAvailability, interval_minutes, merge_intervals, subtract_intervals
from scheduling.core import ScheduleIntervals, _instant, wall_datetime


class PlanningCapacity:
    def __init__(self, preferences, events, start, end):
        fixed = ScheduleIntervals(event for event in events if event["type"] != "floating")
        protected = ScheduleIntervals(event for event in events if event["type"] == "floating")
        self.valid = not (fixed.invalid or protected.invalid)
        occupied = merge_intervals([*fixed.occupied, *protected.occupied])
        self.availability = WeeklyAvailability(preferences)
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

    def summarize(self, flexible, shortest_duration):
        flexible_intervals = ScheduleIntervals(flexible).occupied
        daily = []
        weeks = defaultdict(list)
        for day, configured, windows in self.days:
            if not self.valid:
                break
            after_fixed = subtract_intervals(windows, self.fixed)
            free = subtract_intervals(after_fixed, self.occupied)
            after_flexible = subtract_intervals(free, flexible_intervals)
            available_minutes = interval_minutes(windows)
            after_fixed_minutes = interval_minutes(after_fixed)
            free_minutes = interval_minutes(free)
            row = {
                "configured_minutes": interval_minutes(configured),
                "sleep_minutes": interval_minutes(configured) - available_minutes,
                "commitment_minutes": available_minutes - after_fixed_minutes,
                "protected_minutes": after_fixed_minutes - free_minutes,
                "free_minutes": free_minutes,
                "flexible_minutes": free_minutes - interval_minutes(after_flexible),
                "fragmented_minutes": interval_minutes(
                    (start, end) for start, end in free if end - start < shortest_duration
                ),
                "longest_free_minutes": max(
                    ((end - start).total_seconds() / 60 for start, end in free), default=0
                ),
            }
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
