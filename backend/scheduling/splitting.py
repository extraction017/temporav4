from collections import Counter, defaultdict
from datetime import timedelta
from itertools import islice, zip_longest

from scheduling.core import candidate_placements, ceil_to_interval, ScheduleIntervals
from utils.datetime_utils import get_schedule_timezone


MAX_GROUPS = 36
MAX_COMBINATIONS_PER_BLOCK_COUNT = 120


def _feasible_spans(windows, count, duration):
    # Each suffix gives an upper bound on the minutes any k spans can supply.
    capacities = [[0] * (count + 1) for _ in range(len(windows) + 1)]
    for index in range(len(windows) - 1, -1, -1):
        size = windows[index][2]
        tail = capacities[index + 1]
        capacities[index][1:] = [max(tail[k], size + tail[k - 1]) for k in range(1, count + 1)]

    def search(first, needed, remaining, chosen):
        if not needed:
            yield tuple(sorted(chosen))
            return
        for index in range(first, len(windows) - needed + 1):
            if capacities[index][needed] < remaining:
                break
            span = windows[index]
            if span[2] + capacities[index + 1][needed - 1] >= remaining:
                yield from search(index + 1, needed - 1, remaining - span[2], (*chosen, span))

    yield from search(0, count, duration, ())


def _block_sizes(spans, duration, minimum, allowance, order, *, balance=False):
    sizes = [minimum] * len(spans)
    remaining = duration - sum(sizes)
    space = {day: allowance[day] - count * minimum for day, count in Counter(span[3] for span in spans).items()}
    if any(minutes < 0 for minutes in space.values()):
        return None
    order = tuple(order)
    if balance:
        target = remaining // len(spans)
        for index in order:
            _, _, capacity, day = spans[index]
            extra = min(capacity - minimum, space[day], target)
            sizes[index] += extra
            space[day] -= extra
            remaining -= extra
    for index in order:
        _, _, capacity, day = spans[index]
        extra = min(capacity - sizes[index], space[day], remaining)
        sizes[index] += extra
        space[day] -= extra
        remaining -= extra
    return sizes if not remaining else None


def split_groups(free, availability, interval, duration, minimum, limit, *, workload=None, transition=0):
    """Propose bounded, complete groups from early, late and high-capacity spans."""
    zone = get_schedule_timezone()
    allowance = {}
    by_day = defaultdict(list)
    windows = []
    for start, end in free:
        local = start.astimezone(zone)
        day = local.date()
        if day not in allowance:
            allowance[day] = int(workload.available(day)) if workload else duration
        snapped = ceil_to_interval(local.replace(tzinfo=None), interval)
        capacity = min(allowance[day], int((end - start - (snapped - local.replace(tzinfo=None))).total_seconds() // 60))
        if capacity >= minimum:
            span = (start, end, capacity, day)
            windows.append(span)
            by_day[day].append(span)
    counts = range(2, min(limit, duration // minimum, len(windows)) + 1)
    if not counts:
        return []

    largest = sorted(windows, key=lambda span: (-span[2], span[0]))
    spread = [span for row in zip_longest(*by_day.values()) for span in row if span]
    orders = (windows, largest, list(reversed(windows)), spread)
    empty = ScheduleIntervals(())
    geometry = {}
    groups = {}
    gap = timedelta(minutes=transition)

    def placements(spans):
        indexes = range(len(spans))
        sizes_seen = set()
        for order, balance in ((indexes, True), (indexes, False), (reversed(indexes), False)):
            sizes = _block_sizes(spans, duration, minimum, allowance, order, balance=balance)
            if sizes is None or tuple(sizes) in sizes_seen:
                continue
            sizes_seen.add(tuple(sizes))
            block_choices = []
            for (start, end, _, _), size in zip(spans, sizes):
                key = (start, end, size)
                if key not in geometry:
                    choices = candidate_placements({"duration": size}, empty, availability, interval, start, end, start)
                    geometry[key] = (choices[0], choices[-1]) if choices else None
                if geometry[key] is None:
                    break
                block_choices.append(geometry[key])
            if len(block_choices) != len(spans):
                continue
            for alignment in (0, -1):
                group = tuple(options[alignment] for options in block_choices)
                if all(right.start_utc >= left.end_utc + gap for left, right in zip(group, group[1:])):
                    yield group

    for count in counts:
        # Sample groups starting on different dates before spending the budget on
        # nearby variations. Keep most of the choices at lower block counts.
        dates = list(by_day)
        stride = max(1, len(dates) // 8)
        seeds = []
        for day in dates[::stride]:
            ordered = [span for span in windows if span[3] >= day]
            seeds.extend((tuple(ordered[:count]), tuple(islice((span for span in largest if span[3] >= day), count))))
        quota = len(groups) + min(MAX_GROUPS - len(groups), max(4, 2 * (MAX_GROUPS - len(groups)) // (counts.stop - count + 1)))
        seeded = dict.fromkeys(tuple(sorted(spans)) for spans in seeds
                               if len(spans) == count and sum(span[2] for span in spans) >= duration)
        shapes = [placements(spans) for spans in seeded]
        for options in shapes:
            if len(groups) >= quota:
                break
            if group := next(options, None):
                groups[group] = None

        searches = [_feasible_spans(order, count, duration) for order in orders]
        rows = islice(zip_longest(*searches), MAX_COMBINATIONS_PER_BLOCK_COUNT // len(orders))
        for row in rows:
            if len(groups) >= quota:
                break
            for spans in row:
                if spans is not None and spans not in seeded:
                    seeded[spans] = None
                    options = placements(spans)
                    shapes.append(options)
                    if group := next(options, None):
                        groups[group] = None
                    if len(groups) >= quota:
                        break
            # Retain geometry alternatives within each span combination as well.
            if len(groups) >= quota:
                break
            for options in shapes:
                if group := next(options, None):
                    groups[group] = None
                if len(groups) >= quota:
                    break
        if len(groups) < quota:
            for row in zip_longest(*shapes):
                for group in row:
                    if group:
                        groups[group] = None
                    if len(groups) >= quota:
                        break
                if len(groups) >= quota:
                    break
    return list(groups)
