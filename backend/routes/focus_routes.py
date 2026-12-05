"""Local focus timer. Only a confirmed report changes task history."""

from datetime import datetime, timezone
from secrets import token_hex

from flask import Blueprint

from database import EventConflictError, LockedEventError, db
from focus_clock import measure
from routes.request_data import json_object
from task_service import confirm_focus_effort
from utils.datetime_utils import local_datetime_to_utc
from utils.scheduling_validation import positive_integer


focus_bp = Blueprint("focus", __name__)
PROCESS_ID = token_hex(16)
CLOCK_TOLERANCE_MS = 2_000


def _session(conn):
    row = conn.execute("""SELECT f.*, COALESCE(t.title,f.title) AS current_title, t.status AS task_status,
                              b.id AS reportable_block
                          FROM focus_session f
                          LEFT JOIN tasks t ON t.id=f.task_id
                          LEFT JOIN events b ON b.id=f.block_id AND b.task_id=f.task_id
                              AND b.work_outcome='planned' AND b.updated_at IS f.block_revision
                          WHERE f.singleton=1""").fetchone()
    return dict(row) if row else None


def _advance(session, reading):
    state = session.copy()
    if state["state"] != "active":
        return state
    wall = reading.wall_ms - state["wall_ms"]
    if state["boot"] == PROCESS_ID and state["awake_ms"] is not None:
        awake = reading.awake_ms - state["awake_ms"]
        uptime = (reading.uptime_ms - state["uptime_ms"]
                  if reading.uptime_ms is not None and state["uptime_ms"] is not None else None)
        comparable = abs(wall - awake) <= CLOCK_TOLERANCE_MS if uptime is None else uptime >= awake - CLOCK_TOLERANCE_MS
        if awake >= 0 and comparable:
            state["active_ms"] += awake
            if uptime is not None:
                # The two clocks are sampled separately, so a millisecond of jitter is possible.
                if uptime - awake >= CLOCK_TOLERANCE_MS:
                    state["sleep_ms"] += uptime - awake
                state["clock_changed"] |= abs(wall - uptime) > CLOCK_TOLERANCE_MS
            return state
    # Process downtime or a clock period we cannot measure confidently stays out of the estimate.
    state.update(state="paused", gap_start=state["wall_ms"], gap_end=reading.wall_ms)
    return state


def _stamp(milliseconds):
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat()


def _report_target(session):
    if session["task_status"] != "open":
        return "task_unavailable"
    if session["block_id"] is None:
        return "task"
    return "block" if session["reportable_block"] is not None else "changed_block"


def _view(session, reading):
    if not session:
        return None
    state = _advance(session, reading)
    return {
        "id": state["id"], "task_id": state["task_id"], "block_id": state["block_id"],
        "title": state["current_title"], "state": state["state"], "active_seconds": state["active_ms"] // 1000,
        "started_at": _stamp(state["started_at"] * 1000), "report_target": _report_target(state),
        "excluded_sleep_seconds": state["sleep_ms"] // 1000, "clock_changed": bool(state["clock_changed"]),
        "gap_start": _stamp(state["gap_start"]) if state["gap_start"] is not None else None,
        "gap_end": _stamp(state["gap_end"]) if state["gap_end"] is not None else None,
    }


def _save(conn, state, reading, new_state):
    conn.execute(
        """UPDATE focus_session SET state=?, wall_ms=?, awake_ms=?, uptime_ms=?,
           active_ms=?, sleep_ms=?, clock_changed=?, gap_start=?, gap_end=?, boot=? WHERE singleton=1""",
        (new_state, *reading, state["active_ms"], state["sleep_ms"], int(state["clock_changed"]),
         state["gap_start"], state["gap_end"], PROCESS_ID),
    )


def checkpoint_focus(*, pause=False):
    """Persist only running sessions. The packaged process also pauses on clean exit."""
    with db.get_connection() as conn:
        if not conn.execute("SELECT 1 FROM focus_session WHERE state='active'").fetchone():
            return
        conn.execute("BEGIN IMMEDIATE")
        session = _session(conn)
        if session and session["state"] == "active":
            reading = measure()
            state = _advance(session, reading)
            _save(conn, state, reading, "paused" if pause else state["state"])


@focus_bp.get("/focus")
def read_focus():
    with db.get_connection() as conn:
        return {"session": _view(_session(conn), measure())}


def _start(conn, data, existing, reading):
    if existing:
        raise EventConflictError("Finish or discard the current focus session first.")
    if data.keys() - {"action", "task_id", "block_id"}:
        raise ValueError("Unsupported focus session fields")
    task_id = positive_integer(data.get("task_id"), "task ID")
    task = conn.execute("SELECT title,status FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not task or task["status"] != "open":
        raise ValueError("Choose an open task.")
    block_id = data.get("block_id")
    revision = None
    if block_id is not None:
        block_id = positive_integer(block_id, "block ID")
        block = conn.execute("SELECT * FROM events WHERE id=? AND task_id=?", (block_id, task_id)).fetchone()
        if not block or block["work_outcome"] != "planned":
            raise ValueError("Choose a work block without a report.")
        if local_datetime_to_utc(block["start_time"]).timestamp() * 1000 > reading.wall_ms:
            raise ValueError("Start focus once the planned block begins, or work on the task itself.")
        revision = block["updated_at"]
    conn.execute(
        """INSERT INTO focus_session (singleton,id,task_id,title,block_id,block_revision,state,
             started_at,wall_ms,awake_ms,uptime_ms,boot) VALUES (1,?,?,?,?,?,'active',?,?,?,?,?)""",
        (token_hex(16), task_id, task["title"], block_id, revision, reading.wall_ms // 1000, *reading, PROCESS_ID),
    )


def _confirm(conn, data, session, reading):
    if session["state"] != "finished":
        raise EventConflictError("Finish the session before confirming effort.")
    if data.keys() - {"action", "id", "actual_minutes", "remaining_minutes", "complete", "total_minutes", "outside_block"}:
        raise ValueError("Unsupported effort report fields")
    actual = positive_integer(data.get("actual_minutes"), "actual minutes")
    remaining, total, complete = data.get("remaining_minutes"), data.get("total_minutes"), data.get("complete", False)
    if type(complete) is not bool or (complete and remaining is not None) or (not complete and total is not None):
        raise ValueError("Choose a remaining estimate or complete the task with an optional total.")
    if remaining is not None:
        remaining = positive_integer(remaining, "remaining minutes")
    if total is not None:
        total = positive_integer(total, "total actual minutes")
    target = _report_target(session)
    if target == "task_unavailable":
        raise EventConflictError("Reopen the task or undo the change before reporting this session.")
    outside_block = data.get("outside_block", False)
    if type(outside_block) is not bool:
        raise ValueError("Choose whether the effort belongs outside the work block.")
    if outside_block != (target == "changed_block"):
        raise EventConflictError("The work block changed. Review where to record the effort.")
    report = {**session, "block_id": None} if outside_block else session
    confirm_focus_effort(conn, report, actual, remaining, complete, total,
                         datetime.fromtimestamp(reading.wall_ms / 1000, timezone.utc))


def _change(conn, data, existing, reading):
    if not existing or existing["id"] != data.get("id"):
        raise EventConflictError("This focus session has changed. Open Focus again to see the current session.")
    current = _advance(existing, reading)
    action, state = data["action"], current["state"]
    if action == "confirm":
        _confirm(conn, data, current, reading)
    elif data.keys() != {"action", "id"}:
        raise ValueError("Unsupported focus session fields")
    if action in ("confirm", "discard"):
        conn.execute("DELETE FROM focus_session")
        return
    transitions = {
        "pause": {"active": "paused", "paused": "paused"},
        "resume": {"paused": "active"},
        "finish": {"active": "finished", "paused": "finished", "finished": "finished"},
    }
    new_state = transitions.get(action, {}).get(state)
    if new_state is None:
        raise EventConflictError("This action is unavailable for the current focus session.")
    _save(conn, current, reading, new_state)


@focus_bp.post("/focus")
def change_focus():
    data = json_object()
    if not isinstance(data.get("action"), str):
        return {"error": "Choose a focus session action."}, 400
    try:
        with db.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            reading = measure()
            existing = _session(conn)
            if data["action"] == "start":
                _start(conn, data, existing, reading)
            else:
                _change(conn, data, existing, reading)
            return {"session": _view(_session(conn), reading)}
    except (EventConflictError, LockedEventError) as error:
        return {"error": str(error)}, 409
    except ValueError as error:
        return {"error": str(error)}, 400
