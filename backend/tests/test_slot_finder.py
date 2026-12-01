"""
Unit tests for slot_finder.py
Tests conflict detection, locked events, work hour restrictions, scoring algorithm
"""

import pytest
from datetime import datetime, timedelta
from scheduling.slot_finder import find_available_slot
from scheduling.core import find_candidate_slots, score_candidate
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))


class TestSlotFinder:
    """Test suite for slot_finder module"""
    
    @pytest.fixture
    def default_preferences(self):
        """Standard user preferences"""
        return {
            'work_start': '09:00',
            'work_end': '17:00',
            'sleep_start': '22:00',
            'sleep_end': '07:00',
            'round_to_minutes': 15
        }
    
    @pytest.fixture
    def mock_db(self, monkeypatch, default_preferences):
        """Mock database calls for testing"""
        class MockDB:
            def __init__(self):
                self.events = []
            
            def get_user_preferences(self):
                return default_preferences
            
            def get_all_events(self):
                return self.events
            
            def check_conflicts(self, start, end):
                """Returns True if conflict exists, False if slot is available"""
                for event in self.events:
                    event_start = datetime.fromisoformat(event['start'])
                    event_end = datetime.fromisoformat(event['end'])
                    slot_start = datetime.fromisoformat(start)
                    slot_end = datetime.fromisoformat(end)
                    
                    # Check for overlap
                    if slot_start < event_end and slot_end > event_start:
                        return True  # Conflict exists
                return False  # No conflict
            
            def set_events(self, events):
                """Helper to set test events"""
                self.events = events
        
        mock_db = MockDB()
        
        # Mock the database module
        from scheduling import slot_finder
        monkeypatch.setattr(slot_finder, 'db', mock_db)
        
        return mock_db
    
    def test_find_slot_in_empty_schedule(self, mock_db):
        """Test finding slot when no events exist"""
        start_time = datetime(2026, 1, 13, 9, 0)  # Monday 9 AM
        end_time = datetime(2026, 1, 13, 17, 0)   # Monday 5 PM
        duration = timedelta(hours=1)
        
        result = find_available_slot(start_time, end_time, duration)
        
        assert result is not None
        slot_start, slot_end = result
        assert slot_end - slot_start == duration
        assert start_time <= slot_start < end_time
    
    def test_no_slot_available(self, mock_db):
        """Test when entire time range is blocked"""
        # Fill the entire day with events
        mock_db.set_events([{
            'id': '1',
            'title': 'All Day Block',
            'category': 'Meeting',
            'start': '2026-01-13T09:00:00',
            'end': '2026-01-13T17:00:00',
            'is_locked': False
        }])
        
        start_time = datetime(2026, 1, 13, 9, 0)
        end_time = datetime(2026, 1, 13, 17, 0)
        duration = timedelta(hours=1)
        
        result = find_available_slot(start_time, end_time, duration)
        
        assert result is None
    
    def test_avoid_conflicts(self, mock_db):
        """Test that slot finder avoids conflicting with existing events"""
        mock_db.set_events([{
            'id': '1',
            'title': 'Meeting',
            'category': 'Meeting',
            'start': '2026-01-13T10:00:00',
            'end': '2026-01-13T11:00:00',
            'is_locked': False
        }])
        
        # Try to find slot that overlaps with meeting
        start_time = datetime(2026, 1, 13, 9, 0)
        end_time = datetime(2026, 1, 13, 17, 0)
        duration = timedelta(hours=2)
        
        result = find_available_slot(start_time, end_time, duration)
        
        assert result is not None
        slot_start, slot_end = result
        
        # Verify no overlap with existing meeting
        meeting_start = datetime(2026, 1, 13, 10, 0)
        meeting_end = datetime(2026, 1, 13, 11, 0)
        
        assert slot_end <= meeting_start or slot_start >= meeting_end
    
    def test_respect_work_hours(self, mock_db):
        """Test that slots are only found during work hours"""
        start_time = datetime(2026, 1, 13, 6, 0)  # Before work hours
        end_time = datetime(2026, 1, 13, 23, 0)   # After work hours
        duration = timedelta(hours=1)
        
        result = find_available_slot(start_time, end_time, duration)
        
        assert result is not None
        slot_start, slot_end = result
        
        # Should be within work hours (9 AM - 5 PM)
        work_start = datetime(2026, 1, 13, 9, 0)
        work_end = datetime(2026, 1, 13, 17, 0)
        
        assert slot_start >= work_start
        assert slot_end <= work_end
    
    def test_skip_sleep_hours(self, mock_db):
        """Test that sleep hours are avoided"""
        # Try to find slot during sleep time
        start_time = datetime(2026, 1, 13, 22, 0)  # 10 PM (sleep time)
        end_time = datetime(2026, 1, 14, 17, 0)
        duration = timedelta(hours=1)
        
        result = find_available_slot(start_time, end_time, duration)
        
        assert result is not None
        slot_start, slot_end = result
        
        # Should be after wake time (7 AM) next day
        assert slot_start >= datetime(2026, 1, 14, 7, 0)
    
    def test_slot_rounding(self, mock_db):
        """Test that slots are rounded to user preference (15 min intervals)"""
        start_time = datetime(2026, 1, 13, 9, 7)  # 9:07 AM
        end_time = datetime(2026, 1, 13, 17, 0)
        duration = timedelta(hours=1)
        
        result = find_available_slot(start_time, end_time, duration)
        
        assert result is not None
        slot_start, slot_end = result
        
        # Should be rounded to 15-minute intervals
        assert slot_start.minute % 15 == 0
        assert slot_end.minute % 15 == 0
    
    def test_multiple_day_search(self, mock_db):
        """Test finding slot across multiple days when first day is full"""
        # Block Monday entirely
        mock_db.set_events([{
            'id': '1',
            'title': 'Monday Full',
            'category': 'Work',
            'start': '2026-01-13T09:00:00',
            'end': '2026-01-13T17:00:00',
            'is_locked': False
        }])
        
        start_time = datetime(2026, 1, 13, 9, 0)  # Monday
        end_time = datetime(2026, 1, 15, 17, 0)   # Wednesday
        duration = timedelta(hours=1)
        
        result = find_available_slot(start_time, end_time, duration)
        
        assert result is not None
        slot_start, slot_end = result
        
        # Should be on Tuesday or later
        assert slot_start >= datetime(2026, 1, 14, 0, 0)
    
    def test_slots_outside_work_hours_are_ineligible(self, mock_db):
        start = datetime(2026, 1, 13, 20)
        assert find_available_slot(start, start + timedelta(hours=2), timedelta(hours=1)) is None

    def test_score_prefers_spacing(self, default_preferences):
        meeting = [{"start": "2026-01-13T10:00:00", "end": "2026-01-13T11:00:00"}]
        start = datetime(2026, 1, 13, 11)
        end = datetime(2026, 1, 13, 13)
        candidates = find_candidate_slots({"duration": 60}, meeting, default_preferences, start, end, start)

        assert candidates[0][1] == start + timedelta(minutes=15)

    def test_scores_penalize_heavier_days(self, default_preferences):
        commitment = [{"start": "2026-01-13T09:00:00", "end": "2026-01-13T13:00:00"}]
        busy = datetime(2026, 1, 13, 16)
        light = busy + timedelta(days=1)
        duration = timedelta(hours=1)
        deadline = datetime(2026, 1, 14, 18)
        busy_score = score_candidate({}, busy, busy + duration, commitment, default_preferences, deadline)
        light_score = score_candidate({}, light, light + duration, commitment, default_preferences, deadline)

        assert light_score > busy_score

    def test_preferred_time_improves_candidate_ranking(self, default_preferences):
        start = datetime(2026, 1, 13, 9)
        end = datetime(2026, 1, 13, 13)
        task = {"duration": 60, "preferred_time": {"enabled": True, "start": "10:00", "end": "11:00"}}

        candidates = find_candidate_slots(task, [], default_preferences, start, end, start)

        assert candidates[0][1] == datetime(2026, 1, 13, 10)
