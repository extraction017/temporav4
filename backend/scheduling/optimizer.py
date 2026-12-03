from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from heapq import heappop, heappush
from itertools import chain
from operator import attrgetter
from typing import NamedTuple

from scheduling.core import Placement, _preferred_window, matches_preferred_time
from utils.datetime_utils import get_schedule_timezone


SEARCH_LIMIT = 20_000
PRIORITY = {"high": 0, "medium": 1, "low": 2}


class Score(NamedTuple):
    due_days: int = 0
    tasks: int = 0
    high: int = 0
    medium: int = 0
    day_changes: int = 0
    moves: int = 0
    movement_seconds: float = 0
    deadline_rank: int = 0
    minutes: int = 0
    fragments: int = 0
    preferred: int = 0


ZERO = Score()


class Option(NamedTuple):
    placement: Placement
    score: Score
    offset: int
    length: int

    @property
    def mask(self):
        return ((1 << self.length) - 1) << self.offset

    @property
    def blocks(self):
        return (self.placement,)


class GroupOption(NamedTuple):
    blocks: tuple[Placement, ...]
    score: Score
    mask: int

    @property
    def placement(self):
        return self.blocks[0]


@dataclass(slots=True)
class TaskOptions:
    task: dict
    old: Placement | None
    earliest: datetime | None
    deadline: datetime | None
    duration: int
    placements: tuple[Placement, ...] = ()
    groups: tuple[tuple[Placement, ...], ...] = ()
    options: list[Option | GroupOption] = field(default_factory=list)
    can_keep: bool = False
    retained_mask: int = 0
    ambiguous_endpoint: bool = False
    chronological: bool = False
    prerequisites: tuple = ()
    final_kept: datetime | None = None
    counts_task: bool = True


def _add(left, right):
    return Score(*(a + b for a, b in zip(left, right)))


def prepare_options(tasks, horizon_end, *, transition=0):
    shapes = {id(item.placements): item.placements for item in tasks}
    group_shapes = {id(item.groups): item.groups for item in tasks}
    gap = timedelta(minutes=transition)
    spans = {id(placement): (placement.start_utc, placement.end_utc + gap if transition else placement.end_utc)
             for placement in chain(chain.from_iterable(shapes.values()), (item.old for item in tasks),
                                    chain.from_iterable(chain.from_iterable(group_shapes.values()))) if placement}
    endpoints = sorted({instant for span in spans.values() for instant in span})
    points = {instant: index for index, instant in enumerate(endpoints)}
    coordinates = {key: (points[start], points[end] - points[start]) for key, (start, end) in spans.items()}
    del spans
    deadlines = sorted({task.deadline for task in tasks if task.deadline and task.deadline <= horizon_end})
    deadline_points = {deadline: len(deadlines) - index for index, deadline in enumerate(deadlines)}
    zone = get_schedule_timezone()
    dates = sorted({deadline.astimezone(zone).date() for deadline in deadlines})
    # Each day has two carry-free counters, for high-priority and total due work.
    width = max(1, len(tasks).bit_length())
    day_shifts = {day: 2 * width * (len(dates) - index - 1) for index, day in enumerate(dates)}
    shared = {}
    for item in tasks:
        priority = item.task["priority"]
        high = int(priority == "high")
        rank = deadline_points.get(item.deadline, 0)
        due_days = ((high << width) + 1) << day_shifts[item.deadline.astimezone(zone).date()] if rank else 0
        base = Score(due_days, 1, high, int(priority == "medium"), deadline_rank=rank, minutes=item.duration)
        if not item.counts_task:
            base = Score(minutes=item.duration)
        window = _preferred_window(item.task.get("preferred_time"))
        preferred = base._replace(preferred=1)
        item.chronological = item.old is None and window is None and not item.groups
        key = (id(item.placements), id(item.groups), base, window)
        if item.old is None and key in shared:
            item.options = shared[key]
            item.placements = ()
            continue
        options = []
        old_date = item.old.start.date() if item.old else None
        old_start = item.old.start_utc if item.old else None
        for placement in item.placements:
            score = preferred if window and matches_preferred_time(placement.start, window) else base
            if old_start is not None and placement.start_utc != old_start:
                score = Score(
                    base.due_days, base.tasks, base.high, base.medium,
                    -int(placement.start.date() != old_date), -1,
                    -abs((placement.start_utc - old_start).total_seconds()),
                    base.deadline_rank, base.minutes, preferred=score.preferred,
                )
            options.append(Option(placement, score, *coordinates[id(placement)]))
        for blocks in item.groups:
            if transition and any(right.start_utc < left.end_utc + gap for left, right in zip(blocks, blocks[1:])):
                continue
            mask = 0
            for block in blocks:
                offset, length = coordinates[id(block)]
                mask |= ((1 << length) - 1) << offset
            score = preferred if window and all(matches_preferred_time(block.start, window) for block in blocks) else base
            score = score._replace(fragments=1 - len(blocks))
            options.append(GroupOption(blocks, score, mask))
        if item.old or window or item.groups:
            options.sort(key=attrgetter("score"), reverse=True)
        item.options = options
        if item.old is None:
            shared[key] = options
        item.can_keep = item.old is not None and item.old in item.placements
        item.placements = ()
        if item.old:
            offset, length = coordinates[id(item.old)]
            item.retained_mask = ((1 << length) - 1) << offset


def _dependency_order(ordered):
    ranks = {item.task["id"]: index for index, item in enumerate(ordered)}
    successors = [[] for _ in ordered]
    remaining = [len(item.prerequisites) for item in ordered]
    for index, item in enumerate(ordered):
        for prerequisite, _ in item.prerequisites:
            successors[ranks[prerequisite]].append(index)
    ready = []
    for index, count in enumerate(remaining):
        if not count:
            heappush(ready, index)
    result = []
    while ready:
        index = heappop(ready)
        result.append(ordered[index])
        for successor in successors[index]:
            remaining[successor] -= 1
            if not remaining[successor]:
                heappush(ready, successor)
    return result


def _prerequisite_finish(item, selected, final_kept):
    finish = None
    for prerequisite, limit in item.prerequisites:
        option = selected.get(prerequisite)
        if option is None:
            return False
        end = option.blocks[-1].end_utc
        if kept := final_kept.get(prerequisite):
            end = max(end, kept)
        if limit and end > limit:
            return False
        finish = max(finish, end) if finish else end
    return finish


def optimize(tasks, *, limit=SEARCH_LIMIT, workload=None, required=()):
    """Find a feasible incumbent, then improve it within a deterministic evaluation budget."""
    scarce_first = sorted(tasks, key=lambda item: (len(item.options), PRIORITY[item.task["priority"]]))
    priority_first = sorted(scarce_first, key=lambda item: PRIORITY[item.task["priority"]])
    due_first = sorted(scarce_first, key=lambda item: (
        -item.options[0].score.due_days, -item.options[0].score.preferred,
    ) if item.options else (0, 0))
    existing_first = sorted(scarce_first, key=lambda item: item.old is None)
    held = [item for item in existing_first if item.retained_mask]
    reserved = {}
    reservation_mask = 0
    blockers = set()
    for item in due_first:
        if item.old or len(item.options) != 1 or not item.options[0].score.due_days:
            continue
        mask = item.options[0].mask
        if mask & reservation_mask:
            continue
        covering = [other for other in held if other.retained_mask & mask]
        if covering and all(other.can_keep and len(other.options) > 1 for other in covering):
            reserved[item.task["id"]] = mask
            reservation_mask |= mask
            blockers.update(other.task["id"] for other in covering)
    # Let flexible blockers try another time before committing the only available slot.
    due_first.sort(key=lambda item: item.task["id"] not in blockers)
    split_first = sorted(due_first, key=lambda item: (
        -(item.options[0].score.due_days if item.options else 0), -item.duration,
    )) if any(item.groups for item in tasks) else None
    final_kept = {item.task["id"]: item.final_kept for item in tasks if item.final_kept}
    if any(item.prerequisites for item in tasks):
        due_first, priority_first, scarce_first, existing_first = map(
            _dependency_order, (due_first, priority_first, scarce_first, existing_first),
        )
        if split_first is not None:
            split_first = _dependency_order(split_first)
    option_offset = attrgetter("offset")

    best = {}
    best_score = None if required else ZERO
    remaining = limit
    seen_orders = set()
    seeds = [
        (due_first, limit // 2, reservation_mask), (priority_first, limit // 8, 0),
        (scarce_first, limit // 16, 0), (existing_first, limit // 16, 0),
    ]
    if split_first is not None:
        seeds.append((split_first, limit // 16, 0))
    for ordered, quota, reservations in seeds:
        order = (reservations, tuple(item.task["id"] for item in ordered))
        if order in seen_orders:
            continue
        seen_orders.add(order)
        suffix = [0] * (len(ordered) + 1)
        for index in range(len(ordered) - 1, -1, -1):
            item = ordered[index]
            suffix[index] = suffix[index + 1] | (0 if item.task["id"] in required else item.retained_mask)
        selected = {}
        booked = {}
        occupied = 0
        score = ZERO
        for index, item in enumerate(ordered):
            if not quota:
                break
            unavailable = occupied | suffix[index + 1]
            if reservations:
                unavailable |= reservations ^ reserved.get(item.task["id"], 0)
            accepted = False
            cursor = 0
            earliest = _prerequisite_finish(item, selected, final_kept) if item.prerequisites else None
            if earliest is False:
                occupied |= item.retained_mask
                continue
            while quota and cursor < len(item.options):
                option = item.options[cursor]
                quota -= 1
                remaining -= 1
                if earliest and option.placement.start_utc < earliest:
                    cursor += 1
                    continue
                mask = option.mask
                if blocked := mask & unavailable:
                    cursor += 1
                    if item.chronological:
                        # Every later equal-length interval starting before this conflict also covers it.
                        cursor = bisect_right(item.options, blocked.bit_length() - 1,
                                              lo=cursor, key=option_offset)
                    continue
                if workload:
                    next_load = workload.admit(booked, option.blocks)
                    if next_load is None:
                        cursor += 1
                        continue
                    booked = next_load
                selected[item.task["id"]] = option
                occupied |= mask
                score = _add(score, option.score)
                accepted = True
                break
            if not accepted:
                occupied |= item.retained_mask
        if all(key in selected for key in required) and (best_score is None or score > best_score):
            best, best_score = selected, score

    ordered = scarce_first
    bounds = [ZERO] * (len(ordered) + 1)
    for index in range(len(ordered) - 1, -1, -1):
        item = ordered[index]
        options = item.options
        upper = options[0].score._replace(
            day_changes=0, moves=0, movement_seconds=0, fragments=0,
            preferred=int(bool(_preferred_window(item.task.get("preferred_time")))
                          and any(option.score.preferred for option in options)),
        ) if options else ZERO
        bounds[index] = _add(bounds[index + 1], upper)
    selected = {}
    stack = []
    if ordered:
        stack.append((ZERO, 0, 0, {}, iter(chain(ordered[0].options, (None,)))))
    while stack:
        index = len(stack) - 1
        item = ordered[index]
        task_id = item.task["id"]
        score, placed, retained, booked, choices = stack[-1]
        if best_score is not None and _add(score, bounds[index]) <= best_score:
            stack.pop()
            selected.pop(task_id, None)
            continue
        choice = next(choices, False)
        if choice is False:
            stack.pop()
            selected.pop(task_id, None)
            continue
        if remaining <= 0:
            return best, True
        remaining -= 1
        if choice is None:
            if task_id in required or placed & item.retained_mask:
                continue
            selected.pop(task_id, None)
            retained |= item.retained_mask
        else:
            mask = choice.mask
            if mask & (placed | retained):
                continue
            if item.prerequisites:
                earliest = _prerequisite_finish(item, selected, final_kept)
                if earliest is False or earliest and choice.placement.start_utc < earliest:
                    continue
            if workload:
                booked = workload.admit(booked, choice.blocks)
                if booked is None:
                    continue
            selected[task_id] = choice
            score = _add(score, choice.score)
            placed |= mask
        if index + 1 == len(ordered):
            if best_score is None or score > best_score:
                best, best_score = dict(selected), score
        else:
            stack.append((score, placed, retained, booked, iter(chain(ordered[index + 1].options, (None,)))))
    return best, False
