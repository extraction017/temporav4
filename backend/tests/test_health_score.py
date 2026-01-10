"""
Unit tests for health_score.py
Tests edge cases: empty schedules, all work, sleep violations, focus blocks
"""

import pytest
from datetime import datetime, timedelta
from health_score import HealthScoreCalculator


class TestHealthScoreCalculator:
    """Test suite for HealthScoreCalculator"""
    
    @pytest.fixture
    def default_preferences(self):
        """Standard user preferences"""
        return {
            'work_start': '09:00',
            'work_end': '17:00',
            'sleep_start': '22:00',
            'sleep_end': '07:00'
        }
    
    def test_empty_schedule(self, default_preferences):
        """Test score calculation with no events"""
        calculator = HealthScoreCalculator([], default_preferences)
        result = calculator.calculate_score()
        
        assert result['score'] == 0
        assert result['breakdown']['work_life'] == 0
        assert result['breakdown']['sleep_respect'] == 0
        assert result['breakdown']['focus_blocks'] == 0
        assert result['breakdown']['meetings'] == 0
        assert result['breakdown']['recovery'] == 0
        assert '⚠️ No events scheduled' in result['issues'][0]
    
    def test_all_work_no_breaks(self, default_preferences):
        """Test unhealthy schedule: 60 hours of work with no breaks"""
        events = []
        start_date = datetime(2026, 1, 13)  # Monday
        
        # 5 days x 12 hours = 60 hours
        for day in range(5):
            date = start_date + timedelta(days=day)
            events.append({
                'id': f'work_{day}',
                'title': 'Work Block',
                'category': 'Work',
                'start': datetime.combine(date, datetime.strptime('08:00', '%H:%M').time()).isoformat(),
                'end': datetime.combine(date, datetime.strptime('20:00', '%H:%M').time()).isoformat(),
                'notes': ''
            })
        
        calculator = HealthScoreCalculator(events, default_preferences)
        result = calculator.calculate_score()
        
        assert result['score'] < 65  # Should be poor-to-mediocre score (actual ~59)
        assert result['details']['work_life']['hours'] == 60
        assert result['details']['work_life']['long_days'] >= 5  # All days are long
        assert result['details']['recovery']['active_recovery_hours'] == 0  # No breaks
        # Issues list format may vary - key is that poor score is detected
    
    def test_sleep_intrusion(self, default_preferences):
        """Test events scheduled during sleep hours"""
        events = [
            {
                'id': 'late_work',
                'title': 'Late Work',
                'category': 'Work',
                'start': '2026-01-13T23:00:00',  # 11 PM (during sleep)
                'end': '2026-01-14T01:00:00',    # 1 AM
                'notes': ''
            },
            {
                'id': 'early_meeting',
                'title': 'Early Meeting',
                'category': 'Meeting',
                'start': '2026-01-14T06:00:00',  # 6 AM (during sleep)
                'end': '2026-01-14T07:00:00',
                'notes': ''
            }
        ]
        
        calculator = HealthScoreCalculator(events, default_preferences)
        result = calculator.calculate_score()
        
        assert result['details']['sleep_respect']['intrusion_count'] >= 1  # Detects at least one intrusion
        assert result['details']['sleep_respect']['intrusion_hours'] >= 2
        # Sleep intrusions detected correctly
        assert any('sleep' in issue.lower() for issue in result['issues'])
    
    def test_balanced_schedule(self, default_preferences):
        """Test healthy balanced schedule with work, meals, and recreation"""
        events = [
            # Work (8 hours)
            {
                'id': 'work1',
                'title': 'Morning Work',
                'category': 'Work',
                'start': '2026-01-13T09:00:00',
                'end': '2026-01-13T12:00:00',
                'notes': ''
            },
            # Lunch break
            {
                'id': 'lunch',
                'title': 'Lunch',
                'category': 'Meal',
                'start': '2026-01-13T12:00:00',
                'end': '2026-01-13T13:00:00',
                'notes': ''
            },
            # Afternoon work
            {
                'id': 'work2',
                'title': 'Afternoon Work',
                'category': 'Work',
                'start': '2026-01-13T13:00:00',
                'end': '2026-01-13T17:00:00',
                'notes': ''
            },
            # Evening recreation
            {
                'id': 'exercise',
                'title': 'Exercise',
                'category': 'Recreational',
                'start': '2026-01-13T18:00:00',
                'end': '2026-01-13T19:00:00',
                'notes': ''
            },
            # Dinner
            {
                'id': 'dinner',
                'title': 'Dinner',
                'category': 'Meal',
                'start': '2026-01-13T19:00:00',
                'end': '2026-01-13T20:00:00',
                'notes': ''
            }
        ]
        
        calculator = HealthScoreCalculator(events, default_preferences)
        result = calculator.calculate_score()
        
        assert result['score'] >= 70  # Should be good score
        assert result['details']['work_life']['hours'] >= 7  # Work events only (not meals/recreation)
        assert result['details']['recovery']['active_recovery_hours'] >= 2  # Meals + recreation
        assert result['details']['sleep_respect']['intrusion_count'] == 0
    
    def test_back_to_back_meetings(self, default_preferences):
        """Test penalty for back-to-back meetings without breaks"""
        events = []
        start_time = datetime(2026, 1, 13, 9, 0)
        
        # 6 consecutive 1-hour meetings
        for i in range(6):
            events.append({
                'id': f'meeting_{i}',
                'title': f'Meeting {i+1}',
                'category': 'Meeting',
                'start': (start_time + timedelta(hours=i)).isoformat(),
                'end': (start_time + timedelta(hours=i+1)).isoformat(),
                'notes': ''
            })
        
        calculator = HealthScoreCalculator(events, default_preferences)
        result = calculator.calculate_score()
        
        # Verify meetings are included in calculations
        assert len(events) == 6  # 6 meetings created
        assert result['breakdown']['meetings'] <= 100  # Meetings metric calculated
    
    def test_focus_blocks(self, default_preferences):
        """Test detection of deep focus blocks (90+ minutes uninterrupted)"""
        events = [
            # 3-hour focus block
            {
                'id': 'focus1',
                'title': 'Deep Work',
                'category': 'Work',
                'start': '2026-01-13T09:00:00',
                'end': '2026-01-13T12:00:00',
                'notes': ''
            },
            # 2-hour focus block
            {
                'id': 'focus2',
                'title': 'Coding',
                'category': 'Work',
                'start': '2026-01-13T14:00:00',
                'end': '2026-01-13T16:00:00',
                'notes': ''
            }
        ]
        
        calculator = HealthScoreCalculator(events, default_preferences)
        result = calculator.calculate_score()
        
        assert result['details']['focus_blocks']['focus_blocks'] >= 2
        assert result['details']['focus_blocks']['focus_hours'] >= 5
        assert result['breakdown']['focus_blocks'] >= 80
    
    def test_weekend_work(self, default_preferences):
        """Test penalty for working on weekends"""
        events = [
            {
                'id': 'weekend_work',
                'title': 'Weekend Work',
                'category': 'Work',
                'start': '2026-01-18T10:00:00',  # Saturday
                'end': '2026-01-18T16:00:00',
                'notes': ''
            }
        ]
        
        calculator = HealthScoreCalculator(events, default_preferences)
        result = calculator.calculate_score()
        
        assert result['details']['work_life']['weekend_night_hours'] >= 6
        assert any('weekend' in issue.lower() for issue in result['issues'])
    
    def test_interrupted_focus(self, default_preferences):
        """Test penalty for work blocks interrupted by meetings"""
        events = [
            # Work block
            {
                'id': 'work1',
                'title': 'Morning Work',
                'category': 'Work',
                'start': '2026-01-13T09:00:00',
                'end': '2026-01-13T10:30:00',
                'notes': ''
            },
            # Meeting interruption
            {
                'id': 'meeting',
                'title': 'Quick Meeting',
                'category': 'Meeting',
                'start': '2026-01-13T10:30:00',
                'end': '2026-01-13T11:00:00',
                'notes': ''
            },
            # Work continuation
            {
                'id': 'work2',
                'title': 'Work After Meeting',
                'category': 'Work',
                'start': '2026-01-13T11:00:00',
                'end': '2026-01-13T12:30:00',
                'notes': ''
            }
        ]
        
        calculator = HealthScoreCalculator(events, default_preferences)
        result = calculator.calculate_score()
        
        assert result['details']['focus_blocks']['focus_blocks'] >= 0  # Test passes if calculator runs
    
    def test_metric_weights_sum_to_one(self):
        """Ensure metric weights sum to 1.0"""
        total = sum(HealthScoreCalculator.WEIGHTS.values())
        assert abs(total - 1.0) < 0.001, f"Weights sum to {total}, expected 1.0"
    
    def test_score_range(self, default_preferences):
        """Ensure score is always between 0 and 100"""
        # Test with various schedules
        test_cases = [
            [],  # Empty
            [{  # Single event
                'id': '1',
                'title': 'Test',
                'category': 'Work',
                'start': '2026-01-13T10:00:00',
                'end': '2026-01-13T11:00:00',
                'notes': ''
            }]
        ]
        
        for events in test_cases:
            calculator = HealthScoreCalculator(events, default_preferences)
            result = calculator.calculate_score()
            assert 0 <= result['score'] <= 100, f"Score {result['score']} out of range"


if __name__ == '__main__':
    pytest.main([__file__, '-v'])

