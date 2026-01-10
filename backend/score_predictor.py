"""
Score Impact Predictor

Lightweight module for predicting how adding/modifying an event will impact
health and productivity scores WITHOUT fully recalculating them.

Uses approximate delta calculations based on score algorithm logic.
"""

from datetime import datetime, timedelta
from functools import lru_cache
import json


class ScorePredictor:
    """Predicts score impact of adding/modifying events"""
    
    # Score weight constants (from health_score.py and productivity_score.py)
    HEALTH_WEIGHTS = {
        'work_life_balance': 0.25,
        'sleep_respect': 0.20,
        'focus_blocks': 0.20,
        'meeting_load': 0.15,
        'recovery': 0.20
    }
    
    PRODUCTIVITY_WEIGHTS = {
        'block_structure': 0.30,
        'fragmentation': 0.15,
        'schedule_balance': 0.20,
        'meeting_efficiency': 0.20,
        'recovery_support': 0.15
    }
    
    # Thresholds
    DEEP_WORK_THRESHOLD = 90  # minutes
    MAX_WORK_HOURS_WEEK = 45
    MAX_WORK_HOURS_DAY = 10
    RECOVERY_WEIGHT = 4  # Recreational/Meal events worth 4x
    
    def __init__(self, existing_events, preferences):
        """
        Initialize predictor with current schedule context
        
        Args:
            existing_events: List of existing events
            preferences: User preferences dict
        """
        # Normalize field names (start_time/end_time -> start/end)
        self.existing_events = [self._normalize_event(e) for e in existing_events]
        self.preferences = preferences
        
        # Pre-calculate current metrics for delta calculations
        self._calculate_baseline_metrics()
    
    def _normalize_event(self, event):
        """Normalize event field names for consistent access"""
        normalized = event.copy()
        if 'start_time' in normalized and 'start' not in normalized:
            normalized['start'] = normalized['start_time']
        if 'end_time' in normalized and 'end' not in normalized:
            normalized['end'] = normalized['end_time']
        return normalized
    
    def _calculate_baseline_metrics(self):
        """Calculate current schedule metrics for comparison"""
        self.baseline = {
            'total_work_hours': self._get_total_work_hours(),
            'deep_work_blocks': self._count_deep_work_blocks(),
            'meeting_hours': self._get_meeting_hours(),
            'recovery_hours': self._get_recovery_hours(),
            'context_switches': self._count_context_switches(),
            'sleep_conflicts': self._count_sleep_conflicts(),
            'long_days': self._count_long_days()
        }
    
    def predict_impact(self, new_event):
        """
        Predict health and productivity score impact of adding an event
        
        Args:
            new_event: Event dict with title, start, end, category, etc.
            
        Returns:
            dict with 'health_delta' and 'productivity_delta' (approximate changes)
        """
        # Calculate what metrics would change
        deltas = self._calculate_metric_deltas(new_event)
        
        # Convert metric deltas to score deltas
        health_delta = self._predict_health_delta(deltas)
        productivity_delta = self._predict_productivity_delta(deltas)
        
        return {
            'health_delta': round(health_delta, 1),
            'productivity_delta': round(productivity_delta, 1),
            'details': deltas
        }
    
    def _calculate_metric_deltas(self, new_event):
        """Calculate how metrics would change with new event"""
        # Normalize field names
        new_event = self._normalize_event(new_event)
        
        category = new_event.get('category', 'Personal')
        start = datetime.fromisoformat(new_event['start'].replace('Z', '+00:00'))
        end = datetime.fromisoformat(new_event['end'].replace('Z', '+00:00'))
        duration_hours = (end - start).total_seconds() / 3600
        
        deltas = {
            'work_hours_delta': 0,
            'meeting_hours_delta': 0,
            'recovery_hours_delta': 0,
            'deep_work_blocks_delta': 0,
            'context_switches_delta': 0,
            'sleep_conflict': False,
            'long_day_risk': False
        }
        
        # Work hours impact
        if category in ['Work', 'Meeting']:
            deltas['work_hours_delta'] = duration_hours
            if category == 'Meeting':
                deltas['meeting_hours_delta'] = duration_hours
        
        # Recovery hours impact (Recreational/Meal worth 4x)
        if category in ['Recreational', 'Meal']:
            deltas['recovery_hours_delta'] = duration_hours * self.RECOVERY_WEIGHT
        
        # Deep work block impact (90+ minute uninterrupted work)
        if category == 'Work' and (end - start).total_seconds() >= self.DEEP_WORK_THRESHOLD * 60:
            # Check if it would actually be uninterrupted
            if self._is_uninterrupted_slot(start, end):
                deltas['deep_work_blocks_delta'] = 1
        
        # Context switch impact (category transitions)
        deltas['context_switches_delta'] = self._count_new_context_switches(new_event)
        
        # Sleep conflict check
        deltas['sleep_conflict'] = self._conflicts_with_sleep(start, end)
        
        # Long day risk (adding to a day with 10+ hours already)
        deltas['long_day_risk'] = self._creates_long_day(new_event)
        
        return deltas
    
    def _predict_health_delta(self, deltas):
        """Predict health score change from metric deltas"""
        delta = 0
        
        # Work/Life Balance (25%)
        work_delta = deltas['work_hours_delta']
        if work_delta > 0:
            # Penalty for approaching/exceeding limits
            new_total = self.baseline['total_work_hours'] + work_delta
            if new_total > self.MAX_WORK_HOURS_WEEK:
                delta -= 5 * self.HEALTH_WEIGHTS['work_life_balance'] * 100
            elif new_total > 40:
                delta -= 2 * self.HEALTH_WEIGHTS['work_life_balance'] * 100
        
        # Long day risk
        if deltas['long_day_risk']:
            delta -= 3 * self.HEALTH_WEIGHTS['work_life_balance'] * 100
        
        # Sleep Respect (20%)
        if deltas['sleep_conflict']:
            delta -= 15 * self.HEALTH_WEIGHTS['sleep_respect'] * 100  # Major penalty
        
        # Focus Blocks (20%)
        if deltas['deep_work_blocks_delta'] > 0:
            delta += 5 * self.HEALTH_WEIGHTS['focus_blocks'] * 100
        
        # Meeting Load (15%)
        meeting_delta = deltas['meeting_hours_delta']
        if meeting_delta > 0:
            # Penalty if meetings become high % of work
            current_meeting_pct = (self.baseline['meeting_hours'] / max(self.baseline['total_work_hours'], 1)) * 100
            new_meeting_pct = ((self.baseline['meeting_hours'] + meeting_delta) / 
                              max(self.baseline['total_work_hours'] + deltas['work_hours_delta'], 1)) * 100
            if new_meeting_pct > 40:
                delta -= 3 * self.HEALTH_WEIGHTS['meeting_load'] * 100
        
        # Recovery Time (20%)
        recovery_delta = deltas['recovery_hours_delta']
        if recovery_delta > 0:
            # Boost for adding recovery
            delta += min(8, recovery_delta * 0.5) * self.HEALTH_WEIGHTS['recovery'] * 100
        
        return delta
    
    def _predict_productivity_delta(self, deltas):
        """Predict productivity score change from metric deltas"""
        delta = 0
        
        # Block Structure (30%)
        if deltas['deep_work_blocks_delta'] > 0:
            delta += 6 * self.PRODUCTIVITY_WEIGHTS['block_structure'] * 100
        
        # Fragmentation (15%)
        context_delta = deltas['context_switches_delta']
        if context_delta > 0:
            # Penalty for increased fragmentation
            delta -= min(5, context_delta * 2) * self.PRODUCTIVITY_WEIGHTS['fragmentation'] * 100
        elif context_delta < 0:
            # Boost for reduced fragmentation
            delta += abs(context_delta) * 2 * self.PRODUCTIVITY_WEIGHTS['fragmentation'] * 100
        
        # Schedule Balance (20%)
        work_delta = deltas['work_hours_delta']
        if work_delta > 0:
            # Check utilization impact
            # Optimal is 75-85% scheduled
            # This is simplified - full calculation would need available hours
            pass  # Neutral for now
        
        # Meeting Efficiency (20%)
        # Meetings followed by work within 2h are efficient
        # This needs temporal context, simplified here
        pass
        
        # Recovery Support (15%)
        recovery_delta = deltas['recovery_hours_delta']
        if recovery_delta > 0:
            delta += min(5, recovery_delta * 0.4) * self.PRODUCTIVITY_WEIGHTS['recovery_support'] * 100
        
        return delta
    
    def _get_total_work_hours(self):
        """Calculate total work hours in current schedule"""
        total = 0
        for event in self.existing_events:
            if event.get('category') in ['Work', 'Meeting']:
                start = datetime.fromisoformat(event['start'].replace('Z', '+00:00'))
                end = datetime.fromisoformat(event['end'].replace('Z', '+00:00'))
                total += (end - start).total_seconds() / 3600
        return total
    
    def _get_meeting_hours(self):
        """Calculate total meeting hours"""
        total = 0
        for event in self.existing_events:
            if event.get('category') == 'Meeting':
                start = datetime.fromisoformat(event['start'].replace('Z', '+00:00'))
                end = datetime.fromisoformat(event['end'].replace('Z', '+00:00'))
                total += (end - start).total_seconds() / 3600
        return total
    
    def _get_recovery_hours(self):
        """Calculate total recovery hours (weighted)"""
        total = 0
        for event in self.existing_events:
            if event.get('category') in ['Recreational', 'Meal']:
                start = datetime.fromisoformat(event['start'].replace('Z', '+00:00'))
                end = datetime.fromisoformat(event['end'].replace('Z', '+00:00'))
                total += ((end - start).total_seconds() / 3600) * self.RECOVERY_WEIGHT
        return total
    
    def _count_deep_work_blocks(self):
        """Count 90+ minute uninterrupted work blocks"""
        work_events = [e for e in self.existing_events if e.get('category') == 'Work']
        count = 0
        for event in work_events:
            start = datetime.fromisoformat(event['start'].replace('Z', '+00:00'))
            end = datetime.fromisoformat(event['end'].replace('Z', '+00:00'))
            duration = (end - start).total_seconds() / 60
            if duration >= self.DEEP_WORK_THRESHOLD:
                count += 1
        return count
    
    def _count_context_switches(self):
        """Count category transitions"""
        if not self.existing_events:
            return 0
        
        sorted_events = sorted(self.existing_events, key=lambda e: e['start'])
        switches = 0
        for i in range(len(sorted_events) - 1):
            if sorted_events[i].get('category') != sorted_events[i + 1].get('category'):
                switches += 1
        return switches
    
    def _count_sleep_conflicts(self):
        """Count events during sleep hours"""
        sleep_start = self.preferences.get('sleep_start', '23:00')
        sleep_end = self.preferences.get('sleep_end', '07:00')
        
        count = 0
        for event in self.existing_events:
            if self._conflicts_with_sleep_time(event['start'], event['end'], sleep_start, sleep_end):
                count += 1
        return count
    
    def _count_long_days(self):
        """Count days with 10+ work hours"""
        # Group by date and sum hours
        daily_hours = {}
        for event in self.existing_events:
            if event.get('category') in ['Work', 'Meeting']:
                start = datetime.fromisoformat(event['start'].replace('Z', '+00:00'))
                end = datetime.fromisoformat(event['end'].replace('Z', '+00:00'))
                date = start.date()
                hours = (end - start).total_seconds() / 3600
                daily_hours[date] = daily_hours.get(date, 0) + hours
        
        return sum(1 for h in daily_hours.values() if h > 10)
    
    def _is_uninterrupted_slot(self, start, end):
        """Check if time slot is uninterrupted by other events"""
        for event in self.existing_events:
            event_start = datetime.fromisoformat(event['start'].replace('Z', '+00:00'))
            event_end = datetime.fromisoformat(event['end'].replace('Z', '+00:00'))
            
            # Check overlap
            if (start < event_end and end > event_start):
                return False
        return True
    
    def _count_new_context_switches(self, new_event):
        """Count how many new context switches would be created"""
        # Find events immediately before and after
        start = datetime.fromisoformat(new_event['start'].replace('Z', '+00:00'))
        end = datetime.fromisoformat(new_event['end'].replace('Z', '+00:00'))
        category = new_event.get('category')
        
        switches = 0
        
        # Find adjacent events
        before = None
        after = None
        
        for event in self.existing_events:
            event_start = datetime.fromisoformat(event['start'].replace('Z', '+00:00'))
            event_end = datetime.fromisoformat(event['end'].replace('Z', '+00:00'))
            
            if event_end <= start and (before is None or event_end > datetime.fromisoformat(before['end'].replace('Z', '+00:00'))):
                before = event
            if event_start >= end and (after is None or event_start < datetime.fromisoformat(after['start'].replace('Z', '+00:00'))):
                after = event
        
        # Count switches
        if before and before.get('category') != category:
            switches += 1
        if after and after.get('category') != category:
            switches += 1
        
        # If we're between same category, we break continuity
        if before and after and before.get('category') == after.get('category') == category:
            switches -= 1  # We join them, reduce switches
        
        return switches
    
    def _conflicts_with_sleep(self, start, end):
        """Check if event conflicts with sleep hours"""
        sleep_start = self.preferences.get('sleep_start', '23:00')
        sleep_end = self.preferences.get('sleep_end', '07:00')
        
        return self._conflicts_with_sleep_time(
            start.isoformat(), 
            end.isoformat(), 
            sleep_start, 
            sleep_end
        )
    
    def _conflicts_with_sleep_time(self, start_iso, end_iso, sleep_start, sleep_end):
        """Check if time range conflicts with sleep hours"""
        start = datetime.fromisoformat(start_iso.replace('Z', '+00:00'))
        end = datetime.fromisoformat(end_iso.replace('Z', '+00:00'))
        
        # Parse sleep times
        sleep_start_hour, sleep_start_min = map(int, sleep_start.split(':'))
        sleep_end_hour, sleep_end_min = map(int, sleep_end.split(':'))
        
        event_start_time = start.time()
        event_end_time = end.time()
        
        # Handle overnight sleep
        if sleep_start_hour > sleep_end_hour:
            # Sleep spans midnight
            return (event_start_time.hour >= sleep_start_hour or 
                   event_end_time.hour <= sleep_end_hour)
        else:
            # Sleep within same day
            return (event_start_time.hour >= sleep_start_hour and 
                   event_start_time.hour < sleep_end_hour)
    
    def _creates_long_day(self, new_event):
        """Check if adding event would create a 10+ hour work day"""
        start = datetime.fromisoformat(new_event['start'].replace('Z', '+00:00'))
        end = datetime.fromisoformat(new_event['end'].replace('Z', '+00:00'))
        date = start.date()
        
        # Sum work hours for that day
        day_hours = 0
        for event in self.existing_events:
            if event.get('category') in ['Work', 'Meeting']:
                event_start = datetime.fromisoformat(event['start'].replace('Z', '+00:00'))
                if event_start.date() == date:
                    event_end = datetime.fromisoformat(event['end'].replace('Z', '+00:00'))
                    day_hours += (event_end - event_start).total_seconds() / 3600
        
        # Add new event duration
        if new_event.get('category') in ['Work', 'Meeting']:
            day_hours += (end - start).total_seconds() / 3600
        
        return day_hours > 10


@lru_cache(maxsize=128)
def get_cached_predictor(events_hash, preferences_json):
    """
    Create cached predictor instance
    
    Args:
        events_hash: Hash of events list
        preferences_json: JSON string of preferences
        
    Returns:
        ScorePredictor instance
    """
    # This is called by the validation endpoint with cached data
    # In practice, the cache key needs to be invalidated when events change
    pass


def predict_score_impact(new_event, existing_events, preferences):
    """
    Convenience function for predicting score impact
    
    Args:
        new_event: Event dict to add
        existing_events: List of current events
        preferences: User preferences
        
    Returns:
        dict with health_delta, productivity_delta, and details
    """
    predictor = ScorePredictor(existing_events, preferences)
    return predictor.predict_impact(new_event)
