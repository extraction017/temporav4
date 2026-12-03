"""Local focus timer. Only a confirmed report changes task history."""

from datetime import datetime, timezone
from secrets import token_hex
from time import time

from flask import Blueprint, request

from database import EventConflictError, LockedEventError, db
from routes.request_data import json_object
from task_service import confirm_focus_effort
from utils.datetime_utils import local_datetime_to_utc
from utils.scheduling_validation import positive_integer


focus_bp = Blueprint("focus", __name__)
BOOT_ID = token_hex(16)
HEARTBEAT_GRACE = 45


def _session(conn):
    row = conn.execute("""SELECT f.*, t.title FROM focus_session f
                          JOIN tasks t ON t.id = f.task_id WHERE f.singleton = 1""").fetchone()
    return dict(row) if row else None


def _view(session, now):
    if not session:
        return None
    state, seconds = session["state"], session["active_seconds"]
    interrupted = bool(session["interrupted"])
    if state == "active":
        elapsed = now - session["checkpoint"]
        if session["boot"] != BOOT_ID or not 0 <= elapsed <= HEARTBEAT_GRACE:
            state, interrupted = "paused", True
        else:
            seconds += elapsed
    return {
        "id": session["id"], "task_id": session["task_id"], "block_id": session["block_id"],
        "title": session["title"], "state": state, "active_seconds": seconds, "interrupted": interrupted,
        "started_at": datetime.fromtimestamp(session["started_at"], timezone.utc).isoformat(),
    }


@focus_bp.get("/focus")
def read_focus():
    with db.get_connection() as conn:
        return {"session": _view(_session(conn), int(time()))}


def _start(conn, data, existing, now):
    if existing:
        raise EventConflictError("Finish or discard the current focus session first.")
    if data.keys() - {"action", "task_id", "block_id"}:
        raise ValueError("Unsupported focus session fields")
    task_id = positive_integer(data.get("task_id"), "task ID")
    task = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not task or task["status"] != "open":
        raise ValueError("Choose an open task.")
    block_id = data.get("block_id")
    revision = None
    if block_id is not None:
        block_id = positive_integer(block_id, "block ID")
        block = conn.execute("SELECT * FROM events WHERE id = ? AND task_id = ?", (block_id, task_id)).fetchone()
        if not block or block["work_outcome"] != "planned":
            raise ValueError("Choose a work block without a report.")
        if local_datetime_to_utc(block["start_time"]).timestamp() > now:
            raise ValueError("Start focus once the planned block begins, or work on the task itself.")
        revision = block["updated_at"]
    conn.execute(
        """INSERT INTO focus_session (singleton,id,task_id,block_id,block_revision,state,started_at,checkpoint,boot)
           VALUES (1,?,?,?,?, 'active',?,?,?)""",
        (token_hex(16), task_id, block_id, revision, now, now, BOOT_ID),
    )


def _change(conn, data, existing, now):
    if not existing or existing["id"] != data.get("id"):
        raise EventConflictError("This focus session has changed. Open Focus again to see the current session.")
    current = _view(existing, now)
    action, state = data["action"], current["state"]
    if action == "confirm":
        if state != "finished":
            raise EventConflictError("Finish the session before confirming effort.")
        if data.keys() - {"action", "id", "actual_minutes", "remaining_minutes", "complete", "total_minutes"}:
            raise ValueError("Unsupported effort report fields")
        actual = positive_integer(data.get("actual_minutes"), "actual minutes")
        remaining, total, complete = data.get("remaining_minutes"), data.get("total_minutes"), data.get("complete", False)
        if type(complete) is not bool or (complete and remaining is not None) or (not complete and total is not None):
            raise ValueError("Choose a remaining estimate or complete the task with an optional total.")
        if remaining is not None:
            remaining = positive_integer(remaining, "remaining minutes")
        if total is not None:
            total = positive_integer(total, "total actual minutes")
        confirm_focus_effort(conn, existing, actual, remaining, complete, total, datetime.fromtimestamp(now, timezone.utc))
    elif data.keys() != {"action", "id"}:
        raise ValueError("Unsupported focus session fields")
    if action in ("confirm", "discard"):
        conn.execute("DELETE FROM focus_session")
        return
    transitions = {
        "heartbeat": {"active": "active", "paused": "paused", "finished": "finished"},
        "pause": {"active": "paused", "paused": "paused"},
        "resume": {"paused": "active"},
        "finish": {"active": "finished", "paused": "finished", "finished": "finished"},
    }
    new_state = transitions.get(action, {}).get(state)
    if new_state is None:
        raise EventConflictError("This action is unavailable for the current focus session.")
    conn.execute(
        "UPDATE focus_session SET state=?, active_seconds=?, interrupted=?, checkpoint=?, boot=? WHERE singleton=1",
        (new_state, current["active_seconds"], int(current["interrupted"]), now, BOOT_ID),
    )


@focus_bp.post("/focus")
def change_focus():
    data = json_object()
    if not isinstance(data.get("action"), str):
        return {"error": "Choose a focus session action."}, 400
    try:
        with db.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            now = int(time())
            existing = _session(conn)
            if data["action"] == "start":
                _start(conn, data, existing, now)
            else:
                _change(conn, data, existing, now)
            return {"session": _view(_session(conn), now)}
    except (EventConflictError, LockedEventError) as error:
        return {"error": str(error)}, 409
    except ValueError as error:
        return {"error": str(error)}, 400
