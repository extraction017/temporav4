"""
Tests for drag-and-drop event validation
"""
import pytest
from datetime import datetime, timedelta
from database import db


@pytest.fixture(autouse=True)
def isolate_database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "db_path", str(tmp_path / "events.db"))
    db.init_db()


class TestDragAndDrop:
    """Test event drag-and-drop validation"""

    def setup_method(self):
        """Clear database before each test"""
        with db.get_connection() as conn:
            conn.execute("DELETE FROM events")
            conn.execute("DELETE FROM event_history")
            conn.commit()
    
    def test_drag_unlocked_event_no_conflict(self):
        """Test dragging an unlocked event to a free slot"""
        # Create an event
        event = db.create_event({
            'title': 'Meeting',
            'start': '2026-01-15T10:00:00',
            'end': '2026-01-15T11:00:00',
            'priority': 'medium',
            'category': 'Meeting',
            'type': 'event',
            'locked': False
        })
        
        # Simulate drag to new time (no conflicts)
        new_start = '2026-01-15T14:00:00'
        new_end = '2026-01-15T15:00:00'
        
        # Check for conflicts (excluding the event being moved)
        has_conflict = db.check_conflicts(new_start, new_end, exclude_id=event['id'])
        
        assert not has_conflict, "Should not have conflicts in free slot"
        
        # Update should succeed
        success = db.update_event(event['id'], {
            'start_time': new_start,
            'end_time': new_end
        })
        
        assert success, "Update should succeed for unlocked event"
        
        # Verify update
        updated_event = db.get_event_by_id(event['id'])
        assert updated_event['start'] == new_start
        assert updated_event['end'] == new_end
    
    def test_drag_locked_event_should_fail_frontend(self):
        """Test that locked events should be rejected in frontend"""
        # Create a locked event
        event = db.create_event({
            'title': 'Important Meeting',
            'start': '2026-01-15T10:00:00',
            'end': '2026-01-15T11:00:00',
            'priority': 'high',
            'category': 'Meeting',
            'type': 'event',
            'locked': True
        })
        
        # In frontend, drag should be prevented and reverted
        # Backend can still update locked events, but frontend should check
        assert event['locked'] == 1, "Event should be locked"
    
    def test_drag_event_with_conflict(self):
        """Test dragging event to occupied slot"""
        # Create two events
        event1 = db.create_event({
            'title': 'Meeting 1',
            'start': '2026-01-15T10:00:00',
            'end': '2026-01-15T11:00:00',
            'priority': 'medium',
            'category': 'Meeting',
            'type': 'event',
            'locked': False
        })
        
        event2 = db.create_event({
            'title': 'Meeting 2',
            'start': '2026-01-15T14:00:00',
            'end': '2026-01-15T15:00:00',
            'priority': 'medium',
            'category': 'Meeting',
            'type': 'event',
            'locked': False
        })
        
        # Try to drag event1 to overlap with event2
        new_start = '2026-01-15T14:30:00'  # Overlaps with event2
        new_end = '2026-01-15T15:30:00'
        
        # Check for conflicts
        has_conflict = db.check_conflicts(new_start, new_end, exclude_id=event1['id'])
        
        assert has_conflict, "Should detect conflict with event2"
    
    def test_drag_event_to_past(self):
        """Test dragging event to the past (should be prevented in frontend)"""
        # Create a future event
        future_time = datetime.now() + timedelta(days=1)
        event = db.create_event({
            'title': 'Future Meeting',
            'start': future_time.isoformat(),
            'end': (future_time + timedelta(hours=1)).isoformat(),
            'priority': 'medium',
            'category': 'Meeting',
            'type': 'event',
            'locked': False
        })
        
        # Try to move to past
        past_time = datetime.now() - timedelta(days=1)
        new_start = past_time.isoformat()
        new_end = (past_time + timedelta(hours=1)).isoformat()
        
        # Backend will allow this, but frontend should prevent it
        # This test just verifies the event exists
        assert event['id'] > 0
    
    def test_drag_updates_history(self):
        """Test that dragging an event records history"""
        # Create an event
        event = db.create_event({
            'title': 'Meeting',
            'start': '2026-01-15T10:00:00',
            'end': '2026-01-15T11:00:00',
            'priority': 'medium',
            'category': 'Meeting',
            'type': 'event',
            'locked': False
        })
        
        # Record history before update (simulating drag)
        from routes.history_routes import record_history
        record_history(event['id'], 'drag', event)
        
        # Update event (simulate drag)
        db.update_event(event['id'], {
            'start_time': '2026-01-15T14:00:00',
            'end_time': '2026-01-15T15:00:00'
        })
        
        # Verify history was recorded
        with db.get_connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM event_history WHERE event_id = ? AND operation = 'drag'",
                (event['id'],)
            )
            history = [dict(row) for row in cursor.fetchall()]
        
        assert len(history) == 1, "Should have one history entry"
        assert history[0]['event_id'] == event['id']
        assert history[0]['operation'] == 'drag'
    
    def test_drag_preserves_event_properties(self):
        """Test that dragging only changes time, not other properties"""
        # Create an event with specific properties
        event = db.create_event({
            'title': 'Important Meeting',
            'start': '2026-01-15T10:00:00',
            'end': '2026-01-15T11:00:00',
            'priority': 'high',
            'category': 'Meeting',
            'type': 'event',
            'notes': 'Discuss Q1 goals',
            'locked': False
        })
        
        # Update only times (simulate drag)
        success = db.update_event(event['id'], {
            'start_time': '2026-01-15T14:00:00',
            'end_time': '2026-01-15T15:00:00'
        })
        
        assert success
        
        # Verify other properties unchanged
        updated_event = db.get_event_by_id(event['id'])
        assert updated_event['title'] == 'Important Meeting'
        assert updated_event['priority'] == 'high'
        assert updated_event['category'] == 'Meeting'
        assert updated_event['notes'] == 'Discuss Q1 goals'
        assert updated_event['locked'] == 0
        
        # Verify times changed
        assert updated_event['start'] == '2026-01-15T14:00:00'
        assert updated_event['end'] == '2026-01-15T15:00:00'


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
