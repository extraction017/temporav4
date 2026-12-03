from datetime import datetime, timedelta
from itertools import combinations, product
from random import Random

import pytest

from planning_engine import _build_plan


START = datetime(2027, 1, 11, 9)
WINDOWS = [(0, 75), (1440, 1485)]
PREFERENCES = {
    "availability": [[["09:00", "10:15"]], [["09:00", "09:45"]]] + [[]] * 5,
    "sleep_start": "23:00", "sleep_end": "07:00", "round_to_minutes": 15,
}


def _time(minutes):
    return (START + timedelta(minutes=minutes)).isoformat() if minutes is not None else None


def _event(index, duration, first, deadline, priority, old=None, prefer=False):
    event = {
        "id": index, "task_id": index, "title": f"Task {index}", "duration": duration,
        "type": "floating", "priority": priority, "earliest_start": _time(first), "deadline": _time(deadline),
    }
    if prefer:
        event["preferred_time"] = {"enabled": True, "start": "09:15", "end": "09:45"}
    return {**event, "start": _time(old), "end": _time(old + duration)} if old is not None else {
        **event, "_unscheduled": True,
    }


def _minute(timestamp):
    return int((datetime.fromisoformat(timestamp) - START).total_seconds() // 60)


def _overlaps(a, b):
    return a[0] < b[1] and b[0] < a[1]


def _domains(tasks, fixed):
    domains = []
    for task in tasks:
        length = task["duration"]
        old = (_minute(task["start"]), _minute(task["end"])) if "start" in task else None
        starts = {start for low, high in WINDOWS for start in range(low, high, 15)}
        if old:
            starts.add(old[0])
        first = _minute(task["earliest_start"])
        last = _minute(task["deadline"]) if task["deadline"] else 2820
        placements = [
            (start, start + length) for start in sorted(starts)
            if first <= start and start + length <= last
            and any(low <= start and start + length <= high for low, high in WINDOWS)
            and not any(_overlaps((start, start + length), interval) for interval in fixed)
        ]
        domains.append((old, [None, *placements]))
    return domains


def _quality(tasks, assignments, domains):
    ranks = sorted({task["deadline"] for task in tasks if task["deadline"]})
    dates = sorted({deadline[:10] for deadline in ranks})
    scheduled = [task for task, slot in zip(tasks, assignments) if slot]
    moved = [(slot[0], old[0]) for slot, (old, _) in zip(assignments, domains) if slot and old and slot != old]
    due = [
        (sum(task["priority"] == "high" for task in group), len(group))
        for date in dates
        for group in [[task for task in scheduled if task["deadline"] and task["deadline"][:10] == date]]
    ]
    return (
        tuple(due), len(scheduled), sum(task["priority"] == "high" for task in scheduled),
        sum(task["priority"] == "medium" for task in scheduled),
        -sum(new // 1440 != old // 1440 for new, old in moved), -len(moved),
        -sum(abs(new - old) * 60 for new, old in moved),
        sum(len(ranks) - ranks.index(task["deadline"]) for task in scheduled if task["deadline"]),
        sum(task["duration"] for task in scheduled),
        sum(15 <= slot[0] % 1440 < 45 for task, slot in zip(tasks, assignments)
            if slot and "preferred_time" in task),
    )


def _valid(assignments, domains):
    if any(slot not in domain for slot, (_, domain) in zip(assignments, domains)):
        return False
    occupied = [(slot or old, slot is not None) for slot, (old, _) in zip(assignments, domains)]
    return all(not (a and b and (placed_a or placed_b) and _overlaps(a, b))
               for (a, placed_a), (b, placed_b) in combinations(occupied, 2))


def _selected(plan, tasks, domains):
    changes = {item["task_id"]: (_minute(item["new_start"]), _minute(item["new_end"]))
               for item in [*plan["moves"], *plan["new_allocations"]]}
    failures = {item["task_id"] for item in plan["infeasible"]}
    return tuple(changes.get(task["id"], old) if task["id"] not in failures else None
                 for task, (old, _) in zip(tasks, domains))


def test_generated_small_schedules_match_independent_exhaustive_oracle():
    random = Random(4159)
    exhausted = complete = infeasible = alternatives = 0
    for index in range(72):
        fixed = [(30, 45)] if index % 4 == 0 else []
        tasks = [
            _event(0, 15, 0, random.choice([45, 75, 1485, None]), random.choice(["high", "medium", "low"]),
                   old=[None, 0, 5][index % 3]),
            _event(1, 30, 15, random.choice([45, 75, 1485, None]), "medium",
                   old=55 if index % 5 == 0 else None),
            *[_event(number, random.choice([15, 30, 45]), random.choice([0, 15, 45, 1440]),
                     random.choice([60, 75, 1485, None]), random.choice(["high", "medium", "low"]),
                     prefer=bool(index % 2)) for number in (2, 3)],
        ]
        domains = _domains(tasks, fixed)
        assignments = [candidate for candidate in product(*(domain for _, domain in domains))
                       if _valid(candidate, domains)]
        optimum = max(_quality(tasks, candidate, domains) for candidate in assignments)
        infeasible += not any(all(candidate) for candidate in assignments)
        events = tasks + [{"id": 100, "type": "event", "start": _time(a), "end": _time(b)}
                          for a, b in fixed]
        now = START - timedelta(hours=1)
        plan = _build_plan(events, PREFERENCES, 2, now)
        assert not plan["search_budget_exhausted"], index
        assert _build_plan(events, PREFERENCES, 2, now) == plan, index
        for limit in (3, 21):
            limited = _build_plan(events, PREFERENCES, 2, now, search_limit=limit)
            selected = _selected(limited, tasks, domains)
            assert _valid(selected, domains), (index, limit, selected)
            if limited["search_budget_exhausted"]:
                exhausted += 1
            else:
                complete += 1
                assert _quality(tasks, selected, domains) == optimum, (index, limit)
        selected = _selected(plan, tasks, domains)
        assert _valid(selected, domains), (index, selected)
        assert _quality(tasks, selected, domains) == optimum, index
        for alternative in plan["alternatives"]:
            alternatives += 1
            assert _valid(_selected(alternative, tasks, domains), domains), index

    assert exhausted > 0 and complete > 0 and infeasible > 0 and alternatives > 0


def test_split_groups_match_an_exhaustive_grid_oracle_on_fragmented_days():
    now = START - timedelta(hours=1)
    for shorten, long_minutes, short_minutes in product((False, True), (75, 90, 105, 120), (15, 30, 45)):
        windows = [(0, 45), WINDOWS[1]] if shorten else WINDOWS
        tasks = [
            {**_event(0, long_minutes, 0, 1485, "medium"), "max_blocks": 2, "min_block_minutes": 30},
            _event(1, short_minutes, 0, 1485, "medium"),
        ]
        events = tasks + ([{"id": 200, "type": "event", "start": _time(45), "end": _time(75)}] if shorten else [])

        def intervals(minutes, window):
            start, end = window
            return [(first, first + minutes) for first in range(start, end - minutes + 1, 15)]

        long_work = [(), *((slot,) for window in windows for slot in intervals(long_minutes, window))]
        for minutes in range(30, long_minutes - 29):
            long_work.extend(product(intervals(minutes, windows[0]), intervals(long_minutes - minutes, windows[1])))
        short_work = [(), *((slot,) for window in windows for slot in intervals(short_minutes, window))]
        feasible = {(large, small) for large, small in product(long_work, short_work)
                    if not any(_overlaps(left, right) for left, right in product(large, small))}

        def quality(assignment):
            return (sum(bool(blocks) for blocks in assignment),
                    sum(end - start for blocks in assignment for start, end in blocks),
                    -sum(max(0, len(blocks) - 1) for blocks in assignment))

        for budget in (8, 20_000):
            plan = _build_plan(events, PREFERENCES, 2, now, search_limit=budget)
            selected = tuple(tuple((_minute(block["new_start"]), _minute(block["new_end"]))
                                   for block in plan["new_allocations"] if block["task_id"] == task["id"])
                             for task in tasks)
            assert selected in feasible
            if budget == 20_000:
                assert quality(selected) == max(map(quality, feasible))


@pytest.mark.parametrize(("tasks", "expected"), [
    ([_event(0, 75, 0, None, "high"), _event(1, 15, 0, None, "medium"),
      _event(2, 15, 0, None, "medium")], {1, 2}),
    ([_event(0, 75, 0, 75, "medium"), _event(1, 15, 0, 1485, "medium"),
      _event(2, 15, 0, 1485, "medium")], {0}),
    ([_event(0, 75, 0, None, "high"), _event(1, 75, 0, 75, "medium")], {1}),
    ([_event(0, 30, 30, 75, "medium"), _event(1, 50, 0, 75, "medium")], {1}),
    ([_event(0, 75, 0, 75, "high"), _event(1, 15, 0, 75, "medium"),
      _event(2, 15, 0, 75, "medium")], {0}),
    ([_event(0, 60, 0, 60, "medium"), _event(1, 30, 0, 75, "medium"),
      _event(2, 30, 0, 75, "medium")], {1, 2}),
])
def test_adversarial_priority_deadline_and_duration_tradeoffs(tasks, expected):
    profile = {**PREFERENCES, "availability": [PREFERENCES["availability"][0]] + [[]] * 6}
    plan = _build_plan(tasks, profile, 2, START - timedelta(hours=1))
    assert not plan["search_budget_exhausted"]
    assert {item["task_id"] for item in plan["new_allocations"]} == expected


def test_a_preferred_time_alone_does_not_move_an_accepted_allocation():
    item = _event(0, 15, 0, 75, "medium", old=0, prefer=True)
    plan = _build_plan([item], PREFERENCES, 2, START - timedelta(hours=1))
    assert plan["moves"] == []
    assert plan["metrics"]["kept_allocations"] == 1
    assert plan["metrics"]["preferred_starts"] == 0


def test_split_search_reaches_later_windows_after_many_small_early_windows():
    from datetime import date, timedelta
    from itertools import combinations

    from scheduling.availability import WeeklyAvailability
    from scheduling.splitting import split_groups

    availability = WeeklyAvailability({"availability": [
        [["09:00", "09:30"], ["11:00", "11:30"], ["13:00", "13:30"]],
    ] * 5 + [[["09:00", "10:30"]], [["09:00", "10:30"]]]})
    monday = date(2027, 1, 11)
    free = [window for offset in range(7) for window in availability.day(monday + timedelta(days=offset))]
    assert len(free) == 17
    feasible = [pair for pair in combinations(free, 2)
                if sum((end - start).total_seconds() // 60 for start, end in pair) >= 180]
    assert feasible == [tuple(free[-2:])]
    groups = split_groups(free, availability, 5, 180, 30, 2)
    assert any(tuple((block.start_utc, block.end_utc) for block in group) == feasible[0] for group in groups)
