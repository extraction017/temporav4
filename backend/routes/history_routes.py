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
        event_id = last_entry['event_id']
        operation = last_entry['operation']

        if operation == 'create':
            conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
            message = f"Undid creation of event '{snapshot.get('title', 'Untitled')}'"
        elif operation in ['update', 'drag']:
            start_time = snapshot.get('start_time', snapshot.get('start'))
            end_time = snapshot.get('end_time', snapshot.get('end'))
            if db._has_conflict(conn, start_time, end_time, exclude_id=event_id):
                return jsonify({
                    'success': False,
                    'message': 'Cannot undo because the previous time now conflicts',
                }), 409
            preferred_time = snapshot.get('preferred_time')
            if isinstance(preferred_time, dict):
                preferred_time = json.dumps(preferred_time)
            conn.execute(
                """UPDATE events SET
                   title = ?, priority = ?, type = ?, category = ?,
                   start_time = ?, end_time = ?, locked = ?,
                   parent_id = ?, duration = ?, frequency = ?,
                   earliest_start = ?, deadline = ?, updated_at = ?,
                   preferred_time = ?, notes = ?
                   WHERE id = ?""",
                (
                    snapshot.get('title'), snapshot.get('priority'), 
                    snapshot.get('type'), snapshot.get('category'),
                    start_time, end_time,
                    snapshot.get('locked', 0),
                    snapshot.get('parent_id'), snapshot.get('duration'),
                    snapshot.get('frequency'),
                    snapshot.get('earliest_start'), snapshot.get('deadline'),
                    datetime.now().isoformat(timespec='microseconds'),
                    preferred_time, snapshot.get('notes'),
                    event_id
                )
            )
            message = f"Undid changes to event '{snapshot.get('title', 'Untitled')}'"
        elif operation == 'delete':
            start_time = snapshot.get('start_time', snapshot.get('start'))
            end_time = snapshot.get('end_time', snapshot.get('end'))
            if db._has_conflict(conn, start_time, end_time):
                return jsonify({
                    'success': False,
                    'message': 'Cannot restore because the previous time now conflicts',
                }), 409
            preferred_time = snapshot.get('preferred_time')
            if isinstance(preferred_time, dict):
                preferred_time = json.dumps(preferred_time)
            conn.execute(
                """INSERT INTO events 
                   (id, title, priority, type, category, start_time, end_time, locked,
                    parent_id, duration, frequency, earliest_start, deadline,
                    preferred_time, notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event_id, snapshot.get('title'), snapshot.get('priority'),
                    snapshot.get('type'), snapshot.get('category'),
                    start_time, end_time,
                    snapshot.get('locked', 0),
                    snapshot.get('parent_id'), snapshot.get('duration'),
                    snapshot.get('frequency'),
                    snapshot.get('earliest_start'), snapshot.get('deadline'),
                    preferred_time, snapshot.get('notes')
                )
            )
            message = f"Restored deleted event '{snapshot.get('title', 'Untitled')}'"
        elif operation == 'optimize':
            operation_details = json.loads(last_entry['operation_details'] or '{}')
            affected_events = operation_details.get('affected_events', [])
            affected_ids = {event['id'] for event in affected_events}
            restored = []
            for event_snapshot in affected_events:
                start = datetime.fromisoformat(event_snapshot["start_time"])
                end = datetime.fromisoformat(event_snapshot["end_time"])
                if end <= start:
                    return jsonify({
                        'success': False,
                        'message': 'Cannot restore an invalid previous interval',
                    }), 409
                restored.append((event_snapshot, start, end))

            for index, (event_snapshot, start, end) in enumerate(restored):
                for event in conn.execute(
                    "SELECT id, start_time, end_time FROM events"
                ):
                    if event["id"] in affected_ids:
                        continue
                    event_start = datetime.fromisoformat(event["start_time"])
                    event_end = datetime.fromisoformat(event["end_time"])
                    if start < event_end and end > event_start:
                        return jsonify({
                            'success': False,
                            'message': 'Cannot undo because a previous time now conflicts',
                        }), 409
                for _, other_start, other_end in restored[index + 1:]:
                    if start < other_end and end > other_start:
                        return jsonify({
                            'success': False,
                            'message': 'Cannot undo because previous times now conflict',
                        }), 409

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
