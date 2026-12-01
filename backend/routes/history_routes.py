"""
Undo/history routes for reverting operations
"""
from flask import Blueprint, request, jsonify
from database import db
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
        "SELECT id, start_time, end_time, locked FROM events"
    ):
        current_by_id[row["id"]] = row
        if row["id"] in replaced_ids:
            continue
        existing.append((
            row["id"],
            datetime.fromisoformat(row["start_time"]),
            datetime.fromisoformat(row["end_time"]),
        ))

    planned = []
    for snapshot in snapshots:
        start = datetime.fromisoformat(
            snapshot.get("start_time", snapshot.get("start"))
        )
        end = datetime.fromisoformat(
            snapshot.get("end_time", snapshot.get("end"))
        )
        if end <= start:
            return False
        current = current_by_id.get(snapshot.get("id"))
        if current and current["locked"]:
            current_start = datetime.fromisoformat(current["start_time"])
            current_end = datetime.fromisoformat(current["end_time"])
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


def _insert_task_allocation(conn, task, allocation):
    existing = conn.execute(
        "SELECT id FROM events WHERE task_id = ?", (task["id"],)
    ).fetchone()
    if existing:
        raise ValueError("Task already has an allocation")
    conn.execute(
        """
        INSERT INTO events (
            id, title, priority, type, category, start_time, end_time, locked,
            duration, earliest_start, deadline, preferred_time, notes, task_id
        ) VALUES (?, ?, ?, 'floating', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            allocation["id"], task["title"], task["priority"], task["category"],
            allocation["start"], allocation["end"], int(allocation["locked"]),
            task["duration"], task["earliest_start"], task["deadline"],
            json.dumps(task["preferred_time"]) if isinstance(task["preferred_time"], dict)
            else task["preferred_time"],
            task["notes"], task["id"],
        ),
    )


def _undo_task_history(conn, entry):
    operation = entry["operation"]
    snapshot = json.loads(entry["snapshot"])
    task_id = entry["task_id"]
    current = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not current:
        return jsonify({"success": False, "message": "Task no longer exists"}), 409
    current_task = dict(current)
    current_allocation = conn.execute(
        "SELECT * FROM events WHERE task_id = ?", (task_id,)
    ).fetchone()
    current_allocation = dict(current_allocation) if current_allocation else None
    snapshot_allocation = snapshot.get("allocation")
    if current_allocation and not snapshot_allocation and current_allocation["locked"]:
        return jsonify({
            "success": False,
            "message": "Cannot undo because the current allocation is locked",
        }), 409
    if (
        current_allocation and snapshot_allocation
        and current_allocation["locked"]
        and (
            current_allocation["start_time"] != snapshot_allocation["start"]
            or current_allocation["end_time"] != snapshot_allocation["end"]
        )
    ):
        return jsonify({
            "success": False,
            "message": "Cannot undo because the current allocation is locked",
        }), 409

    if operation in {"complete", "cancel", "reopen", "update"}:
        fields = (
            "title", "notes", "priority", "category", "duration",
            "earliest_start", "deadline", "preferred_time", "status",
            "completed_at", "actual_duration",
        )
        values = [snapshot.get(field) for field in fields]
        if isinstance(values[7], dict):
            values[7] = json.dumps(values[7])
        values.extend([datetime.now().isoformat(timespec="microseconds"), task_id])
        conn.execute(
            "UPDATE tasks SET " + ", ".join(f"{field} = ?" for field in fields) +
            ", updated_at = ? WHERE id = ?",
            values,
        )
        if current_allocation and not snapshot_allocation:
            conn.execute("DELETE FROM events WHERE id = ?", (current_allocation["id"],))
        elif snapshot_allocation and not current_allocation:
            _insert_task_allocation(conn, snapshot, snapshot_allocation)
        elif snapshot_allocation and current_allocation:
            conn.execute(
                "UPDATE events SET start_time = ?, end_time = ?, locked = ? "
                "WHERE id = ?",
                (
                    snapshot_allocation["start"], snapshot_allocation["end"],
                    int(snapshot_allocation["locked"]), current_allocation["id"],
                ),
            )
        message = f"Undid task {operation}"
    elif operation == "unschedule":
        if current_allocation:
            return jsonify({
                "success": False,
                "message": "Task already has an allocation",
            }), 409
        event = snapshot
        conn.execute(
            """
            INSERT INTO events (
                id, title, priority, type, category, start_time, end_time, locked,
                parent_id, series_id, duration, frequency, earliest_start, deadline,
                preferred_time, notes, task_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event["id"], event["title"], event["priority"], event["type"],
                event["category"], event["start_time"], event["end_time"],
                event["locked"], event.get("parent_id"), event.get("series_id"),
                event.get("duration"), event.get("frequency"),
                event.get("earliest_start"), event.get("deadline"),
                event.get("preferred_time"), event.get("notes"), task_id,
            ),
        )
        message = "Undid task unscheduling"
    elif operation == "schedule":
        event = conn.execute(
            "SELECT locked FROM events WHERE id = ?", (snapshot["event_id"],)
        ).fetchone()
        if event and event["locked"]:
            return jsonify({
                "success": False,
                "message": "Cannot undo because the allocation is locked",
            }), 409
        conn.execute("DELETE FROM events WHERE id = ?", (snapshot["event_id"],))
        message = "Undid task scheduling"
    else:
        return jsonify({
            "success": False,
            "message": f"Unsupported task history operation: {operation}",
        }), 409

    conn.execute(
        "UPDATE task_history SET undone_at = ? WHERE id = ?",
        (datetime.now().isoformat(timespec="microseconds"), entry["id"]),
    )
    return jsonify({
        "success": True,
        "message": message,
        "operation": operation,
        "task_id": task_id,
    })


@history_bp.route('/undo', methods=['POST'])
def undo_last_operation():
    """
    Undo the last operation within the 5-minute window
    
    Returns:
        JSON with success status and restored event data
    """
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        last_entry = conn.execute(
            "SELECT * FROM event_history ORDER BY timestamp DESC, id DESC LIMIT 1"
        ).fetchone()
        last_task_entry = conn.execute(
            "SELECT * FROM task_history WHERE undone_at IS NULL "
            "ORDER BY timestamp DESC, id DESC LIMIT 1"
        ).fetchone()
        if last_task_entry and (
            not last_entry
            or _history_time(last_task_entry["timestamp"]) >
            _history_time(last_entry["timestamp"])
        ):
            operation_time = _history_time(last_task_entry["timestamp"])
            if datetime.now(timezone.utc) - operation_time > timedelta(minutes=5):
                return jsonify({
                    "success": False,
                    "message": "Undo window expired (5 minutes maximum)",
                }), 400
            return _undo_task_history(conn, last_task_entry)
        if not last_entry:
            return jsonify({
                'success': False,
                'message': 'No operations to undo'
            }), 404

        operation_time = datetime.fromisoformat(last_entry['timestamp'])
        if operation_time.tzinfo is None:
            operation_time = operation_time.replace(tzinfo=timezone.utc)
        time_diff = datetime.now(timezone.utc) - operation_time
        if time_diff > timedelta(minutes=5):
            return jsonify({
                'success': False,
                'message': 'Undo window expired (5 minutes maximum)',
                'operation_age_seconds': time_diff.total_seconds()
            }), 400

        snapshot = json.loads(last_entry['snapshot'])
        operation_details = json.loads(last_entry['operation_details'] or '{}')
        affected_events = operation_details.get('affected_events', [])
        event_id = last_entry['event_id']
        operation = last_entry['operation']

        if operation == 'create':
            created_ids = [event["id"] for event in affected_events] or [event_id]
            conn.executemany(
                "DELETE FROM events WHERE id = ?",
                [(created_id,) for created_id in created_ids],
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
                           start_time = ?, end_time = ?, locked = ?,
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
                            event_snapshot.get('locked', 0),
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
                    conn, [snapshot], replaced_ids=[event_id]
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
                       start_time = ?, end_time = ?, locked = ?,
                       parent_id = ?, series_id = ?, duration = ?, frequency = ?,
                       earliest_start = ?, deadline = ?, updated_at = ?,
                       preferred_time = ?, notes = ?
                       WHERE id = ?""",
                    (
                        snapshot.get('title'), snapshot.get('priority'),
                        snapshot.get('type'), snapshot.get('category'),
                        start_time, end_time,
                        snapshot.get('locked', 0),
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
        elif operation == 'optimize':
            operation_details = json.loads(last_entry['operation_details'] or '{}')
            affected_events = operation_details.get('affected_events', [])
            created_events = operation_details.get('created_events', [])
            created_ids = [created["id"] for created in created_events]
            for created in created_events:
                current = conn.execute(
                    "SELECT locked FROM events WHERE id = ?", (created["id"],)
                ).fetchone()
                if current and current["locked"]:
                    return jsonify({
                        'success': False,
                        'message': 'Cannot undo because a proposed allocation is locked',
                    }), 409
            affected_ids = {event['id'] for event in affected_events}
            if not _restorable_intervals(
                conn,
                affected_events,
                replaced_ids=affected_ids | set(created_ids),
            ):
                return jsonify({
                    'success': False,
                    'message': (
                        'Cannot undo because a previous time conflicts or an '
                        'event is now locked'
                    ),
                }), 409
            conn.executemany(
                "DELETE FROM events WHERE id = ?",
                [(created_id,) for created_id in created_ids],
            )
            for created in created_events:
                conn.execute(
                    "DELETE FROM task_history WHERE operation = 'schedule' "
                    "AND json_extract(snapshot, '$.event_id') = ?",
                    (created["id"],),
                )
            restored = []
            for event_snapshot in affected_events:
                start = datetime.fromisoformat(event_snapshot["start_time"])
                end = datetime.fromisoformat(event_snapshot["end_time"])
                restored.append((event_snapshot, start, end))

            for event_snapshot, start, end in restored:
                conn.execute(
                    "UPDATE events SET start_time = ?, end_time = ?, "
                    "updated_at = ? WHERE id = ?",
                    (
                        start.isoformat(),
                        end.isoformat(),
                        datetime.now().isoformat(timespec='microseconds'),
                        event_snapshot["id"],
                    ),
                )
            message = f"Undid optimization affecting {len(affected_events)} event(s)"
        else:
            return jsonify({
                'success': False,
                'message': f"Unsupported history operation: {operation}",
            }), 409

        conn.execute("DELETE FROM event_history WHERE id = ?", (last_entry['id'],))
        return jsonify({
            'success': True,
            'message': message,
            'operation': operation,
            'event_id': event_id
        })

@history_bp.route('/undo-status', methods=['GET'])
def undo_status():
    """
    Check if undo is available and what operation can be undone
    
    Returns:
        JSON with undo availability and last operation info
    """
    try:
        # Get the most recent history entry
        history_entries = db.execute_query(
            """SELECT * FROM event_history 
               ORDER BY timestamp DESC 
               LIMIT 1"""
        )
        
        task_entries = db.execute_query(
            "SELECT operation, snapshot, timestamp FROM task_history "
            "WHERE undone_at IS NULL ORDER BY timestamp DESC, id DESC LIMIT 1"
        )
        task_entry = task_entries[0] if task_entries else None
        if task_entry and (
            not history_entries
            or _history_time(task_entry["timestamp"]) >
            _history_time(history_entries[0]["timestamp"])
        ):
            last_entry = task_entry
            snapshot = json.loads(last_entry["snapshot"])
            operation_time = _history_time(last_entry["timestamp"])
            time_diff = datetime.now(timezone.utc) - operation_time
            seconds_remaining = max(0, 300 - time_diff.total_seconds())
            if time_diff > timedelta(minutes=5):
                return jsonify({"can_undo": False, "message": "Undo window expired"}), 200
            return jsonify({
                "can_undo": True,
                "last_operation": {
                    "type": last_entry["operation"],
                    "event_title": snapshot.get("title", "Task"),
                    "seconds_remaining": int(seconds_remaining),
                },
            }), 200

        if not history_entries:
            return jsonify({
                'can_undo': False,
                'message': 'No operations to undo'
            }), 200
        
        last_entry = history_entries[0]
        
        # Check if within 5-minute window
        operation_time = datetime.fromisoformat(last_entry['timestamp'])
        if operation_time.tzinfo is None:
            operation_time = operation_time.replace(tzinfo=timezone.utc)
        time_diff = datetime.now(timezone.utc) - operation_time
        seconds_remaining = max(0, 300 - time_diff.total_seconds())
        
        if time_diff > timedelta(minutes=5):
            return jsonify({
                'can_undo': False,
                'message': 'Undo window expired'
            }), 200
        
        # Parse snapshot for title
        snapshot = json.loads(last_entry['snapshot'])
        
        return jsonify({
            'can_undo': True,
            'last_operation': {
                'type': last_entry['operation'],
                'event_title': snapshot.get('title', 'Untitled'),
                'seconds_remaining': int(seconds_remaining)
            }
        }), 200
        
    except Exception as e:
        return jsonify({
            'can_undo': False,
            'error': str(e)
        }), 500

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
               ORDER BY timestamp DESC 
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
