from dataclasses import dataclass, field
from datetime import datetime
from itertools import chain
from typing import NamedTuple

from scheduling.core import Placement, _preferred_window, preferred_time_score


SEARCH_LIMIT = 20_000
PRIORITY = {"high": 0, "medium": 1, "low": 2}


class Score(NamedTuple):
    high: int = 0
    medium: int = 0
    low: int = 0
    high_deadline: int = 0
    medium_deadline: int = 0
    low_deadline: int = 0
    day_changes: int = 0
    moves: int = 0
    movement_seconds: float = 0
    preferred: int = 0


ZERO = Score()


@dataclass(frozen=True, slots=True)
class Option:
    placement: Placement
    score: Score
    offset: int
    length: int

    @property
    def mask(self):
        return ((1 << self.length) - 1) << self.offset


@dataclass(slots=True)
class TaskOptions:
    task: dict
    old: Placement | None
    earliest: datetime | None
    deadline: datetime | None
    duration: int
    placements: list[Placement] = field(default_factory=list)
    options: list[Option] = field(default_factory=list)
    can_keep: bool = False
    retained_mask: int = 0


def _add(left, right):
    return Score(*(a + b for a, b in zip(left, right)))


def _coordinates(placement, points):
    return points[placement.start_utc], points[placement.end_utc] - points[placement.start_utc]


def prepare_options(tasks, horizon_end):
    endpoints = sorted({
        instant for task in tasks for placement in chain(task.placements, (task.old,))
        if placement for instant in (placement.start_utc, placement.end_utc)
    })
    points = {instant: index for index, instant in enumerate(endpoints)}
    deadlines = sorted({task.deadline for task in tasks if task.deadline and task.deadline <= horizon_end})
    deadline_points = {deadline: len(deadlines) - index for index, deadline in enumerate(deadlines)}
    for item in tasks:
        priority = PRIORITY[item.task["priority"]]
        coverage = tuple(int(index == priority) for index in range(3))
        priority_deadlines = tuple(flag * deadline_points.get(item.deadline, 0) for flag in coverage)
        window = _preferred_window(item.task.get("preferred_time"))
        options = []
        for placement in item.placements:
            move = item.old is not None and placement != item.old
            days = abs((placement.start.date() - item.old.start.date()).days) if move else 0
            distance = abs((placement.start_utc - item.old.start_utc).total_seconds()) if move else 0
            preferred = bool(preferred_time_score(placement.start, window))
            score = Score(*coverage, *priority_deadlines, -days, -int(move), -distance, int(preferred))
            options.append(Option(placement, score, *_coordinates(placement, points)))
        options.sort(key=lambda option: option.score, reverse=True)
        item.options = options
        item.can_keep = item.old is not None and item.old in item.placements
        item.placements.clear()
        if item.old:
            offset, length = _coordinates(item.old, points)
            item.retained_mask = ((1 << length) - 1) << offset


def optimize(tasks, *, limit=SEARCH_LIMIT):
    """Find a feasible incumbent, then improve it within a deterministic evaluation budget."""
    scarce_first = sorted(tasks, key=lambda item: (len(item.options), PRIORITY[item.task["priority"]]))
    priority_first = sorted(scarce_first, key=lambda item: PRIORITY[item.task["priority"]])
    existing_first = sorted(scarce_first, key=lambda item: item.old is None)

    best = {}
    best_score = ZERO
    remaining = limit
    seen_orders = set()
    # Give priority-first the largest seed share and leave at least a quarter for search.
    for ordered, quota in ((priority_first, limit // 2), (scarce_first, limit // 8), (existing_first, limit // 8)):
        order = tuple(item.task["id"] for item in ordered)
        if order in seen_orders:
            continue
        seen_orders.add(order)
        suffix = [0] * (len(ordered) + 1)
        for index in range(len(ordered) - 1, -1, -1):
            suffix[index] = suffix[index + 1] | ordered[index].retained_mask
        selected = {}
        occupied = 0
        score = ZERO
        for index, item in enumerate(ordered):
            if not quota:
                break
            unavailable = occupied | suffix[index + 1]
            accepted = False
            for option in item.options:
                if not quota:
                    break
                quota -= 1
                remaining -= 1
                if option.mask & unavailable:
                    continue
                selected[item.task["id"]] = option
                occupied |= option.mask
                score = _add(score, option.score)
                accepted = True
                break
            if not accepted:
                occupied |= item.retained_mask
        if score > best_score:
            best, best_score = selected, score

    ordered = scarce_first
    bounds = [ZERO] * (len(ordered) + 1)
    for index in range(len(ordered) - 1, -1, -1):
        options = ordered[index].options
        upper = Score(*options[0].score[:6], preferred=max(option.score.preferred for option in options)) if options else ZERO
        bounds[index] = _add(bounds[index + 1], upper)
    selected = {}
    stack = []
    if ordered:
        stack.append((ZERO, 0, 0, iter(chain(ordered[0].options, (None,)))))
    while stack:
        index = len(stack) - 1
        item = ordered[index]
        task_id = item.task["id"]
        score, placed, retained, choices = stack[-1]
        if _add(score, bounds[index]) <= best_score:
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
            if placed & item.retained_mask:
                continue
            selected.pop(task_id, None)
            retained |= item.retained_mask
        else:
            mask = choice.mask
            if mask & (placed | retained):
                continue
            selected[task_id] = choice
            score = _add(score, choice.score)
            placed |= mask
        if index + 1 == len(ordered):
            if score > best_score:
                best, best_score = dict(selected), score
        else:
            stack.append((score, placed, retained, iter(chain(ordered[index + 1].options, (None,)))))
    return best, False
