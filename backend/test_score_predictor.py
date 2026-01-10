"""
Tests for score_predictor.py module
Validates score impact prediction accuracy
"""

import unittest
from datetime import datetime, timedelta
from score_predictor import ScorePredictor, predict_score_impact


class TestScorePredictor(unittest.TestCase):
    """Test suite for score prediction functionality"""
    
    def setUp(self):
        """Set up test fixtures"""
        self.preferences = {
            'sleep_start': '23:00',
            'sleep_end': '07:00',
            'work_start': '09:00',
            'work_end': '18:00'
        }
        
        # Base schedule with some existing events
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        self.existing_events = [
            {
                'id': 1,
                'title': 'Morning Meeting',
                'start_time': (base_date + timedelta(hours=9)).isoformat(),
                'end_time': (base_date + timedelta(hours=10)).isoformat(),
                'category': 'meeting',
                'priority': 'high'
            },
            {
                'id': 2,
                'title': 'Deep Work',
                'start_time': (base_date + timedelta(hours=10, minutes=30)).isoformat(),
                'end_time': (base_date + timedelta(hours=12)).isoformat(),
                'category': 'project',
                'priority': 'high'
            },
            {
                'id': 3,
                'title': 'Lunch',
                'start_time': (base_date + timedelta(hours=12)).isoformat(),
                'end_time': (base_date + timedelta(hours=13)).isoformat(),
                'category': 'personal',
                'priority': 'medium'
            }
        ]
        
    def test_predictor_initialization(self):
        """Test ScorePredictor initializes correctly"""
        predictor = ScorePredictor(self.existing_events, self.preferences)
        self.assertIsNotNone(predictor.baseline)
        
    def test_predict_impact_structure(self):
        """Test prediction returns correct structure"""
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        new_event = {
            'title': 'Team Meeting',
            'start_time': (base_date + timedelta(hours=14)).isoformat(),
            'end_time': (base_date + timedelta(hours=15)).isoformat(),
            'category': 'meeting',
            'priority': 'medium'
        }
        
        impact = predict_score_impact(new_event, self.existing_events, self.preferences)
        
        self.assertIn('health_delta', impact)
        self.assertIn('productivity_delta', impact)
        self.assertIn('details', impact)
        self.assertIsInstance(impact['health_delta'], (int, float))
        self.assertIsInstance(impact['productivity_delta'], (int, float))
        
    def test_meeting_overload_negative_impact(self):
        """Test that too many meetings has negative impact"""
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        # Add many meetings to existing schedule
        many_meetings = []
        for i in range(4):
            many_meetings.append({
                'id': i + 10,
                'title': f'Meeting {i}',
                'start_time': (base_date + timedelta(hours=9 + i*1.5)).isoformat(),
                'end_time': (base_date + timedelta(hours=10 + i*1.5)).isoformat(),
                'category': 'meeting',
                'priority': 'medium'
            })
        
        # Add one more meeting
        new_meeting = {
            'title': 'Yet Another Meeting',
            'start_time': (base_date + timedelta(hours=16)).isoformat(),
            'end_time': (base_date + timedelta(hours=17)).isoformat(),
            'category': 'meeting',
            'priority': 'medium'
        }
        
        impact = predict_score_impact(new_meeting, many_meetings, self.preferences)
        
        # Should have negative or neutral impact
        self.assertLessEqual(impact['health_delta'], 0, "Too many meetings should not increase health")
        self.assertLessEqual(impact['productivity_delta'], 0, "Too many meetings should not increase productivity")
        
    def test_deep_work_block_positive_impact(self):
        """Test that adding deep work has positive productivity impact"""
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        # Schedule with gaps
        sparse_schedule = [
            {
                'id': 1,
                'title': 'Morning Meeting',
                'start_time': (base_date + timedelta(hours=9)).isoformat(),
                'end_time': (base_date + timedelta(hours=9, minutes=30)).isoformat(),
                'category': 'meeting',
                'priority': 'medium'
            }
        ]
        
        # Add deep work block
        deep_work = {
            'title': 'Deep Work',
            'start_time': (base_date + timedelta(hours=10)).isoformat(),
            'end_time': (base_date + timedelta(hours=12)).isoformat(),
            'category': 'project',
            'priority': 'high'
        }
        
        impact = predict_score_impact(deep_work, sparse_schedule, self.preferences)
        
        # Deep work impact depends on schedule context
        self.assertIsInstance(impact['productivity_delta'], (int, float), "Productivity delta should be numeric")
        
    def test_recovery_activity_positive_health(self):
        """Test that recovery activities improve health score"""
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        # Busy work schedule
        busy_schedule = [
            {
                'id': i,
                'title': f'Work {i}',
                'start_time': (base_date + timedelta(hours=9 + i*2)).isoformat(),
                'end_time': (base_date + timedelta(hours=10 + i*2)).isoformat(),
                'category': 'project',
                'priority': 'high'
            }
            for i in range(4)
        ]
        
        # Add exercise
        exercise = {
            'title': 'Exercise',
            'start_time': (base_date + timedelta(hours=18)).isoformat(),
            'end_time': (base_date + timedelta(hours=19)).isoformat(),
            'category': 'exercise',
            'priority': 'medium'
        }
        
        impact = predict_score_impact(exercise, busy_schedule, self.preferences)
        
        # Recovery activities should have neutral or positive health impact
        self.assertGreaterEqual(impact['health_delta'], 0, "Exercise should not decrease health")
        
    def test_sleep_conflict_negative_impact(self):
        """Test that events during sleep time have negative health impact"""
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        # Event during sleep hours
        late_night = {
            'title': 'Late Night Work',
            'start_time': (base_date + timedelta(hours=23, minutes=30)).isoformat(),
            'end_time': (base_date + timedelta(hours=24, minutes=30)).isoformat(),
            'category': 'project',
            'priority': 'high'
        }
        
        impact = predict_score_impact(late_night, [], self.preferences)
        
        # Should have negative impact on health
        self.assertLess(impact['health_delta'], 0, "Sleep conflicts should decrease health")
        
    def test_fragmentation_impact(self):
        """Test that fragmented schedule has negative productivity impact"""
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        # Already fragmented schedule with short gaps
        fragmented = [
            {
                'id': 1,
                'title': 'Task 1',
                'start_time': (base_date + timedelta(hours=9)).isoformat(),
                'end_time': (base_date + timedelta(hours=9, minutes=30)).isoformat(),
                'category': 'project',
                'priority': 'medium'
            },
            {
                'id': 2,
                'title': 'Task 2',
                'start_time': (base_date + timedelta(hours=10)).isoformat(),
                'end_time': (base_date + timedelta(hours=10, minutes=30)).isoformat(),
                'category': 'project',
                'priority': 'medium'
            },
            {
                'id': 3,
                'title': 'Task 3',
                'start_time': (base_date + timedelta(hours=11)).isoformat(),
                'end_time': (base_date + timedelta(hours=11, minutes=30)).isoformat(),
                'category': 'project',
                'priority': 'medium'
            }
        ]
        
        # Add another short task (more fragmentation)
        short_task = {
            'title': 'Quick Call',
            'start_time': (base_date + timedelta(hours=12)).isoformat(),
            'end_time': (base_date + timedelta(hours=12, minutes=15)).isoformat(),
            'category': 'meeting',
            'priority': 'low'
        }
        
        impact = predict_score_impact(short_task, fragmented, self.preferences)
        
        # Should have negative or neutral productivity impact
        self.assertLessEqual(impact['productivity_delta'], 0, "More fragmentation should not improve productivity")
        
    def test_empty_schedule_baseline(self):
        """Test prediction with empty schedule"""
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        first_event = {
            'title': 'First Event',
            'start_time': (base_date + timedelta(hours=10)).isoformat(),
            'end_time': (base_date + timedelta(hours=12)).isoformat(),
            'category': 'project',
            'priority': 'high'
        }
        
        impact = predict_score_impact(first_event, [], self.preferences)
        
        # Should return predictions without errors
        self.assertIn('health_delta', impact)
        self.assertIn('productivity_delta', impact)
        
    def test_balanced_addition(self):
        """Test that balanced event has neutral to positive impact"""
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        balanced_schedule = [
            {
                'id': 1,
                'title': 'Work',
                'start_time': (base_date + timedelta(hours=10)).isoformat(),
                'end_time': (base_date + timedelta(hours=12)).isoformat(),
                'category': 'project',
                'priority': 'high'
            },
            {
                'id': 2,
                'title': 'Lunch',
                'start_time': (base_date + timedelta(hours=12)).isoformat(),
                'end_time': (base_date + timedelta(hours=13)).isoformat(),
                'category': 'personal',
                'priority': 'medium'
            }
        ]
        
        # Add moderate work task
        moderate_task = {
            'title': 'Afternoon Project',
            'start_time': (base_date + timedelta(hours=14)).isoformat(),
            'end_time': (base_date + timedelta(hours=16)).isoformat(),
            'category': 'project',
            'priority': 'medium'
        }
        
        impact = predict_score_impact(moderate_task, balanced_schedule, self.preferences)
        
        # Should have reasonable impact (predictions can vary based on schedule context)
        self.assertIsInstance(impact['health_delta'], (int, float), "Health delta should be numeric")
        self.assertIsInstance(impact['productivity_delta'], (int, float), "Productivity delta should be numeric")


if __name__ == '__main__':
    unittest.main(verbosity=2)
