"""
Undo/history routes for reverting operations
"""
from flask import Blueprint, jsonify
from database import EventConflictError, LockedEventError, db
from routes.request_data import json_object
from project_service import restore_project
from task_recurrences import restore_recurrence
from task_service import restore_task_operation
from utils.datetime_utils import local_datetime_to_utc
from datetime import datetime, timedelta, timezone
import json

history_bp = Blueprint('history', __name__)

def record_history(event_id, operation, snapshot, operation_details=None):
    """
    Record an operation in the history table
    
    Args:
        event_id: ID of affected event
        operation: Type of operation (create, update, delete, optimize, drag)
        snapshot: JSON snapshot of event state before operation
        operation_details: Optional dict with additional context
    """
    
    details_json = json.dumps(operation_details) if operation_details else None
    snapshot_json = json.dumps(snapshot) if isinstance(snapshot, dict) else snapshot
    
    with db.get_connection() as conn:
        conn.execute(
            """INSERT INTO event_history 
               (event_id, operation, snapshot, operation_details) 
               VALUES (?, ?, ?, ?)""",
            (event_id, operation, snapshot_json, details_json)
        )
        conn.commit()


def _restorable_intervals(conn, snapshots, replaced_ids=()):
    replaced_ids = set(replaced_ids)
    existing = []
    current_by_id = {}
    for row in conn.execute(
        "SELECT id, start_time, end_time, locked, task_id FROM events"
    ):
        current_by_id[row["id"]] = row
        if row["id"] in replaced_ids:
            continue
        existing.append((
            row["id"],
            local_datetime_to_utc(row["start_time"]),
            local_datetime_to_utc(row["end_time"]),
        ))

    planned = []
    for snapshot in snapshots:
        start = local_datetime_to_utc(
            snapshot.get("start_time", snapshot.get("start"))
        )
        end = local_datetime_to_utc(
            snapshot.get("end_time", snapshot.get("end"))
        )
        if end <= start:
            return False
        current = current_by_id.get(snapshot.get("id"))
        if snapshot.get("id") in replaced_ids and current is None:
            return False
        if current and (current["task_id"] is not None or current["id"] not in replaced_ids):
            return False
        if current and current["locked"]:
            current_start = local_datetime_to_utc(current["start_time"])
            current_end = local_datetime_to_utc(current["end_time"])
            if start != current_start or end != current_end:
                return False
        if any(start < other_end and end > other_start
               for _, other_start, other_end in existing):
            return False
        if any(start < other_end and end > other_start
               for _, other_start, other_end in planned):
            return False
        planned.append((snapshot.get("id"), start, end))
    return True


def _history_time(value):
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _latest_action(conn):
    for entry in conn.execute("SELECT * FROM event_history ORDER BY id DESC"):
        details = json.loads(entry["operation_details"] or "{}")
        if details.get("task_changes") or details.get("project_change") or details.get("recurrence_change"):
            return entry, details
        if entry["operation"] not in {"create", "update", "drag", "delete"}:
            continue
        snapshot = json.loads(entry["snapshot"])
        targets = details.get("affected_events") or [snapshot]
        if any(target.get("type") == "floating" or target.get("task_id") for target in targets):
            continue
        return entry, details
    return None, {}


@history_bp.route('/undo', methods=['POST'])
def undo_last_operation():
    """
    Undo the last operation within the 5-minute window
    
    Returns:
        JSON with success status and restored event data
    """
    data = json_object(optional=True)
    expected_id = data.get("operation_id")
    if "operation_id" in data and (type(expected_id) is not int or expected_id <= 0):
        return jsonify({"error": "operation_id must be a positive integer"}), 400
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        last_entry, operation_details = _latest_action(conn)
        if expected_id is not None and (not last_entry or last_entry["id"] != expected_id):
            return jsonify({"success": False, "message": "Undo history changed. Try again."}), 409
        if not last_entry:
            return jsonify({
                'success': False,
                'message': 'No operations to undo'
            }), 404

        operation_time = _history_time(last_entry["timestamp"])
        time_diff = datetime.now(timezone.utc) - operation_time
        if time_diff > timedelta(minutes=5):
            return jsonify({
                'success': False,
                'message': 'Undo window expired (5 minutes maximum)',
                'operation_age_seconds': time_diff.total_seconds()
            }), 400

        snapshot = json.loads(last_entry['snapshot'])
        affected_events = operation_details.get('affected_events', [])
        event_id = last_entry['event_id']
        operation = last_entry['operation']

        if operation_details.get("recurrence_change"):
            try:
                restore_recurrence(conn, operation_details["recurrence_change"])
            except ValueError as error:
                conn.rollback()
                return jsonify({"success": False, "message": str(error)}), 409
            operation = "recurrence"
            message = f"Undid changes to '{snapshot['title']}'"
        elif operation_details.get("project_change"):
            try:
                restore_project(conn, operation_details["project_change"])
            except ValueError as error:
                conn.rollback()
                return jsonify({"success": False, "message": str(error)}), 409
            operation = "project"
            message = f"Undid changes to '{snapshot['title']}'"
        elif operation_details.get("task_changes"):
            operation = operation_details["task_operation"]
            try:
                restore_task_operation(
                    conn, operation_details["task_changes"], operation_details["task_fact_ids"]
                )
            except (ValueError, EventConflictError, LockedEventError) as error:
                conn.rollback()
                return jsonify({"success": False, "message": str(error)}), 409
            message = (
                "Undid schedule plan" if operation == "optimize"
                else f"Undid {operation} for '{snapshot['title']}'"
            )
        elif operation == 'create':
            ids = [event["id"] for event in affected_events] or [event_id]
            for item in ids:
                row = conn.execute("SELECT * FROM events WHERE id = ?", (item,)).fetchone()
                if not row or row["task_id"] is not None or row["locked"]:
                    return jsonify({
                        "success": False,
                        "message": "Cannot undo creation because an event has changed or is locked",
                    }), 409
            conn.executemany(
                "DELETE FROM events WHERE id = ?",
                [(created_id,) for created_id in ids],
            )
            message = f"Undid creation of event '{snapshot.get('title', 'Untitled')}'"
        elif operation in ['update', 'drag']:
            if affected_events:
                affected_ids = [event["id"] for event in affected_events]
                if not _restorable_intervals(
                    conn, affected_events, replaced_ids=affected_ids
                ):
                    return jsonify({
                        'success': False,
                        'message': (
                            'Cannot undo because a previous time conflicts or an '
                            'event is now locked'
                        ),
                    }), 409
                for event_snapshot in affected_events:
                    preferred_time = event_snapshot.get('preferred_time')
                    if isinstance(preferred_time, dict):
                        preferred_time = json.dumps(preferred_time)
                    conn.execute(
                        """UPDATE events SET
                           title = ?, priority = ?, type = ?, category = ?,
                           start_time = ?, end_time = ?,
                           parent_id = ?, series_id = ?, duration = ?, frequency = ?,
                           earliest_start = ?, deadline = ?, preferred_time = ?,
                           notes = ?, updated_at = ?
                           WHERE id = ?""",
                        (
                            event_snapshot.get('title'),
                            event_snapshot.get('priority'),
                            event_snapshot.get('type'),
                            event_snapshot.get('category'),
                            event_snapshot.get('start_time', event_snapshot.get('start')),
                            event_snapshot.get('end_time', event_snapshot.get('end')),
                            event_snapshot.get('parent_id'),
                            event_snapshot.get('series_id'),
                            event_snapshot.get('duration'),
                            event_snapshot.get('frequency'),
                            event_snapshot.get('earliest_start'),
                            event_snapshot.get('deadline'),
                            preferred_time,
                            event_snapshot.get('notes'),
                            datetime.now().isoformat(timespec='microseconds'),
                            event_snapshot["id"],
                        ),
                    )
                message = (
                    f"Undid changes to {len(affected_events)} recurring event(s)"
                )
            else:
                start_time = snapshot.get('start_time', snapshot.get('start'))
                end_time = snapshot.get('end_time', snapshot.get('end'))
                if not _restorable_intervals(
                    conn, [{**snapshot, "id": event_id}], replaced_ids=[event_id]
                ):
                    return jsonify({
                        'success': False,
                        'message': (
                            'Cannot undo because the previous time conflicts or the '
                            'event is now locked'
                        ),
                    }), 409
                preferred_time = snapshot.get('preferred_time')
                if isinstance(preferred_time, dict):
                    preferred_time = json.dumps(preferred_time)
                conn.execute(
                    """UPDATE events SET
                       title = ?, priority = ?, type = ?, category = ?,
                       start_time = ?, end_time = ?,
                       parent_id = ?, series_id = ?, duration = ?, frequency = ?,
                       earliest_start = ?, deadline = ?, updated_at = ?,
                       preferred_time = ?, notes = ?
                       WHERE id = ?""",
                    (
                        snapshot.get('title'), snapshot.get('priority'),
                        snapshot.get('type'), snapshot.get('category'),
                        start_time, end_time,
                        snapshot.get('parent_id'), snapshot.get('series_id'),
                        snapshot.get('duration'), snapshot.get('frequency'),
                        snapshot.get('earliest_start'), snapshot.get('deadline'),
                        datetime.now().isoformat(timespec='microseconds'),
                        preferred_time, snapshot.get('notes'),
                        event_id
                    )
                )
                message = f"Undid changes to event '{snapshot.get('title', 'Untitled')}'"
        elif operation == 'delete':
            deleted_events = affected_events or [snapshot]
            if not _restorable_intervals(conn, deleted_events):
                return jsonify({
                    'success': False,
                    'message': 'Cannot restore because the previous time now conflicts',
                }), 409
            for event_snapshot in sorted(
                deleted_events, key=lambda event: event.get('id', 0)
            ):
                preferred_time = event_snapshot.get('preferred_time')
                if isinstance(preferred_time, dict):
                    preferred_time = json.dumps(preferred_time)
                conn.execute(
                    """INSERT INTO events
                       (id, title, priority, type, category, start_time, end_time,
                        locked, parent_id, series_id, duration, frequency,
                        earliest_start, deadline, preferred_time, notes)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        event_snapshot.get('id'),
                        event_snapshot.get('title'),
                        event_snapshot.get('priority'),
                        event_snapshot.get('type'),
                        event_snapshot.get('category'),
                        event_snapshot.get('start_time', event_snapshot.get('start')),
                        event_snapshot.get('end_time', event_snapshot.get('end')),
                        event_snapshot.get('locked', 0),
                        event_snapshot.get('parent_id'),
                        event_snapshot.get('series_id'),
                        event_snapshot.get('duration'),
                        event_snapshot.get('frequency'),
                        event_snapshot.get('earliest_start'),
                        event_snapshot.get('deadline'),
                        preferred_time,
                        event_snapshot.get('notes'),
                    ),
                )
            message = f"Restored deleted event '{snapshot.get('title', 'Untitled')}'"
        conn.execute("DELETE FROM event_history WHERE id = ?", (last_entry['id'],))
        return jsonify({
            'success': True,
            'message': message,
            'operation': operation,
            'event_id': event_id
        })

@history_bp.route('/history/undo-status', methods=['GET'])
@history_bp.route('/undo-status', methods=['GET'])
def undo_status():
    """
    Check if undo is available and what operation can be undone
    
    Returns:
        JSON with undo availability and last operation info
    """
    with db.get_connection() as conn:
        last_entry, details = _latest_action(conn)
    if not last_entry:
        return jsonify({"can_undo": False, "message": "No operations to undo"})
    age = datetime.now(timezone.utc) - _history_time(last_entry["timestamp"])
    if age > timedelta(minutes=5):
        return jsonify({"can_undo": False, "message": "Undo window expired"})
    snapshot = json.loads(last_entry["snapshot"])
    return jsonify({
        "can_undo": True,
        "last_operation": {
            "id": last_entry["id"],
            "type": next((kind for kind in ("project", "recurrence") if details.get(f"{kind}_change")),
                         details.get("task_operation", last_entry["operation"])),
            "event_title": snapshot.get("title", "Untitled"),
            "seconds_remaining": max(0, int(300 - age.total_seconds())),
        },
    })


@history_bp.route('/history', methods=['GET'])
def get_history():
    """
    Get recent operation history (last 50 operations)
    
    Returns:
        JSON with history entries
    """
    try:
        
        history = db.execute_query(
            """SELECT id, event_id, operation, timestamp, operation_details
               FROM event_history 
               ORDER BY id DESC
               LIMIT 50"""
        )
        
        return jsonify({
            'success': True,
            'history': history,
            'count': len(history)
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Failed to fetch history: {str(e)}'
        }), 500
