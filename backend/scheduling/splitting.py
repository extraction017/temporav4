from itertools import combinations, islice

from scheduling.core import candidate_placements, ScheduleIntervals


MAX_GROUPS = 36
MAX_COMBINATIONS_PER_BLOCK_COUNT = 120


def split_groups(free, availability, interval, duration, minimum, limit):
    """Propose complete groups in distinct free spans, with bounded placement alternatives."""
    windows = [
        (start, end, int((end - start).total_seconds() // 60)) for start, end in free
        if (end - start).total_seconds() >= minimum * 60
    ]
    capacities = sorted((minutes for _, _, minutes in windows), reverse=True)
    if limit < 2 or not capacities:
        return []
    empty = ScheduleIntervals(())
    geometry = {}
    groups = {}
    for count in range(2, min(limit, duration // minimum, len(windows)) + 1):
        if sum(capacities[:count]) < duration:
            continue
        candidates = combinations(windows, count)
        for spans in islice(candidates, MAX_COMBINATIONS_PER_BLOCK_COUNT):
            minutes = [span[2] for span in spans]
            if sum(minutes) < duration:
                continue
            for pack in (False, True):
                remainder = duration
                block_choices = []
                for index, (start, end, capacity) in enumerate(spans):
                    tail = count - index - 1
                    lower = max(minimum, remainder - sum(minutes[index + 1:]))
                    upper = min(capacity, remainder - tail * minimum)
                    size = upper if pack else max(lower, min(upper, remainder // (tail + 1)))
                    key = (start, end, size)
                    if key not in geometry:
                        geometry[key] = candidate_placements(
                            {"duration": size}, empty, availability, interval, start, end, start,
                        )
                    choices = geometry[key]
                    if not choices:
                        break
                    block_choices.append(choices)
                    remainder -= size
                if remainder:
                    continue
                for alignment in (0, -1):
                    group = tuple(options[alignment] for options in block_choices)
                    groups.setdefault(group, None)
                    if len(groups) == MAX_GROUPS:
                        return list(groups)
    return list(groups)
