from collections import defaultdict
from copy import copy
from graphlib import CycleError, TopologicalSorter

from project_service import earlier_deadline
from scheduling.availability import WeeklyAvailability
from scheduling.core import accepted_interval_issue
from scheduling.workload import accepted_workload_issues
from task_recurrences import later_start
from utils.datetime_utils import local_datetime_to_utc


def read_dependencies(conn):
    edges = defaultdict(list)
    for row in conn.execute("SELECT task_id, prerequisite_id FROM task_dependencies ORDER BY task_id, prerequisite_id"):
        edges[row["task_id"]].append(row["prerequisite_id"])
    return dict(edges)


def replace_dependencies(conn, task_id, prerequisites):
    if not isinstance(prerequisites, list) or any(type(value) is not int or value < 1 for value in prerequisites):
        raise ValueError("Prerequisite IDs must be positive integers")
    if len(set(prerequisites)) != len(prerequisites):
        raise ValueError("Each prerequisite can be selected once")
    if task_id in prerequisites:
        raise ValueError("A task cannot depend on itself")
    for prerequisite in prerequisites:
        if not conn.execute("SELECT 1 FROM tasks WHERE id = ?", (prerequisite,)).fetchone():
            raise ValueError("A prerequisite task no longer exists")
    edges = read_dependencies(conn)
    edges[task_id] = prerequisites
    try:
        tuple(TopologicalSorter(edges).static_order())
    except CycleError:
        raise ValueError("These prerequisites would create a dependency cycle") from None
    conn.execute("DELETE FROM task_dependencies WHERE task_id = ?", (task_id,))
    conn.executemany("INSERT INTO task_dependencies VALUES (?, ?)", [(task_id, other) for other in prerequisites])


class DependencyState:
    def __init__(self, conn, edges, now, preferences, *, events=None):
        self.edges = edges
        self.order = tuple(TopologicalSorter(edges).static_order())
        self.tasks = {}
        self.blocks = defaultdict(list)
        self.invalid = set()
        if not edges:
            return
        involved = "SELECT task_id FROM task_dependencies UNION SELECT prerequisite_id FROM task_dependencies"
        self.tasks = {row["id"]: dict(row) for row in conn.execute(f"""
            SELECT t.id, t.title, t.status, COALESCE(t.remaining_minutes, t.duration) AS remaining,
                   t.deadline, t.earliest_start, t.occurrence_start, t.occurrence_end, p.deadline AS project_deadline
            FROM tasks t LEFT JOIN projects p ON t.project_id = p.id WHERE t.id IN ({involved}) ORDER BY t.id
        """)}
        if events is None:
            events = [dict(row) for row in conn.execute("""
                SELECT e.id, task_id, start_time AS start, end_time AS end, type, work_outcome, t.status AS task_status
                FROM events e LEFT JOIN tasks t ON e.task_id = t.id
            """)]
        self._set_calendar(events, now, preferences)

    def with_calendar(self, events, now, preferences):
        result = copy(self)
        if self.edges:
            result._set_calendar(events, now, preferences)
        return result

    def _set_calendar(self, events, now, preferences):
        self.blocks = defaultdict(list)
        self.invalid = set()
        now = local_datetime_to_utc(now)
        availability = WeeklyAvailability(preferences)
        workload = accepted_workload_issues(events, preferences, now)
        for event in events:
            task_id = event.get("task_id")
            if task_id not in self.tasks or event.get("work_outcome") != "planned" or event.get("_unscheduled"):
                continue
            start, end = map(local_datetime_to_utc, (event["start"], event["end"]))
            if end > now:
                task = self.tasks[task_id]
                deadline = earlier_deadline(earlier_deadline(task["deadline"], task["occurrence_end"]), task["project_deadline"])
                earliest = later_start(task["earliest_start"], task["occurrence_start"])
                if event["id"] in workload or accepted_interval_issue(start, end, earliest, deadline, now, availability):
                    self.invalid.add(task_id)
                self.blocks[task_id].append((start, end))

    def project(self, proposed=None):
        proposed = proposed or {}
        finished, problems = {}, {}
        for task_id in self.order:
            task = self.tasks[task_id]
            if task["status"] == "completed":
                finished[task_id] = None
                continue
            if task["status"] != "open":
                continue
            blocks = [*self.blocks[task_id], *proposed.get(task_id, ())]
            start = min((begin for begin, _ in blocks), default=None)
            for other in self.edges.get(task_id, ()):
                title = self.tasks[other]["title"]
                if other not in finished:
                    if self.tasks[other]["status"] == "cancelled":
                        state = "was cancelled"
                    elif other in self.invalid:
                        state = "has work outside current scheduling constraints"
                    else:
                        state = "has work left to plan"
                    problems[task_id] = f"Waiting for {title}. It {state}."
                    break
                if start and finished[other] and start < finished[other]:
                    problems[task_id] = f"Work must start after the last block of {title}."
                    break
            if task_id not in problems and task_id not in self.invalid and blocks and sum(
                (end - begin).total_seconds() for begin, end in blocks
            ) >= task["remaining"] * 60:
                finished[task_id] = max(end for _, end in blocks)
        return finished, problems

    def planning_rules(self, searchable, invalid):
        covered = {}
        for task_id, blocks in self.blocks.items():
            if blocks and sum((end - start).total_seconds() for start, end in blocks) >= self.tasks[task_id]["remaining"] * 60:
                covered[task_id] = (min(start for start, _ in blocks), max(end for _, end in blocks))
        rules = {}
        for task_id in self.order:
            first = min((start for start, _ in self.blocks[task_id]), default=None)
            earliest, required, blocked = None, {}, False
            for other in self.edges.get(task_id, ()):
                status = self.tasks[other]["status"]
                if status == "completed":
                    continue
                earlier, ancestors, unresolved = rules[other]
                if (status != "open" or unresolved or other in self.invalid or other in invalid
                        or (other not in covered and other not in searchable)):
                    blocked = True
                    break
                if other in covered:
                    start, finish = covered[other]
                    if earlier is not None and earlier > start:
                        blocked = True
                        break
                    earliest = max(finish, earliest) if earliest is not None else finish
                    inherited = ancestors.items()
                else:
                    inherited = ((other, None),)
                for prerequisite, cap in inherited:
                    previous = required.get(prerequisite)
                    limits = [until for until in (first, cap, previous) if until is not None]
                    required[prerequisite] = min(limits, default=None)
            if first and earliest and first < earliest:
                blocked = True
            rules[task_id] = (earliest, required, blocked)
        return rules

    def validate_changes(self, after, required=()):
        _, before_problems = self.project()
        _, after_problems = after.project()
        for task_id, reason in after_problems.items():
            if after.blocks[task_id] and (task_id in required or task_id not in before_problems):
                raise ValueError(reason)
