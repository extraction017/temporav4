from datetime import timedelta

from flask import Blueprint

from database import db
from routes.request_data import json_object
from task_service import list_tasks
from utils.datetime_utils import local_datetime_to_utc, parse_time_string, schedule_now


workspace_bp = Blueprint("workspace_settings", __name__)


def _settings(conn):
    data = dict(conn.execute(
        "SELECT onboarding, reminders, lead_minutes, quiet_start, quiet_end, show_titles FROM workspace_settings"
    ).fetchone())
    return {**data, "reminders": bool(data["reminders"]), "show_titles": bool(data["show_titles"])}


@workspace_bp.get("/workspace/settings")
def workspace_settings():
    with db.get_connection() as conn:
        return _settings(conn)


@workspace_bp.put("/workspace/settings")
def save_workspace_settings():
    data = json_object()
    try:
        with db.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = _settings(conn)
            if data.keys() - existing.keys():
                raise ValueError("Unsupported workspace settings")
            values = {**existing, **data}
            if values["onboarding"] not in ("new", "skipped", "complete"):
                raise ValueError("Choose a valid setup status")
            if any(type(values[key]) is not bool for key in ("reminders", "show_titles")):
                raise ValueError("Reminder settings must be on or off")
            minutes = values["lead_minutes"]
            if type(minutes) is not int or not 5 <= minutes <= 120:
                raise ValueError("Lead time must be between 5 and 120 minutes")
            start, end = values["quiet_start"], values["quiet_end"]
            if (start is None) != (end is None) or (start is not None and (
                not isinstance(start, str) or not isinstance(end, str) or
                len(start) != 5 or len(end) != 5 or not parse_time_string(start) or not parse_time_string(end) or start == end
            )):
                raise ValueError("Use two different quiet-hour times or leave both blank")
            conn.execute(
                """UPDATE workspace_settings SET onboarding=:onboarding, reminders=:reminders,
                   lead_minutes=:lead_minutes, quiet_start=:quiet_start, quiet_end=:quiet_end,
                   show_titles=:show_titles WHERE id=1""", values,
            )
            return values
    except ValueError as error:
        return {"error": str(error)}, 400


def _quiet(settings, local):
    start, end = settings["quiet_start"], settings["quiet_end"]
    if start is None:
        return False
    clock = local.strftime("%H:%M")
    return start <= clock < end if start < end else clock >= start or clock < end


def _reminders(conn, now, minutes):
    instant = local_datetime_to_utc(now)
    soon = instant + timedelta(minutes=minutes)
    wall = now.replace(tzinfo=None)
    events = db.get_events_in_range(wall.isoformat(), (wall + timedelta(hours=4)).isoformat(), conn=conn)
    for event in events:
        if event.get("work_outcome", "planned") != "planned" or event.get("task_status", "open") != "open":
            continue
        start = local_datetime_to_utc(event["start"])
        if instant <= start <= soon:
            label = "Planned work starts soon" if event["type"] == "floating" else "Commitment starts soon"
            yield f"start:{event['id']}:{event['start']}", label, event["title"]
    for task in list_tasks(conn=conn, now=now):
        deadline = task["effective_deadline"]
        if task["status"] == "open" and not task.get("expired"):
            if deadline and instant - timedelta(days=1) < local_datetime_to_utc(deadline) <= soon:
                label = "Unresolved work has a deadline" if task["unallocated_minutes"] else "Task deadline approaching"
                yield f"deadline:{task['id']}:{deadline}", label, task["title"]
            issue = task.get("allocation_issue") or task.get("dependency_issue")
            if issue:
                yield f"disruption:{task['id']}:{issue}", "Work needs planning review", task["title"]
        for block in task["allocations"]:
            if block["outcome"] == "planned" and instant - timedelta(days=1) < local_datetime_to_utc(block["end"]) <= instant:
                yield f"elapsed:{block['id']}:{block['end']}", "Elapsed work needs a report", task["title"]


@workspace_bp.post("/reminders/check")
def check_reminders():
    with db.get_connection() as conn:
        # A writer reservation lets several tabs race safely to claim one notification.
        conn.execute("BEGIN IMMEDIATE")
        settings = _settings(conn)
        now = schedule_now(preserve_instant=True)
        if not settings["reminders"] or _quiet(settings, now):
            return {"reminders": []}
        reminders = []
        for identity, label, title in _reminders(conn, now, settings["lead_minutes"]):
            cursor = conn.execute("INSERT OR IGNORE INTO reminder_receipts VALUES (?,?)", (identity, now.isoformat()))
            if cursor.rowcount:
                reminders.append({"label": label, "title": title if settings["show_titles"] else None})
                if len(reminders) == 5:
                    break
        return {"reminders": reminders}
