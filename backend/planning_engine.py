import hashlib
import json
from collections import defaultdict
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from database import EventConflictError, db
from personalization import WEEKDAYS, derive_profile, read_observations
from project_service import earlier_deadline, project_placement, read_projects
from utils.datetime_utils import (
    allocation_endpoint,
    get_schedule_timezone,
    local_datetime_to_utc as _schedule_instant,
    schedule_now,
)
from scheduling.availability import WeeklyAvailability, interval_minutes
from scheduling.capacity import PlanningCapacity, deadline_capacity
from scheduling.core import (
    Placement, ScheduleIntervals, _preferred_window, accepted_interval_issue, candidate_placements,
    matches_preferred_time, task_time_bounds,
)
from scheduling.optimizer import SEARCH_LIMIT, TaskOptions, optimize, prepare_options
from scheduling.splitting import split_groups
from scheduling.workload import DailyWorkload, accepted_workload_issues, pad_intervals, refine_work_style, validate_workload
from task_recurrences import later_start, pending_occurrences, recurrence_context
from task_service import (
    _allocation_bounds, _allocation_minutes, _future_work, check_block_budget, dependency_state, effort_remaining,
    insert_task, insert_work_block, record_task_fact, record_task_operation, task_state,
)


class PlanRejected(Exception):
    def __init__(self, message, rejected):
        super().__init__(message)
        self.rejected = rejected


REPAIR_BLOCK_LIMIT = 8


def _read_schedule(conn, now=None):
    projects = read_projects(conn)
    rows = conn.execute("""
        SELECT e.*, t.id AS linked_task_id, t.title AS task_title, t.notes AS task_notes,
               t.priority AS task_priority, t.category AS task_category, t.duration AS task_duration,
               t.earliest_start AS task_earliest_start, t.deadline AS task_deadline,
               t.preferred_time AS task_preferred_time, t.status AS task_status,
               t.remaining_minutes AS task_remaining, t.max_blocks AS task_max_blocks,
               t.updated_at AS task_version, t.project_id AS project_id,
               t.occurrence_start AS occurrence_start, t.occurrence_end AS occurrence_end
        FROM events e LEFT JOIN tasks t ON e.task_id = t.id
        ORDER BY e.id
    """)
    events = []
    for row in rows:
        event = db._row_to_dict(row)
        if row["linked_task_id"] is not None:
            for field in ("title", "notes", "priority", "category", "duration", "earliest_start", "deadline"):
                event[field] = row[f"task_{field}"]
            preferred = row["task_preferred_time"]
            event["preferred_time"] = json.loads(preferred) if preferred else None
            event["task_status"] = row["task_status"]
            event["_task_version"] = row["task_version"]
            event["_managed_block"] = row["task_max_blocks"] > 1
            event["duration"] = row["task_remaining"] or row["task_duration"]
            if row["occurrence_end"]:
                event["earliest_start"] = later_start(event["earliest_start"], row["occurrence_start"])
                event["deadline"] = earlier_deadline(event["deadline"], row["occurrence_end"])
            if project := projects.get(row["project_id"]):
                event["deadline"] = earlier_deadline(event["deadline"], project["deadline"])
                event["_project"] = project
        event["_version"] = row["updated_at"]
        events.append(event)
    now = now or schedule_now(preserve_instant=True)
    local_now = _schedule_instant(now).astimezone(get_schedule_timezone()).replace(tzinfo=None)
    tasks = conn.execute("""SELECT * FROM tasks WHERE status = 'open' AND (occurrence_end IS NULL OR occurrence_end > ?)
                         ORDER BY id""", (local_now.isoformat(),))
    for row in tasks:
        project = projects.get(row["project_id"])
        events.append({
            "id": f"task:{row['id']}",
            "task_id": row["id"],
            "title": row["title"],
            "notes": row["notes"],
            "priority": row["priority"],
            "category": row["category"],
            "duration": effort_remaining(dict(row)),
            "max_blocks": row["max_blocks"],
            "min_block_minutes": row["min_block_minutes"],
            "earliest_start": later_start(row["earliest_start"], row["occurrence_start"]),
            "deadline": earlier_deadline(earlier_deadline(row["deadline"], row["occurrence_end"]),
                                         project["deadline"] if project else None),
            "preferred_time": json.loads(row["preferred_time"]) if row["preferred_time"] else None,
            "type": "floating",
            "_unscheduled": True,
            "_version": row["updated_at"],
            **({"_project": project} if project else {}),
        })
    preferences = db._preferences(conn, versioned=True)
    if recurrences := recurrence_context(conn, now):
        preferences["_recurrences"] = recurrences
    return events, preferences


def _plan_id(events, preferences, learning_revision, learned_preferences, dependencies=None):
    snapshot = json.dumps(
        {"events": events, "preferences": preferences, "learning_revision": learning_revision,
         "learned_preferences": learned_preferences, "dependencies": dependencies},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(snapshot.encode("utf-8")).hexdigest()


def _move_signature(moves):
    fields = ("id", "old_start", "old_end", "new_start", "new_end")
    return [{field: move[field] for field in fields} for move in moves]


def _preview_id(snapshot_id, moves, new_allocations, horizon_end):
    preview = json.dumps(
        {
            "snapshot_id": snapshot_id,
            "moves": _move_signature(moves),
            "new_allocations": new_allocations or [],
            "horizon_end": horizon_end,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(preview.encode("utf-8")).hexdigest()


def _minutes(start, end):
    return max(0, int((end - start).total_seconds() / 60))


def _allocation_timestamp(value):
    aware, wall = allocation_endpoint(value)
    return aware.astimezone(timezone.utc), wall



def _planning_inputs(events, preferences, now, horizon_end, *, recovery_ids=None, dependencies=None, released=()):
    now_utc = _schedule_instant(now)
    availability = WeeklyAvailability(preferences)
    active = defaultdict(list)
    invalid_kept = {}
    released_tasks = defaultdict(list)
    dependency_tasks = dependencies.tasks if dependencies else {}
    hard_workload = preferences.get("daily_work_minutes") or preferences.get("transition_minutes")
    workload_issues = accepted_workload_issues([event for event in events if event["id"] not in released], preferences, now_utc)
    for event in events:
        if event.get("work_outcome") != "planned" or event.get("task_status") != "open":
            continue
        try:
            first = _schedule_instant(event["start"])
            last = _schedule_instant(event["end"])
        except ValueError:
            continue
        if last > now_utc:
            task_id = event["task_id"]
            active[task_id].append(_minutes(first, last))
            if event["id"] in released:
                released_tasks[task_id].append(event["id"])
            elif (event.get("_managed_block") or event.get("locked") or task_id in dependency_tasks or hard_workload):
                issue = workload_issues.get(event["id"]) or accepted_interval_issue(
                    first, last, event.get("earliest_start"), event.get("deadline"), now_utc, availability,
                )
                if issue:
                    invalid_kept[task_id] = issue
    anchors = []
    tasks = []
    for event in events:
        if recovery_ids is not None and event.get("task_id") not in recovery_ids:
            if not event.get("_unscheduled"):
                anchors.append(event)
            continue
        if event.get("_unscheduled") and "max_blocks" in event:
            task_id = event["task_id"]
            lengths = active.get(task_id, ())
            if event["max_blocks"] == 1 and lengths and task_id not in invalid_kept:
                continue
            outstanding = event["duration"] - sum(lengths)
            if outstanding <= 0 and task_id not in invalid_kept:
                continue
            minimum = min(event.get("min_block_minutes") or 30, event["duration"])
            event = {**event, "duration": max(0, outstanding), "_minimum_block": minimum,
                     "_retained_issue": invalid_kept.get(task_id),
                     "_existing_blocks": len(lengths),
                     "_available_blocks": event["max_blocks"] - len(lengths)}
        old = None
        if not event.get("_unscheduled"):
            try:
                first, start = _allocation_timestamp(event["start"])
                last, end = _allocation_timestamp(event["end"])
                if last <= first:
                    raise ValueError("Invalid persisted interval")
                old = Placement(start, end, first, last)
            except (TypeError, ValueError):
                anchors.append(event)
                continue
        if (
            event["type"] != "floating" or event.get("locked")
            or event.get("task_status", "open") != "open"
            or old and (event.get("_managed_block") or hard_workload or event.get("task_id") in dependency_tasks)
            and event["id"] not in released
            or old and event.get("_project", {}).get("status", "active") != "active"
            or ("work_outcome" in event and (event["work_outcome"] != "planned" or old.end_utc <= now_utc))
            or old and (old.start_utc <= now_utc < old.end_utc or old.start_utc >= horizon_end)
        ):
            anchors.append(event)
            continue
        try:
            earliest, deadline = task_time_bounds(event.get("earliest_start"), event.get("deadline"), now=now)
        except (TypeError, ValueError):
            earliest, deadline = None, None
        if earliest is not None and earliest >= horizon_end and not old:
            continue
        duration = _minutes(old.start_utc, old.end_utc) if old else event["duration"]
        counts = (event["id"] not in released or (
            event["id"] == released_tasks[event["task_id"]][0] and event["duration"] == sum(active[event["task_id"]])
        ))
        tasks.append(TaskOptions(event, old, earliest, deadline, duration, counts_task=counts))

    maximum = preferences.get("daily_work_minutes")
    workload = DailyWorkload(maximum, anchors) if maximum else None
    anchors = pad_intervals(anchors, preferences.get("transition_minutes"))
    capacity = PlanningCapacity(preferences, anchors, now, horizon_end, workload=workload)
    occupied = ScheduleIntervals(anchors)
    geometry = {}
    group_geometry = {}
    decisions = defaultdict(list)
    if dependency_tasks:
        for item in tasks:
            if item.task.get("task_id") in dependency_tasks:
                decisions[item.task["task_id"]].append(item.task["id"])
    rules = dependencies.planning_rules(decisions, invalid_kept) if dependency_tasks else {}
    for item in tasks:
        task = item.task
        if task.get("_retained_issue"):
            continue
        if task.get("_project", {}).get("status", "active") != "active":
            continue
        if task.get("task_id") in rules:
            task_id = task["task_id"]
            earliest, required, blocked = rules[task_id]
            if blocked:
                continue
            if earliest and item.earliest:
                item.earliest = max(earliest, item.earliest)
            item.prerequisites = tuple((key, until) for other, until in required.items() for key in decisions[other])
            item.final_kept = max((end for _, end in dependencies.blocks[task_id]), default=None)
        if item.earliest is not None and (item.old or task.get("max_blocks", 1) == 1
                                         or (task["_available_blocks"] > 0 and item.duration >= task["_minimum_block"])):
            latest = min(item.deadline or horizon_end, horizon_end)
            key = (item.duration, item.earliest, latest)
            if key not in geometry:
                excluded = set()
                placements = candidate_placements(
                    {"duration": item.duration}, occupied, capacity.availability,
                    preferences["round_to_minutes"], item.earliest, latest, now, diagnostics=excluded,
                )
                geometry[key] = (tuple(placements), bool(excluded))
            item.placements, item.ambiguous_endpoint = geometry[key]
            if task.get("_available_blocks", 1) > 1:
                group_key = (*key, task["_minimum_block"], task["_available_blocks"])
                if group_key not in group_geometry:
                    group_geometry[group_key] = tuple(split_groups(
                        capacity.free_between(item.earliest, latest), capacity.availability,
                        preferences["round_to_minutes"], item.duration, task["_minimum_block"],
                        task["_available_blocks"], workload=workload,
                        transition=preferences.get("transition_minutes", 0),
                    ))
                item.groups = group_geometry[group_key]
        old = item.old
        if old and old.end_utc <= horizon_end and old not in item.placements:
            # Previously accepted manual allocations can be off-grid.
            try:
                _allocation_bounds(
                    {**task, "duration": item.duration},
                    old.start, old.end, preferences, (), now,
                )
            except ValueError:
                continue
            if (not occupied.overlaps(old.start_utc, old.end_utc)
                    and (not item.earliest or old.start_utc >= item.earliest)):
                item.placements = (old, *item.placements)
    return tasks, capacity


def _explain_failure(item, capacity, horizon_end, short_tasks, exhausted, existing_kept, held, comparison_only):
    latest = min(item.deadline or horizon_end, horizon_end)
    windows = capacity.free_between(item.earliest, latest) if item.earliest is not None else []
    free = interval_minutes(windows)
    longest = max((interval_minutes([window]) for window in windows), default=0)
    if not capacity.valid:
        code, reason = "invalid_occupancy", "An existing calendar interval could not be validated."
    elif problem := item.task.get("_retained_issue"):
        code, reason = "invalid_kept_blocks", problem
    elif item.task.get("_project", {}).get("status", "active") != "active":
        project = item.task["_project"]
        code, reason = "project_inactive", f"{project['title']} is {project['status']}."
    elif capacity.workload and item.options and not any(capacity.workload.admit({}, option.blocks) is not None
                                                        for option in item.options):
        code, reason = "daily_work_limit", "No eligible placement fits within the remaining daily work limit."
    elif item.task.get("_available_blocks") == 0:
        code, reason = "block_limit", "The accepted blocks reach the block limit before covering all remaining work."
    elif item.earliest is None or item.duration <= 0:
        code, reason = "invalid_requirements", "Check the task's start time, deadline or duration."
    elif item.earliest >= latest:
        code, reason = "time_bounds", "No time remains between the earliest start and the deadline or planning limit."
    elif not item.options and not free and not capacity.has_availability(item.earliest, latest):
        code, reason = "outside_availability", "Weekly availability and protected sleep leave no time in this task's window."
    elif not item.options and free < item.duration:
        code, reason = "insufficient_time", f"Only {int(free)} full minutes free in the task's time window."
    elif not item.options and item.task.get("max_blocks", 1) > 1:
        code, reason = "split_unplaced", "The search found no complete placement within this task's block limits."
    elif not item.options and longest < item.duration:
        code, reason = "fragmented", f"No uninterrupted {item.duration}-minute block in the task's time window."
    elif not item.options and item.ambiguous_endpoint:
        code, reason = "ambiguous_endpoint", "A repeated local hour makes the start or end ambiguous."
    elif not item.options:
        code, reason = "start_grid", "No start on the scheduling interval fits this task's time window."
    elif held:
        code, reason = "kept_time_conflict", f"{held} keeps its existing time in this option."
    elif comparison_only:
        code, reason = "unchanged_calendar", "This option leaves the task at its current status."
    elif item.task["id"] in short_tasks:
        code, reason = "deadline_capacity", "Work competing for this time window exceeds its available capacity."
    elif exhausted:
        code, reason = "search_limited", "The search reached its limit before finding a compatible placement."
    else:
        code, reason = "competing_work", "The eligible times conflict with work placed or kept in this plan."
    return {
        "id": item.task["id"], "task_id": item.task.get("task_id"), "title": item.task["title"],
        "code": code, "reason": reason, "duration": item.duration,
        "free_minutes": free, "longest_free_minutes": longest, "candidate_count": len(item.options),
        "existing_kept": existing_kept or bool(item.task.get("_existing_blocks")),
    }


def _plan_details(tasks, capacity, risks, chosen, exhausted, now, horizon_end,
                  *, pinned=False, comparison_only=False, personalized=None, dependencies=None, recovery_ids=None,
                  released=()):
    now_utc = _schedule_instant(now)
    short_tasks = {
        task_id for risk in risks if risk["additional_minutes_lower_bound"] > 0
        for task_id in risk["affected_ids"]
    }
    moves, allocations, failures, retained, flexible = [], [], [], [], []
    pinned_times = [
        (item.task["title"], item.retained_mask) for item in tasks if item.can_keep
        and (option := chosen.get(item.task["id"])) and option.placement == item.old
    ] if pinned else []
    scheduled_minutes = movement_seconds = kept = deadlines = high_deadlines = retained_demand = 0
    preference_count = preference_matches = 0
    issues = {}
    if dependencies and dependencies.edges:
        proposed = defaultdict(list)
        for item in tasks:
            if item.task.get("task_id") in dependencies.tasks and (selected := chosen.get(item.task["id"])):
                proposed[item.task["task_id"]].extend((block.start_utc, block.end_utc) for block in selected.blocks)
        issues = dependencies.project(proposed)[1]
    for item in tasks:
        task = item.task
        selected = chosen.get(task["id"])
        issue = issues.pop(task.get("task_id"), None)
        if selected is None:
            existing_kept = bool(item.old and item.old.end_utc > now_utc)
            if existing_kept:
                retained.append(task)
                retained_demand += item.duration
            held = next((title for title, mask in pinned_times
                         if item.options and all(option.mask & mask for option in item.options)), None)
            failure = _explain_failure(
                item, capacity, horizon_end, short_tasks, exhausted, existing_kept, held, comparison_only,
            )
            if issue:
                failure.update(code="unresolved_prerequisite", reason=issue,
                               existing_kept=existing_kept or bool(dependencies.blocks[task["task_id"]]))
            if task.get("_retained_issue"):
                failure["existing_kept"] = True
            if key := task.get("occurrence_key"):
                failure.update(occurrence_key=key, recurrence_id=task["recurrence_id"])
            failures.append(failure)
            continue
        placement = selected.placement
        scheduled_minutes += item.duration
        due = item.counts_task and item.deadline is not None and item.deadline <= horizon_end
        deadlines += due
        high_deadlines += due and task["priority"] == "high"
        has_preference = _preferred_window(task.get("preferred_time")) is not None
        preference_count += has_preference
        preference_matches += selected.score.preferred
        details = {
            "title": task["title"], "task_id": task.get("task_id"),
            "new_start": placement.start.isoformat(), "new_end": placement.end.isoformat(),
        }
        if task.get("_unscheduled"):
            code, reason = None, None
            if len(selected.blocks) > 1:
                code, reason = "split_work", f"Fits the remaining effort in {len(selected.blocks)} work blocks."
            elif len(item.options) == 1:
                code, reason = "unique_start", "Only one start fits this task's time window."
            if has_preference and not selected.score.preferred:
                code, reason = "outside_preferred_time", "Fits the hard time limits, outside the preferred start window."
            if personalized and (preference := personalized.get(task["id"])):
                preference_code, explanation = preference
                if reason:
                    reason = f"{reason} {explanation}"
                else:
                    code, reason = preference_code, explanation
            if key := task.get("occurrence_key"):
                details["occurrence_key"] = key
                details["recurrence_id"] = task["recurrence_id"]
                details["occurrence_start"] = task["earliest_start"]
            allocations.extend({
                **details, "new_start": block.start.isoformat(), "new_end": block.end.isoformat(),
                "code": code, "reason": reason,
            } for block in selected.blocks)
            continue
        flexible.append(task)
        if placement == item.old:
            kept += 1
            continue
        movement_seconds -= selected.score.movement_seconds
        conflict = next((
            other.task["title"] for other in tasks if other.task["id"] != task["id"]
            and (choice := chosen.get(other.task["id"])) and choice.mask & item.retained_mask
        ), None)
        if not item.can_keep:
            code, reason = "previous_ineligible", "The previous time falls outside current scheduling constraints."
        elif conflict:
            code, reason = "previous_time_used", f"{conflict} uses part of the previous time in this proposal."
        else:
            code, reason = "selected_move", "This move is part of the selected combination of placements."
        moves.append({
            **details, "id": task["id"], "old_start": task["start"], "old_end": task["end"],
            "code": code, "reason": reason,
        })

    for task_id, reason in issues.items():
        if dependencies.blocks[task_id] and (recovery_ids is None or task_id in recovery_ids):
            failures.append({"id": f"task:{task_id}", "task_id": task_id, "title": dependencies.tasks[task_id]["title"],
                             "code": "unresolved_prerequisite", "reason": reason, "existing_kept": True})
    retained_ids = {task["id"] for task in retained}
    demand = [item for item in tasks if item.task["id"] not in retained_ids]
    durations = [item.duration for item in demand]
    # Longer tasks cannot use even a gap spanning the complete horizon.
    max_duration = int((horizon_end - now_utc).total_seconds() // 60) + 1
    summary = capacity.summarize(
        flexible, timedelta(minutes=min(min(durations, default=0), max_duration)),
        (block for option in chosen.values() for block in option.blocks), retained,
    )
    summary["demand_minutes"] = sum(durations)
    summary["retained_task_demand_minutes"] = retained_demand
    summary["deadline_demand_minutes"] = sum(
        item.duration for item in demand if item.deadline is not None and item.deadline <= horizon_end
    )
    if not released and (recovery_ids is not None or capacity.workload or capacity.transition):
        summary["protects_accepted_work"] = True
    return {
        "moves": moves, "new_allocations": allocations, "infeasible": failures,
        "capacity": summary, "search_budget_exhausted": exhausted, "comparison_only": comparison_only,
        "metrics": {
            "scheduled_tasks": sum(item.counts_task and item.task["id"] in chosen for item in tasks),
            "unscheduled_tasks": len(failures),
            "scheduled_minutes": scheduled_minutes, "deadlines_met": deadlines,
            "high_priority_deadlines_met": high_deadlines, "kept_allocations": kept,
            "changed_allocations": len(moves), "movement_minutes": movement_seconds / 60,
            "preferred_starts": preference_matches, "tasks_with_preferences": preference_count,
        },
    }


def _prefer_learned_times(tasks, chosen, preferences, dependency_tasks, workload=None):
    periods, weekdays = preferences
    occupied = 0
    eligible = []
    for item in tasks:
        task = item.task
        option = chosen.get(task["id"])
        occupied |= option.mask if option else item.retained_mask
        if option and task.get("_unscheduled") and task.get("task_id") not in dependency_tasks:
            category = task.get("category")
            period = periods.get(category) if not _preferred_window(task.get("preferred_time")) else None
            weekday = weekdays.get(category)
            if period or weekday:
                eligible.append((item, option, period, weekday))

    personalized = {}
    for item, original, period, weekday in eligible:
        window = _preferred_window(period["window"]) if period else None

        def matches(option):
            return (bool(window) and all(matches_preferred_time(block.start, window) for block in option.blocks),
                    bool(weekday) and all(block.start.weekday() == weekday["weekday"] for block in option.blocks))

        best, best_match = original, matches(original)
        full_match = int(bool(period)) + int(bool(weekday))
        if sum(best_match) == full_match:
            continue
        reserved = occupied ^ original.mask
        booked = workload.load(tuple(block for key, option in chosen.items() if key != item.task["id"]
                                    for block in option.blocks)) if workload else None
        for option in item.options:
            if option.score != original.score or option.mask & reserved:
                continue
            matched = matches(option)
            if sum(matched) > sum(best_match) and (not workload or workload.admit(booked, option.blocks) is not None):
                best, best_match = option, matched
                if sum(best_match) == full_match:
                    break
        if best is not original:
            task_id = item.task["id"]
            chosen[task_id] = best
            occupied = reserved | best.mask
            explanation = []
            if best_match[0]:
                explanation.append(f"Matches {period['count']} previous choices for {period['period']} work.")
            if best_match[1]:
                explanation.append(f"Matches {weekday['count']} previous choices for {WEEKDAYS[weekday['weekday']]} work.")
            personalized[task_id] = ("learned_time", " ".join(explanation))
    return personalized


def _repair_candidates(events, preferences, result, dependencies, now, horizon_end, recovery_ids):
    problems = {issue["id"] for issue in result["infeasible"]}
    if not problems:
        return set()
    targets = [event for event in events if event["id"] in problems and event.get("_unscheduled")]
    windows = [(
        max(now, _schedule_instant(task["earliest_start"])) if task.get("earliest_start") else now,
        min(horizon_end, _schedule_instant(task["deadline"])) if task.get("deadline") else horizon_end,
    ) for task in targets if task.get("_project", {}).get("status", "active") == "active"]
    affected = {issue.get("task_id") for issue in result["infeasible"]}
    linked = {task.get("task_id") for task in targets}
    if dependencies:
        for task_id in reversed(dependencies.order):
            if task_id in affected or task_id in linked:
                linked.update(dependencies.edges.get(task_id, ()))
        for task_id in dependencies.order:
            if linked.intersection(dependencies.edges.get(task_id, ())):
                linked.add(task_id)
    hard_workload = preferences.get("daily_work_minutes") or preferences.get("transition_minutes")
    gap = timedelta(minutes=preferences.get("transition_minutes", 0))
    zone = get_schedule_timezone()
    accepted = defaultdict(int)
    if cap := preferences.get("daily_work_minutes"):
        for event in events:
            if event.get("work_outcome") == "planned" and event.get("task_status") == "open":
                start, end = map(_schedule_instant, (event["start"], event["end"]))
                if end > now:
                    accepted[event["task_id"]] += _minutes(start, end)
    candidates = []
    for event in events:
        task_id = event.get("task_id")
        if (task_id is None or recovery_ids is not None and task_id not in recovery_ids
                or event.get("work_outcome") != "planned" or event.get("locked")
                or event.get("task_status") != "open"
                or event.get("_project", {}).get("status", "active") != "active"
                or not (event.get("_managed_block") or hard_workload or dependencies and task_id in dependencies.tasks)):
            continue
        start, end = map(_schedule_instant, (event["start"], event["end"]))
        if not now < start < horizon_end:
            continue
        if cap and accepted[task_id] > cap:
            earliest, deadline = task_time_bounds(event.get("earliest_start"), event.get("deadline"),
                                                  now=now, horizon_end=horizon_end)
            if earliest.astimezone(zone).date() == (deadline - timedelta(microseconds=1)).astimezone(zone).date():
                continue
        if task_id in affected:
            rank = 0
        elif any(begin < end + gap and start - gap < finish for begin, finish in windows):
            rank = 1
        elif task_id in linked or (preferences.get("daily_work_minutes") and any(
            begin.astimezone(zone).date() <= start.astimezone(zone).date() <= finish.astimezone(zone).date()
            for begin, finish in windows
        )):
            rank = 2
        else:
            continue
        candidates.append((rank, start, event["id"]))
    return {key for _, _, key in sorted(candidates)[:REPAIR_BLOCK_LIMIT]}


def _calendar_quality(events, preferences, result, dependencies, now, horizon_end):
    """Compare complete schedules, including accepted work omitted from search decisions."""
    moves = {move["id"]: move for move in result["moves"]}
    changed = set(moves)
    final = []
    for event in events:
        if event.get("_unscheduled"):
            continue
        if move := moves.get(event["id"]):
            event = {**event, "start": move["new_start"], "end": move["new_end"]}
        final.append(event)
    for index, allocation in enumerate(result["new_allocations"]):
        key = f"proposal:{index}"
        changed.add(key)
        final.append({"id": key, "type": "floating", "work_outcome": "planned", "task_status": "open",
                      "task_id": allocation["task_id"], "occurrence_key": allocation.get("occurrence_key"),
                      "start": allocation["new_start"], "end": allocation["new_end"]})
    definitions = {event["id"]: event for event in events if event.get("_unscheduled")}
    availability = WeeklyAvailability(preferences)
    issues = accepted_workload_issues(final, preferences, now)
    minutes = defaultdict(int)
    invalid = set()
    for event in final:
        key = event.get("occurrence_key") or f"task:{event.get('task_id')}"
        if key not in definitions or event.get("work_outcome") != "planned":
            continue
        start, end = map(_schedule_instant, (event["start"], event["end"]))
        if end <= now:
            continue
        task = definitions[key]
        if event["id"] in issues or accepted_interval_issue(
            start, end, task.get("earliest_start"), task.get("deadline"), now, availability,
        ):
            invalid.add(key)
        minutes[key] += _minutes(start, end)
    dependency_problems = dependencies.with_calendar(final, now, preferences).project()[1] if dependencies else {}
    invalid.update(f"task:{key}" for key in dependency_problems)
    covered = [task for key, task in definitions.items() if key not in invalid and minutes[key] == task["duration"]]
    zone = get_schedule_timezone()
    due = defaultdict(lambda: [0, 0])
    for task in definitions.values():
        if task.get("deadline") and (deadline := _schedule_instant(task["deadline"])) <= horizon_end:
            due[deadline.astimezone(zone).date()]
    for task in covered:
        if task.get("deadline") and (deadline := _schedule_instant(task["deadline"])) <= horizon_end:
            counts = due[deadline.astimezone(zone).date()]
            counts[0] += task["priority"] == "high"
            counts[1] += 1
    result_quality = (
        tuple(due[day] for day in sorted(due)), len(covered), sum(task["priority"] == "high" for task in covered),
        sum(task["priority"] == "medium" for task in covered), -sum(bool(minutes[key]) for key in invalid),
        -sum(move["old_start"][:10] != move["new_start"][:10] for move in moves.values()), -len(moves),
        -result["metrics"]["movement_minutes"], sum(task["duration"] for task in covered),
    )
    return result_quality, invalid, bool(changed & issues.keys())


def _build_plan(events, preferences, horizon_days, now, search_limit=SEARCH_LIMIT, include_alternatives=True,
                *, learned_preferences=None, recovery_ids=None, dependencies=None):
    local_now = _schedule_instant(now).astimezone(get_schedule_timezone())
    horizon_end = (local_now.replace(second=0, microsecond=0) + timedelta(days=horizon_days)).astimezone(timezone.utc)
    if recovery_ids is None and (recurrences := preferences.get("_recurrences")):
        occurrences = pending_occurrences(recurrences["rules"], set(recurrences["keys"]), now, horizon_end)
        events = [*events, *occurrences.values()]
    tasks, capacity = _planning_inputs(events, preferences, now, horizon_end, recovery_ids=recovery_ids,
                                       dependencies=dependencies)
    prepare_options(tasks, horizon_end, transition=preferences.get("transition_minutes", 0))
    risks = deadline_capacity(tasks, capacity, horizon_end)
    chosen, exhausted = optimize(tasks, limit=search_limit, workload=capacity.workload)
    dependency_tasks = dependencies.tasks if dependencies else {}
    def refine(options, inputs=tasks, limits=capacity):
        learned = _prefer_learned_times(inputs, options, learned_preferences, dependency_tasks, limits.workload) if learned_preferences else {}
        after_learning = {key: options[key] for key in learned}
        style = refine_work_style(inputs, events, options, preferences, dependency_tasks, limits.workload,
                                  _schedule_instant(now), horizon_end, search_limit)
        return {**{key: reason for key, reason in learned.items() if options[key] is after_learning[key]}, **style}

    personalized = refine(chosen)
    result = _plan_details(tasks, capacity, risks, chosen, exhausted, now, horizon_end, personalized=personalized,
                           dependencies=dependencies, recovery_ids=recovery_ids)
    alternatives = []
    if include_alternatives and result["moves"]:
        has_valid_move = any(item.can_keep and (option := chosen.get(item.task["id"]))
                             and option.placement != item.old for item in tasks)
        if has_valid_move:
            pinned = [
                replace(item, options=[option for option in item.options if option.placement == item.old])
                if item.can_keep else item for item in tasks
            ]
            other, limited = optimize(pinned, limit=search_limit // 2, workload=capacity.workload)
            if other.keys() != chosen.keys() and any(
                item.task["id"] in other and other[item.task["id"]].placement != item.old for item in tasks
            ):
                personalized = refine(other)
                alternative = _plan_details(tasks, capacity, risks, other, limited, now, horizon_end, pinned=True,
                                            personalized=personalized, dependencies=dependencies, recovery_ids=recovery_ids)
                if alternative["metrics"]["changed_allocations"] < result["metrics"]["changed_allocations"]:
                    alternatives.append({**alternative, "label": "Fewer moves"})
        if not alternatives:
            current = {
                item.task["id"]: next(option for option in item.options if option.placement == item.old)
                for item in tasks if item.can_keep
                and not any(item.retained_mask & other.retained_mask for other in tasks if other is not item)
            }
            if current.keys() != chosen.keys():
                alternative = _plan_details(
                    tasks, capacity, risks, current, False, now, horizon_end,
                    pinned=True, comparison_only=True, dependencies=dependencies, recovery_ids=recovery_ids,
                )
                alternatives.append({**alternative, "label": "Keep current calendar"})
    now_utc = _schedule_instant(now)
    released = _repair_candidates(events, preferences, result, dependencies, now_utc, horizon_end, recovery_ids)
    if released:
        fixed = [event for event in events if event["id"] not in released]
        projected = dependencies.with_calendar(fixed, now, preferences) if dependencies else None
        repair_tasks, repair_capacity = _planning_inputs(
            events, preferences, now, horizon_end, recovery_ids=recovery_ids, dependencies=projected, released=released,
        )
        prepare_options(repair_tasks, horizon_end, transition=preferences.get("transition_minutes", 0))
        repaired, limited = optimize(repair_tasks, limit=search_limit // 2, workload=repair_capacity.workload, required=released)
        if released <= repaired.keys():
            repair_risks = deadline_capacity(repair_tasks, repair_capacity, horizon_end)
            repair = _plan_details(
                repair_tasks, repair_capacity, repair_risks, repaired, limited, now, horizon_end,
                personalized=refine(repaired, repair_tasks, repair_capacity), dependencies=projected,
                recovery_ids=recovery_ids, released=released,
            )
            previous_quality, previous_issues, _ = _calendar_quality(events, preferences, result, dependencies, now_utc, horizon_end)
            quality, issues, invalid_change = _calendar_quality(events, preferences, repair, dependencies, now_utc, horizon_end)
            touched = {f"task:{move['task_id']}" for move in repair["moves"] if move["task_id"] is not None}
            touched.update(allocation.get("occurrence_key") or f"task:{allocation['task_id']}"
                           for allocation in repair["new_allocations"])
            if quality > previous_quality and not (invalid_change or issues & touched or issues - previous_issues):
                actionable = bool(result["moves"] or result["new_allocations"])
                baseline = {**result, "label": "Fewer moves" if actionable else "Keep current calendar",
                            "comparison_only": not actionable}
                alternatives = [baseline] if include_alternatives and len(result["moves"]) < len(repair["moves"]) else []
                result, risks = repair, repair_risks
        if limited:
            result["search_budget_exhausted"] = True
    return {
        **result, "label": "Plan remaining work" if recovery_ids is not None else "Prioritize task fit",
        "alternatives": alternatives,
        "task_count": result["metrics"]["scheduled_tasks"] + result["metrics"]["unscheduled_tasks"], "horizon_days": horizon_days,
        "horizon_end": horizon_end.isoformat(), "deadline_risks": risks,
    }


def plan_tasks(horizon_days=14, now=None, *, include_alternatives=True, recovery_ids=None):
    now = now or schedule_now(preserve_instant=True)
    with db.get_connection() as conn:
        conn.execute("BEGIN")
        events, preferences = _read_schedule(conn, now)
        observations = read_observations(conn)
        dependencies = dependency_state(conn, now, preferences=preferences, events=events)
    if recovery_ids is not None:
        open_tasks = {event["task_id"] for event in events if event.get("_unscheduled")}
        recovery_ids = set(recovery_ids)
        if not recovery_ids <= open_tasks:
            raise ValueError("Select open tasks to plan their remaining work")
        finished, _ = dependencies.project()
        for task_id in reversed(dependencies.order):
            if task_id in recovery_ids:
                recovery_ids.update(other for other in dependencies.edges.get(task_id, ())
                                    if other in open_tasks and other not in finished)
        for task_id in dependencies.order:
            if task_id in open_tasks and recovery_ids.intersection(dependencies.edges.get(task_id, ())):
                recovery_ids.add(task_id)
    profile = derive_profile(observations, now)
    preferences_for_times = (profile["preferred_periods"], profile["preferred_weekdays"])
    learned_preferences = preferences_for_times if any(preferences_for_times) else None
    result = _build_plan(events, preferences, horizon_days, now, include_alternatives=include_alternatives,
                         learned_preferences=learned_preferences, recovery_ids=recovery_ids, dependencies=dependencies)
    dependency_snapshot = (dependencies.edges, dependencies.tasks) if dependencies.edges else None
    snapshot_id = _plan_id(events, preferences, observations[-1], learned_preferences, dependency_snapshot)
    horizon_end = result["horizon_end"]
    pending = []
    for plan in [result, *result["alternatives"]]:
        plan_id = _preview_id(snapshot_id, plan["moves"], plan["new_allocations"], horizon_end)
        plan["plan_id"] = plan_id
        if plan["moves"] or plan["new_allocations"]:
            pending.append((plan_id, snapshot_id, json.dumps({
                "moves": _move_signature(plan["moves"]),
                "new_allocations": plan["new_allocations"],
                "horizon_end": horizon_end,
            }, sort_keys=True)))
    if pending:
        with db.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current_events, current_preferences = _read_schedule(conn, now)
            current_dependencies = dependency_state(conn, now, preferences=current_preferences, events=current_events)
            current_snapshot = (current_dependencies.edges, current_dependencies.tasks) if current_dependencies.edges else None
            if _plan_id(current_events, current_preferences, read_observations(conn)[-1], learned_preferences,
                        current_snapshot) == snapshot_id:
                conn.execute("DELETE FROM planning_previews WHERE snapshot_id != ?", (snapshot_id,))
                conn.executemany(
                    "INSERT OR REPLACE INTO planning_previews (plan_id, snapshot_id, moves_json) VALUES (?, ?, ?)",
                    pending,
                )
    return result


def _validate_moves(events, preferences, moves, now, horizon_end=None):
    by_id = {event["id"]: event for event in events}
    updates = []
    rejected = []
    seen = set()
    now_utc = _schedule_instant(now)

    for move in moves:
        event_id = move["id"]
        if event_id in seen:
            rejected.append(event_id)
            continue
        seen.add(event_id)
        event = by_id.get(event_id)
        if (not event or event["type"] != "floating" or event.get("locked")
                or event.get("work_outcome", "planned") != "planned"
                or event.get("task_status", "open") != "open"
                or event.get("_project", {}).get("status", "active") != "active"):
            rejected.append(event_id)
            continue

        try:
            old_start = _schedule_instant(move["old_start"])
            old_end = _schedule_instant(move["old_end"])
            start_utc, start = _allocation_timestamp(move["new_start"])
            end_utc, end = _allocation_timestamp(move["new_end"])
            current_start = _schedule_instant(event["start"])
            current_end = _schedule_instant(event["end"])
        except (TypeError, ValueError, EventConflictError):
            rejected.append(event_id)
            continue
        if (
            old_start != current_start
            or old_end != current_end
            or end_utc <= start_utc
            or start_utc < now_utc
            or current_start <= now_utc
            or horizon_end is not None and current_start >= horizon_end
            or start_utc == current_start and end_utc == current_end
        ):
            rejected.append(event_id)
            continue

        task = {**event, "duration": _minutes(current_start, current_end)}
        try:
            _allocation_bounds(task, start, end, preferences, (), now,
                               horizon_end=horizon_end, automatic=horizon_end is not None)
        except ValueError:
            rejected.append(event_id)
            continue
        updates.append({
            "id": event_id,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "parsed_start": start_utc,
            "parsed_end": end_utc,
        })

    moving_ids = {update["id"] for update in updates}
    for update in updates:
        for event in events:
            if event["id"] in moving_ids:
                continue
            if event.get("_unscheduled"):
                continue
            try:
                start = _schedule_instant(event["start"])
                end = _schedule_instant(event["end"])
            except (TypeError, ValueError):
                rejected.append(update["id"])
                break
            if update["parsed_start"] < end and update["parsed_end"] > start:
                rejected.append(update["id"])
                break

    for index, update in enumerate(updates):
        if any(
            update["parsed_start"] < other["parsed_end"]
            and update["parsed_end"] > other["parsed_start"]
            for other in updates[index + 1:]
        ):
            rejected.append(update["id"])
            rejected.extend(
                other["id"]
                for other in updates[index + 1:]
                if update["parsed_start"] < other["parsed_end"]
                and update["parsed_end"] > other["parsed_start"]
            )

    if rejected:
        return None, sorted(set(rejected))
    for update in updates:
        update.pop("parsed_start")
        update.pop("parsed_end")
    return updates, []


def apply_plan(plan_id, moves, new_allocations=None, now=None):
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        now = now or schedule_now(preserve_instant=True)
        events, preferences = _read_schedule(conn, now)
        preview = conn.execute(
            "SELECT snapshot_id, moves_json FROM planning_previews WHERE plan_id = ?",
            (plan_id,),
        ).fetchone()
        observations = read_observations(conn)
        profile = derive_profile(observations, now)
        times = (profile["preferred_periods"], profile["preferred_weekdays"])
        dependencies = dependency_state(conn, now, preferences=preferences, events=events)
        dependency_snapshot = (dependencies.edges, dependencies.tasks) if dependencies.edges else None
        snapshot_id = _plan_id(events, preferences, observations[-1], times if any(times) else None, dependency_snapshot)
        if not preview or preview["snapshot_id"] != snapshot_id:
            raise PlanRejected("The preview is stale; create a new preview", [
                move.get("id") for move in moves
            ])

        stored = json.loads(preview["moves_json"])
        if not isinstance(stored, dict) or "horizon_end" not in stored or plan_id != _preview_id(
            snapshot_id, stored["moves"], stored["new_allocations"], stored["horizon_end"]
        ):
            raise PlanRejected("The preview is stale; create a new preview", [
                move.get("id") for move in moves
            ])
        expected_moves = stored["moves"]
        expected_allocations = stored["new_allocations"]
        horizon_end = _schedule_instant(stored["horizon_end"])

        try:
            submitted_signature = _move_signature(moves)
        except (KeyError, TypeError):
            submitted_signature = None
        submitted_allocations = new_allocations or []
        if submitted_signature != expected_moves or submitted_allocations != expected_allocations:
            raise PlanRejected("The preview changes were modified; create a new preview", [
                move.get("id") for move in moves
            ])

        updates, rejected = _validate_moves(events, preferences, moves, now, horizon_end)
        if rejected:
            raise PlanRejected("The proposed schedule is no longer valid", rejected)

        moving_ids = {update["id"] for update in updates}
        static_events = [
            event for event in events
            if event["id"] not in moving_ids and not event.get("_unscheduled")
        ]
        stationary_count = len(static_events)
        validated_allocations = []
        block_lengths = {}
        task_requirements = {}
        before_states = {}
        fact_ids = []
        tasks = {}
        recurrences = preferences.get("_recurrences") or {"rules": [], "keys": []}
        occurrences = pending_occurrences(recurrences["rules"], set(recurrences["keys"]), now, horizon_end) if any(
            allocation.get("occurrence_key") for allocation in expected_allocations
        ) else {}
        for allocation in expected_allocations:
            key = allocation.get("occurrence_key")
            identity = key or allocation.get("task_id")
            if identity not in tasks:
                if key:
                    occurrence = occurrences.get(key)
                    if not occurrence:
                        raise PlanRejected("This recurring occurrence is no longer available", [key])
                    task_id = insert_task(conn, occurrence, occurrence=occurrence)
                    before_states["task", task_id] = {"task": None, "allocations": []}
                    facts = task_state(conn, task_id)["task"]
                    fact_ids.append(record_task_fact(conn, task_id, "create", facts))
                else:
                    task_id = identity
                tasks[identity] = conn.execute(
                    "SELECT * FROM tasks WHERE id = ? AND status = 'open'", (task_id,),
                ).fetchone()
            task = tasks[identity]
            if not task:
                raise PlanRejected("A proposed task allocation is no longer valid", [
                    allocation.get("task_id")
                ])
            try:
                task_data = project_placement(conn, dict(task))
                task_requirements[task["id"]] = effort_remaining(task_data)
                start = _allocation_timestamp(allocation["new_start"])
                end = _allocation_timestamp(allocation["new_end"])
                length = _minutes(start[0], end[0])
                if task["id"] not in block_lengths:
                    blocks = task_state(conn, task["id"])["allocations"]
                    block_lengths[task["id"]] = [_allocation_minutes(block) for block in _future_work(blocks, now)]
                block_lengths[task["id"]].append(length)
                check_block_budget(task_data, block_lengths[task["id"]])
                _allocation_bounds(
                    {**task_data, "duration": length}, start[1], end[1], preferences, static_events, now,
                    horizon_end=horizon_end, automatic=True,
                )
            except (TypeError, ValueError, EventConflictError):
                raise PlanRejected("A proposed task allocation is invalid", [
                    allocation.get("task_id")
                ]) from None
            validated_allocations.append((allocation, task, start, end, length))
            static_events.append({
                "id": f"task:{task['id']}",
                "type": "floating", "work_outcome": "planned",
                "start": start[1].isoformat(),
                "end": end[1].isoformat(),
            })
        if incomplete := [task_id for task_id, lengths in block_lengths.items()
                          if sum(lengths) != task_requirements[task_id]]:
            raise PlanRejected("The proposal no longer covers the remaining effort", incomplete)

        final_intervals = [
            (update["id"], _schedule_instant(update["start"]), _schedule_instant(update["end"]))
            for update in updates
        ] + [
            (f"task:{task['id']}", start[0], end[0])
            for _, task, start, end, _ in validated_allocations
        ]
        for index, (identity, start, end) in enumerate(final_intervals):
            if any(
                start < other_end and end > other_start
                for _, other_start, other_end in final_intervals[index + 1:]
            ):
                raise PlanRejected("The proposed final schedule contains a conflict", [
                    item[0] for item in final_intervals
                ])
            if preferences.get("daily_work_minutes") or preferences.get("transition_minutes"):
                others = static_events[:stationary_count] + [
                    {"type": "floating", "work_outcome": "planned", "start": begin, "end": finish}
                    for other_index, (_, begin, finish) in enumerate(final_intervals) if other_index != index
                ]
                try:
                    validate_workload(start, end, preferences, others)
                except ValueError as error:
                    raise PlanRejected(str(error), [identity]) from None

        for update in updates:
            row = dict(conn.execute(
                "SELECT * FROM events WHERE id = ?", (update["id"],)
            ).fetchone())
            task_id = row["task_id"]
            key = ("task", task_id) if task_id is not None else ("event", row["id"])
            if key not in before_states:
                before_states[key] = task_state(conn, task_id) if task_id is not None else {
                    "task": None, "allocations": [row],
                }
            if task_id is not None:
                before = before_states[key]
                if not before["task"] or before["task"]["status"] != "open":
                    raise PlanRejected("A task is no longer open", [update["id"]])
                fact_ids.append(record_task_fact(conn, task_id, "update", before))
            cursor = conn.execute(
                "UPDATE events SET start_time = ?, end_time = ?, "
                "updated_at = ? "
                "WHERE id = ? AND type = 'floating' AND locked = 0",
                (
                    update["start"],
                    update["end"],
                    datetime.now().isoformat(timespec="microseconds"),
                    update["id"],
                ),
            )
            if cursor.rowcount != 1:
                raise RuntimeError(
                    f"Schedule update lost its target event {update['id']}"
                )
        for _, task, start, end, length in validated_allocations:
            key = ("task", task["id"])
            if key not in before_states:
                before_states[key] = task_state(conn, task["id"])
            fact_ids.append(insert_work_block(conn, task, start[1], end[1], length))

        changes = []
        for (kind, identity), before in before_states.items():
            if kind == "task":
                after = task_state(conn, identity)
                try:
                    check_block_budget(after["task"], [_allocation_minutes(block)
                                       for block in _future_work(after["allocations"], now)])
                except ValueError as error:
                    raise PlanRejected(str(error), [identity]) from None
            else:
                row = conn.execute("SELECT * FROM events WHERE id = ?", (identity,)).fetchone()
                after = {"task": None, "allocations": [dict(row)]}
            changes.append({"before": before, "after": after})

        if dependencies.edges:
            try:
                dependencies.validate_changes(dependency_state(conn, now, edges=dependencies.edges, preferences=preferences),
                                              {identity for kind, identity in before_states if kind == "task"})
            except ValueError as error:
                raise PlanRejected(str(error), list(block_lengths)) from None
        record_task_operation(conn, "optimize", "Schedule plan", changes, fact_ids)
        conn.execute(
            "DELETE FROM planning_previews WHERE snapshot_id = ?",
            (snapshot_id,),
        )
        return len(updates) + len(expected_allocations)
