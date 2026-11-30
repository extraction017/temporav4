"""
TEMPORA Database Module - SQLite3 Implementation
Minimal MVP version with core operations only
"""

import sqlite3
import json
import os
import sys
import tempfile
from datetime import datetime
from contextlib import contextmanager
from contextvars import ContextVar
from utils.datetime_utils import parse_datetime

# Get the directory where this file is located (backend/)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(BASE_DIR, "events.db")
SCHEMA_FILE = os.path.join(BASE_DIR, "schema.sql")
_active_test_database = ContextVar("tempora_test_database", default=None)


class EventConflictError(Exception):
    """Raised when an event interval conflicts with the current schedule."""


class LockedEventError(Exception):
    """Raised when a time change targets a locked event."""


def _is_test_execution():
    return os.environ.get("TEMPORA_TESTING") == "1" or "pytest" in sys.modules


def _validate_test_database_path(path):
    resolved_path = os.path.realpath(os.fspath(path))
    temporary_root = os.path.realpath(tempfile.gettempdir())
    try:
        inside_temporary_root = os.path.commonpath(
            [resolved_path, temporary_root]
        ) == temporary_root
    except ValueError:
        inside_temporary_root = False

    if not inside_temporary_root or resolved_path == temporary_root:
        raise RuntimeError(
            "Tests may only use an isolated database under the system temporary directory"
        )
    return resolved_path


class DatabaseManager:
    """Manages SQLite database operations for Tempora event system."""
    
    def __init__(self, db_path=None):
        """Create a manager without opening or initializing a database."""
        self._db_path = os.fspath(db_path) if db_path is not None else None

    @property
    def db_path(self):
        if _is_test_execution():
            path = self._db_path or _active_test_database.get()
            if path is None:
                raise RuntimeError(
                    "No isolated test database is active; refusing persistent database access"
                )
            return _validate_test_database_path(path)
        return self._db_path or os.environ.get("TEMPORA_DB_PATH") or DB_FILE

    @contextmanager
    def use_database(self, db_path):
        """Temporarily bind this execution context to a database file."""
        path = os.fspath(db_path)
        if _is_test_execution():
            path = _validate_test_database_path(path)
        token = _active_test_database.set(path)
        try:
            yield
        finally:
            _active_test_database.reset(token)
        
    @contextmanager
    def get_connection(self):
        """Context manager for database connections with proper cleanup."""
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row  # Enable column access by name
        conn.execute("PRAGMA foreign_keys = ON")  # Enable foreign key constraints
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    
    def init_db(self):
        """Initialize database with schema from schema.sql file."""
        if not os.path.exists(SCHEMA_FILE):
            raise FileNotFoundError(f"Schema file '{SCHEMA_FILE}' not found")
        
        with open(SCHEMA_FILE, 'r', encoding="utf-8") as f:
            schema_sql = f.read()
        
        with self.get_connection() as conn:
            conn.executescript("BEGIN IMMEDIATE;\n" + schema_sql + "\nCOMMIT;")
    
    def get_all_events(self):
        """Retrieve all events from database as list of dictionaries."""
        with self.get_connection() as conn:
            events = [self._row_to_dict(row) for row in conn.execute(
                "SELECT * FROM events"
            )]
            return sorted(events, key=lambda event: parse_datetime(event["start"]))
    
    def get_future_events(self, from_date=None):
        """
        Retrieve only future events (end_time >= from_date).
        Used for optimized conflict checking - past events can't conflict.
        
        Args:
            from_date: ISO format datetime string (default: now)
        
        Returns:
            List of event dictionaries with end_time >= from_date
        """
        cutoff = parse_datetime(from_date) if from_date else datetime.now()
        if cutoff is None:
            raise ValueError("from_date must be a valid datetime")
        with self.get_connection() as conn:
            events = [self._row_to_dict(row) for row in conn.execute(
                "SELECT * FROM events"
            )]
            future = [
                event for event in events
                if parse_datetime(event["end"]) >= cutoff
            ]
            return sorted(future, key=lambda event: parse_datetime(event["start"]))
    
    def get_event_by_id(self, event_id):
        """Retrieve a single event by ID."""
        with self.get_connection() as conn:
            cursor = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,))
            row = cursor.fetchone()
            return self._row_to_dict(row) if row else None
    
    def create_event(self, event_dict, history_operation=None):
        """
        Insert a new event into database.
        Returns the created event with its new ID.
        """
        # Handle preferred_time: convert dict to JSON string if present
        preferred_time = event_dict.get('preferred_time')
        if isinstance(preferred_time, dict):
            preferred_time = json.dumps(preferred_time) if preferred_time else None
        
        # Build SQL INSERT query
        query = """
            INSERT INTO events (
                title, priority, type, category, start_time, end_time, locked,
                parent_id, duration, frequency, earliest_start, deadline, preferred_time, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        
        # Map field names: start/end → start_time/end_time for database
        start = event_dict.get("start", event_dict.get("start_time"))
        end = event_dict.get("end", event_dict.get("end_time"))
        start_dt = parse_datetime(start)
        end_dt = parse_datetime(end)
        if start_dt is None or end_dt is None or end_dt <= start_dt:
            raise ValueError("Events require a valid interval with end after start")
        start = start_dt.isoformat()
        end = end_dt.isoformat()

        values = (
            event_dict.get('title'),
            event_dict.get('priority'),
            event_dict.get('type'),
            event_dict.get('category', 'Personal'),  # Default to Personal if not specified
            start,
            end,
            1 if event_dict.get('locked', False) else 0,
            event_dict.get('parent_id'),
            event_dict.get('duration'),
            event_dict.get('frequency'),
            event_dict.get('earliest_start'),
            event_dict.get('deadline'),
            preferred_time,
            event_dict.get('notes', '')  # Add notes field
        )
        
        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if self._has_conflict(conn, start, end):
                raise EventConflictError("Time slot is occupied")
            cursor = conn.execute(query, values)
            event_id = cursor.lastrowid
            if history_operation:
                snapshot = dict(conn.execute(
                    "SELECT * FROM events WHERE id = ?", (event_id,)
                ).fetchone())
                conn.execute(
                    "INSERT INTO event_history (event_id, operation, snapshot) "
                    "VALUES (?, ?, ?)",
                    (event_id, history_operation, json.dumps(snapshot)),
                )
        
        # Return the created event with its new ID
        return self.get_event_by_id(event_id)
    
    def delete_event(self, event_id, history_operation=None):
        """
        Delete an event by ID.
        Cascades to delete recurring instances due to foreign key constraint.
        Returns True if deleted, False if not found.
        """
        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            event = conn.execute(
                "SELECT * FROM events WHERE id = ?", (event_id,)
            ).fetchone()
            if event is None:
                return False
            if history_operation:
                conn.execute(
                    "INSERT INTO event_history (event_id, operation, snapshot) "
                    "VALUES (?, ?, ?)",
                    (event_id, history_operation, json.dumps(dict(event))),
                )
            cursor = conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
            return cursor.rowcount > 0
    
    def update_event(self, event_id, updates, history_operation=None):
        """
        Update an existing event with the provided fields.
        
        Args:
            event_id: ID of the event to update
            updates: Dictionary of fields to update (e.g., {'title': 'New Title', 'notes': 'Some notes'})
        
        Returns:
            True if updated successfully, False otherwise
        """
        if not updates:
            return True  # Nothing to update

        allowed_fields = {
            "title", "priority", "type", "category", "start_time", "end_time",
            "locked", "parent_id", "duration", "frequency", "earliest_start",
            "deadline", "preferred_time", "notes",
        }
        invalid_fields = set(updates) - allowed_fields
        if invalid_fields:
            raise ValueError(f"Unsupported event fields: {sorted(invalid_fields)}")

        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute(
                "SELECT * FROM events WHERE id = ?",
                (event_id,),
            ).fetchone()
            if current is None:
                return False

            current_start = parse_datetime(current["start_time"])
            current_end = parse_datetime(current["end_time"])
            if current_start is None or current_end is None or current_end <= current_start:
                raise ValueError(f"Event {event_id} has an invalid stored interval")
            start_dt = parse_datetime(updates.get("start_time", current["start_time"]))
            end_dt = parse_datetime(updates.get("end_time", current["end_time"]))
            if start_dt is None or end_dt is None or end_dt <= start_dt:
                raise ValueError("Events require a valid interval with end after start")
            start = start_dt.isoformat()
            end = end_dt.isoformat()
            interval_changed = (
                start != current_start.isoformat() or end != current_end.isoformat()
            )
            if interval_changed and current["locked"]:
                raise LockedEventError("Locked events cannot be moved")
            if interval_changed and self._has_conflict(
                conn, start, end, exclude_id=event_id
            ):
                raise EventConflictError("Time slot is occupied")
            if history_operation:
                conn.execute(
                    "INSERT INTO event_history (event_id, operation, snapshot) "
                    "VALUES (?, ?, ?)",
                    (event_id, history_operation, json.dumps(dict(current))),
                )

            normalized_updates = dict(updates)
            if "start_time" in normalized_updates or "end_time" in normalized_updates:
                normalized_updates["start_time"] = start
                normalized_updates["end_time"] = end
            set_clauses = [f"{key} = ?" for key in normalized_updates]
            values = list(normalized_updates.values())
            set_clauses.append("updated_at = ?")
            values.append(datetime.now().isoformat(timespec="microseconds"))
            values.append(event_id)
            query = f"UPDATE events SET {', '.join(set_clauses)} WHERE id = ?"
            cursor = conn.execute(query, values)
            return cursor.rowcount > 0

    @staticmethod
    def _has_conflict(conn, start_time, end_time, exclude_id=None):
        start = parse_datetime(start_time)
        end = parse_datetime(end_time)
        if start is None or end is None or end <= start:
            raise ValueError("A valid interval is required for conflict checking")
        for event in conn.execute("SELECT id, start_time, end_time FROM events"):
            if exclude_id is not None and event["id"] == exclude_id:
                continue
            event_start = parse_datetime(event["start_time"])
            event_end = parse_datetime(event["end_time"])
            if event_start and event_end and start < event_end and end > event_start:
                return True
        return False
    
    def delete_recurring_instance(self, event_id):
        """
        Delete a single recurring instance by ID.
        Does NOT delete other instances.
        Returns True if deleted, False if not found.
        """
        with self.get_connection() as conn:
            cursor = conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
            return cursor.rowcount > 0
    
    def delete_future_recurring_instances(self, event_id):
        """
        Delete this recurring instance and all future instances (same parent_id, later start time).
        
        Args:
            event_id: ID of the recurring instance to delete from
        
        Returns:
            Number of instances deleted
        """
        # First, get the event to find its parent_id and start_time (separate connection)
        event = self.get_event_by_id(event_id)
        print(f"  delete_future_recurring_instances: event_id={event_id}")
        print(f"  Event retrieved: {event}")
        
        if not event or event['type'] != 'recurring_instance':
            print(f"  ERROR: Event not found or not recurring_instance (type={event.get('type') if event else 'None'})")
            return 0
        
        parent_id = event.get('parent_id')
        start_time = event.get('start')  # _row_to_dict maps start_time → 'start'
        
        print(f"  parent_id={parent_id}, start_time={start_time}")
        
        if not start_time:
            print(f"  ERROR: Missing start_time")
            return 0
        
        # Now delete this instance and all future instances
        with self.get_connection() as conn:
            if parent_id:
                # Standard case: instances have parent_id
                # First, let's see what we're about to delete
                test_cursor = conn.execute("""
                    SELECT id, title, start_time FROM events 
                    WHERE parent_id = ? 
                    AND start_time >= ?
                    AND type = 'recurring_instance'
                """, (parent_id, start_time))
                matching_events = test_cursor.fetchall()
                print(f"  SQL query will match {len(matching_events)} events:")
                for evt in matching_events:
                    print(f"    - ID {evt['id']}: {evt['title']} at {evt['start_time']}")
                
                # Now actually delete them
                cursor = conn.execute("""
                    DELETE FROM events 
                    WHERE parent_id = ? 
                    AND start_time >= ?
                    AND type = 'recurring_instance'
                """, (parent_id, start_time))
            else:
                # Fallback: no parent_id, find by matching title, duration, frequency
                print(f"  No parent_id - finding siblings by title/duration/frequency")
                title = event.get('title')
                duration = event.get('duration')
                frequency = event.get('frequency')
                
                test_cursor = conn.execute("""
                    SELECT id, title, start_time FROM events 
                    WHERE title = ?
                    AND duration = ?
                    AND frequency = ?
                    AND start_time >= ?
                    AND type = 'recurring_instance'
                """, (title, duration, frequency, start_time))
                matching_events = test_cursor.fetchall()
                print(f"  SQL query will match {len(matching_events)} events:")
                for evt in matching_events:
                    print(f"    - ID {evt['id']}: {evt['title']} at {evt['start_time']}")
                
                # Now actually delete them
                cursor = conn.execute("""
                    DELETE FROM events 
                    WHERE title = ?
                    AND duration = ?
                    AND frequency = ?
                    AND start_time >= ?
                    AND type = 'recurring_instance'
                """, (title, duration, frequency, start_time))
            
            deleted = cursor.rowcount
            print(f"  Deleted {deleted} instances")
            return deleted
    
    def get_future_recurring_instances(self, event_id):
        """
        Get IDs of this recurring instance and all future instances (same parent_id, later start time).
        Used to find breaks before deletion.
        
        Args:
            event_id: ID of the recurring instance
        
        Returns:
            List of event IDs
        """
        # First, get the event to find its parent_id and start_time
        event = self.get_event_by_id(event_id)
        if not event or event['type'] != 'recurring_instance':
            return []
        
        parent_id = event.get('parent_id')
        start_time = event.get('start')
        
        if not start_time:
            return []
        
        # Get all future instances with the same parent
        with self.get_connection() as conn:
            if parent_id:
                # Standard case: instances have parent_id
                cursor = conn.execute("""
                    SELECT id FROM events 
                    WHERE parent_id = ? 
                    AND start_time >= ?
                    AND type = 'recurring_instance'
                """, (parent_id, start_time))
            else:
                # Fallback: no parent_id, find by matching title, duration, frequency
                title = event.get('title')
                duration = event.get('duration')
                frequency = event.get('frequency')
                
                cursor = conn.execute("""
                    SELECT id FROM events 
                    WHERE title = ?
                    AND duration = ?
                    AND frequency = ?
                    AND start_time >= ?
                    AND type = 'recurring_instance'
                """, (title, duration, frequency, start_time))
            
            return [row['id'] for row in cursor.fetchall()]
    
    def check_conflicts(self, start_time, end_time, exclude_id=None):
        """
        Check if a time slot conflicts with existing events.
        Uses half-open interval boundaries: adjacent events do not conflict.
        
        Args:
            start_time: ISO format datetime string
            end_time: ISO format datetime string
            exclude_id: Optional event ID to exclude from conflict check (for updates)
        
        Returns:
            True if conflict exists, False if slot is free
        """
        with self.get_connection() as conn:
            return self._has_conflict(
                conn, start_time, end_time, exclude_id=exclude_id
            )
    
    def toggle_lock(self, event_id):
        """
        Toggle the locked status of an event.
        Returns the updated event or None if not found.
        """
        event = self.get_event_by_id(event_id)
        if not event:
            return None
        
        new_locked_status = 0 if event['locked'] else 1
        
        with self.get_connection() as conn:
            conn.execute(
                "UPDATE events SET locked = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_locked_status, event_id)
            )
        
        return self.get_event_by_id(event_id)
    
    def _row_to_dict(self, row):
        """
        Convert SQLite Row object to dictionary matching app.py's event format.
        Maps database field names back to app field names.
        """
        if not row:
            return None
        
        event = {
            'id': row['id'],
            'title': row['title'],
            'priority': row['priority'],
            'type': row['type'],
            'category': row['category'],  # Add category field
            'start': row['start_time'],  # Map back from start_time → start
            'end': row['end_time'],      # Map back from end_time → end
            'locked': bool(row['locked'])
        }
        
        event['notes'] = row['notes'] or ''
        
        # Add optional fields only if they're not NULL
        if row['parent_id'] is not None:
            event['parent_id'] = row['parent_id']
        if row['duration'] is not None:
            event['duration'] = row['duration']
        if row['frequency'] is not None:
            event['frequency'] = row['frequency']
        if row['earliest_start'] is not None:
            event['earliest_start'] = row['earliest_start']
        if row['deadline'] is not None:
            event['deadline'] = row['deadline']
        if row['preferred_time'] is not None:
            event['preferred_time'] = json.loads(row['preferred_time'])
        
        return event
    
    def get_events_in_range(self, start_date, end_date):
        """Return events overlapping the half-open interval [start_date, end_date)."""
        start = parse_datetime(start_date)
        end = parse_datetime(end_date)
        if start is None or end is None or end <= start:
            raise ValueError("A valid date interval is required")
        with self.get_connection() as conn:
            events = (
                self._row_to_dict(row)
                for row in conn.execute("SELECT * FROM events")
            )
            matching = [
                event for event in events
                if parse_datetime(event["start"]) < end
                and parse_datetime(event["end"]) > start
            ]
            return sorted(matching, key=lambda event: parse_datetime(event["start"]))
    
    def get_user_preferences(self, user_id=1):
        """
        Get user preferences for smart scheduling.
        
        Returns:
            Dictionary with sleep hours, work hours, and scheduling preferences
        """
        with self.get_connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM user_preferences WHERE user_id = ?",
                (user_id,)
            )
            row = cursor.fetchone()
            
            if not row:
                # Return defaults if no preferences found
                return {
                    'sleep_start': '23:00',
                    'sleep_end': '07:00',
                    'work_start': '09:00',
                    'work_end': '18:00',
                    'round_to_minutes': 5
                }
            
            return {
                'sleep_start': row['sleep_start'],
                'sleep_end': row['sleep_end'],
                'work_start': row['work_start'],
                'work_end': row['work_end'],
                'round_to_minutes': row['round_to_minutes']
            }
    
    def update_user_preferences(self, preferences, user_id=1):
        """
        Update user preferences for smart scheduling.
        
        Args:
            preferences: Dictionary with sleep_start, sleep_end, work_start, work_end, round_to_minutes
            user_id: User ID (default 1)
        
        Returns:
            Updated preferences dictionary
        """
        with self.get_connection() as conn:
            conn.execute("""
                UPDATE user_preferences 
                SET sleep_start = ?,
                    sleep_end = ?,
                    work_start = ?,
                    work_end = ?,
                    round_to_minutes = ?,
                    updated_at = ?
                WHERE user_id = ?
            """, (
                preferences.get('sleep_start', '23:00'),
                preferences.get('sleep_end', '07:00'),
                preferences.get('work_start', '09:00'),
                preferences.get('work_end', '18:00'),
                preferences.get('round_to_minutes', 5),
                datetime.now().isoformat(timespec="microseconds"),
                user_id
            ))
        
        return self.get_user_preferences(user_id)
    
    def execute_query(self, query, params=None):
        """
        Execute a custom SQL query and return results as list of dictionaries.
        
        Args:
            query: SQL query string
            params: Tuple or list of parameters for the query (optional)
        
        Returns:
            List of event dictionaries
        """
        with self.get_connection() as conn:
            if params:
                cursor = conn.execute(query, params)
            else:
                cursor = conn.execute(query)
            rows = cursor.fetchall()
            return [
                self._row_to_dict(row)
                if {"start_time", "end_time", "type"}.issubset(row.keys())
                else dict(row)
                for row in rows
            ]

    def execute_update(self, query, params=None):
        """Execute one statement and return its affected-row count."""
        with self.get_connection() as conn:
            cursor = conn.execute(query, params or ())
            return cursor.rowcount


# Global database instance
db = DatabaseManager()
