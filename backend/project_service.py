import json
from collections import defaultdict

from utils.datetime_utils import local_datetime_to_utc
from utils.scheduling_validation import validate_optional_timestamp


def get_project(conn, project_id):
    if project_id is None:
        return None
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return dict(row) if row else None


def read_projects(conn):
    return {row["id"]: dict(row) for row in conn.execute("SELECT * FROM projects ORDER BY title, id")}


def earlier_deadline(task_deadline, project_deadline):
    if task_deadline and project_deadline:
        return min(task_deadline, project_deadline, key=local_datetime_to_utc)
    return task_deadline or project_deadline


def project_placement(conn, task):
    project = get_project(conn, task.get("project_id"))
    if not project:
        return task
    if project["status"] != "active":
        raise ValueError(f"{project['title']} is {project['status']}")
    return {**task, "deadline": earlier_deadline(task.get("deadline"), project["deadline"])}


def normalize_project(values):
    title = values["title"].strip() if isinstance(values["title"], str) else ""
    if not title or len(title) > 120:
        raise ValueError("Enter a project name of up to 120 characters")
    description = values["description"]
    if not isinstance(description, str) or len(description) > 500:
        raise ValueError("Project descriptions can contain up to 500 characters")
    if values["status"] not in ("active", "paused", "completed"):
        raise ValueError("Choose a project status")
    deadline = validate_optional_timestamp(values["deadline"])
    return title, description.strip(), values["status"], deadline.isoformat() if deadline else None


def save_project(conn, data, project_id=None):
    if data.keys() - {"title", "description", "status", "deadline"}:
        raise ValueError("Unsupported project fields")
    before = get_project(conn, project_id)
    if project_id is not None and before is None:
        return None
    fields = normalize_project({"title": "", "description": "", "status": "active", "deadline": None,
                                **(before or {}), **data})
    title, _, status, _ = fields
    if status == "completed" and conn.execute(
        "SELECT 1 FROM tasks WHERE project_id = ? AND status = 'open'", (project_id,)
    ).fetchone():
        raise ValueError("Resolve the project’s open tasks before completing it")
    if project_id is None:
        project_id = conn.execute("INSERT INTO projects (title, description, status, deadline) VALUES (?, ?, ?, ?)", fields).lastrowid
    else:
        conn.execute("UPDATE projects SET title = ?, description = ?, status = ?, deadline = ? WHERE id = ?",
                     (*fields, project_id))
    after = get_project(conn, project_id)
    if before != after:
        conn.execute("INSERT INTO event_history (event_id, operation, snapshot, operation_details) VALUES (0, 'update', ?, ?)",
                     (json.dumps({"title": title}), json.dumps({"project_change": {"before": before, "after": after}})))
    return after


def restore_project(conn, change):
    after, before = change["after"], change["before"]
    project_id = after["id"]
    if get_project(conn, project_id) != after:
        raise ValueError("The project has changed since this operation")
    if before is None:
        if conn.execute("SELECT 1 FROM tasks WHERE project_id = ?", (project_id,)).fetchone():
            raise ValueError("This project is still assigned to tasks")
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    else:
        conn.execute("UPDATE projects SET title = ?, description = ?, status = ?, deadline = ? WHERE id = ?",
                     (before["title"], before["description"], before["status"], before["deadline"], project_id))


def summarize_projects(projects, tasks, now):
    members = defaultdict(list)
    for task in tasks:
        if task["project_id"] is not None:
            members[task["project_id"]].append(task)
    result = []
    instant = local_datetime_to_utc(now)
    for project in projects.values():
        tasks = members[project["id"]]
        open_tasks = [task for task in tasks if task["status"] == "open" and not task.get("expired")]
        risks = []
        for task in open_tasks:
            if not task["effective_deadline"]:
                continue
            deadline = local_datetime_to_utc(task["effective_deadline"])
            planned = sum(block["planned_minutes"] for block in task["allocations"]
                          if block["active"] and local_datetime_to_utc(block["end"]) <= deadline)
            if (deadline <= instant or planned < task["remaining_minutes"]
                    or task.get("dependency_issue") or task.get("allocation_issue")):
                risks.append(task["id"])
        result.append({**project, "task_ids": [task["id"] for task in tasks],
                       "milestone_ids": [task["id"] for task in tasks if task["is_milestone"]],
                       "completed_tasks": sum(task["status"] == "completed" for task in tasks),
                       "remaining_minutes": sum(task["remaining_minutes"] for task in open_tasks),
                       "allocated_minutes": sum(task["future_allocated_minutes"] for task in open_tasks),
                       "unallocated_minutes": sum(task["unallocated_minutes"] for task in open_tasks),
                       "blocked_tasks": sum(bool(task.get("dependency_issue")) for task in open_tasks),
                       "deadline_risk_ids": risks})
    return result
