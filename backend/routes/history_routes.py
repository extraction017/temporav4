"""
Undo/history routes for reverting operations
"""
from flask import Blueprint, request, jsonify
from database import db
from datetime import datetime, timedelta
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
    try:
        
        # Get the most recent history entry
        history_entries = db.execute_query(
            """SELECT * FROM event_history 
               ORDER BY timestamp DESC 
               LIMIT 1"""
        )
        
        if not history_entries:
            return jsonify({
                'success': False,
                'message': 'No operations to undo'
            }), 404
        
        last_entry = history_entries[0]
        
        # Check if within 5-minute window
        operation_time = datetime.fromisoformat(last_entry['timestamp'])
        time_diff = datetime.now() - operation_time
        
        if time_diff > timedelta(minutes=5):
            return jsonify({
                'success': False,
                'message': 'Undo window expired (5 minutes maximum)',
                'operation_age_seconds': time_diff.total_seconds()
            }), 400
        
        # Parse snapshot
        snapshot = json.loads(last_entry['snapshot'])
        event_id = last_entry['event_id']
        operation = last_entry['operation']
        
        # Restore based on operation type
        if operation == 'create':
            # Delete the created event
            db.execute_update("DELETE FROM events WHERE id = ?", (event_id,))
            message = f"Undid creation of event '{snapshot.get('title', 'Untitled')}'"
            
        elif operation in ['update', 'drag']:
            # Restore previous state
            db.execute_update(
                """UPDATE events SET
                   title = ?, priority = ?, type = ?, category = ?,
                   start_time = ?, end_time = ?, locked = ?,
                   parent_id = ?, duration = ?, frequency = ?,
                   earliest_start = ?, deadline = ?,
                   preferred_time = ?, notes = ?
                   WHERE id = ?""",
                (
                    snapshot.get('title'), snapshot.get('priority'), 
                    snapshot.get('type'), snapshot.get('category'),
                    snapshot.get('start_time'), snapshot.get('end_time'),
                    snapshot.get('locked', 0),
                    snapshot.get('parent_id'), snapshot.get('duration'),
                    snapshot.get('frequency'),
                    snapshot.get('earliest_start'), snapshot.get('deadline'),
                    snapshot.get('preferred_time'), snapshot.get('notes'),
                    event_id
                )
            )
            message = f"Undid changes to event '{snapshot.get('title', 'Untitled')}'"
            
        elif operation == 'delete':
            # Recreate the deleted event
            db.execute_update(
                """INSERT INTO events 
                   (id, title, priority, type, category, start_time, end_time, locked,
                    parent_id, duration, frequency, earliest_start, deadline,
                    preferred_time, notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event_id, snapshot.get('title'), snapshot.get('priority'),
                    snapshot.get('type'), snapshot.get('category'),
                    snapshot.get('start_time'), snapshot.get('end_time'),
                    snapshot.get('locked', 0),
                    snapshot.get('parent_id'), snapshot.get('duration'),
                    snapshot.get('frequency'),
                    snapshot.get('earliest_start'), snapshot.get('deadline'),
                    snapshot.get('preferred_time'), snapshot.get('notes')
                )
            )
            message = f"Restored deleted event '{snapshot.get('title', 'Untitled')}'"
            
        elif operation == 'optimize':
            # Handle bulk optimization undo (restore multiple events)
            operation_details = json.loads(last_entry.get('operation_details', '{}'))
            affected_events = operation_details.get('affected_events', [])
            
            for event_snapshot in affected_events:
                db.execute_update(
                    """UPDATE events SET
                       start_time = ?, end_time = ?
                       WHERE id = ?""",
                    (event_snapshot['start_time'], event_snapshot['end_time'], event_snapshot['id'])
                )
            
            message = f"Undid optimization affecting {len(affected_events)} event(s)"
        
        # Remove the history entry after undo
        db.execute_update("DELETE FROM event_history WHERE id = ?", (last_entry['id'],))
        
        return jsonify({
            'success': True,
            'message': message,
            'operation': operation,
            'event_id': event_id
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Undo failed: {str(e)}'
        }), 500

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
        time_diff = datetime.now() - operation_time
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
