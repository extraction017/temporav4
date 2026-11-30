"""
Personalized Insights Module
Analyzes event patterns and correlates them with productivity and health scores
to provide personalized recommendations.
"""

from datetime import datetime, timedelta
import sqlite3
from typing import Dict, List, Any, Optional, Tuple
from collections import defaultdict
import statistics
from database import DB_FILE

def get_time_slot(hour: int) -> str:
    """Convert hour to time slot label"""
    if 6 <= hour < 9:
        return "Early Morning (6-9am)"
    elif 9 <= hour < 12:
        return "Morning (9am-12pm)"
    elif 12 <= hour < 14:
        return "Lunch (12-2pm)"
    elif 14 <= hour < 17:
        return "Afternoon (2-5pm)"
    elif 17 <= hour < 20:
        return "Evening (5-8pm)"
    elif 20 <= hour < 23:
        return "Night (8-11pm)"
    else:
        return "Late Night/Early Morning"

def get_day_name(day_num: int) -> str:
    """Convert day number to name"""
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    return days[day_num]

def analyze_productivity_by_time(conn: sqlite3.Connection, days_back: int = 30) -> Dict[str, Any]:
    """
    Analyze productivity patterns by time of day.
    Returns insights about when the user is most productive.
    """
    cursor = conn.cursor()
    cutoff_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y-%m-%d')
    
    # Get all completed events with their times
    cursor.execute("""
        SELECT start_time, end_time, category, priority
        FROM events
        WHERE start_time >= ? AND type != 'floating'
        ORDER BY start_time
    """, (cutoff_date,))
    
    events = cursor.fetchall()
    
    # Group events by time slot
    time_slot_events = defaultdict(list)
    for start, end, category, priority in events:
        try:
            start_dt = datetime.fromisoformat(start.replace('Z', '+00:00'))
            hour = start_dt.hour
            time_slot = get_time_slot(hour)
            
            # Calculate simple productivity score based on priority
            priority_score = {'high': 3, 'medium': 2, 'low': 1}.get(priority, 2)
            time_slot_events[time_slot].append(priority_score)
        except:
            continue
    
    # Calculate average productivity per slot
    time_insights = {}
    for slot, scores in time_slot_events.items():
        if len(scores) > 2:  # Need at least 3 events for meaningful insight
            avg_score = statistics.mean(scores)
            time_insights[slot] = {
                'avg_productivity': round(avg_score, 2),
                'event_count': len(scores),
                'confidence': min(100, len(scores) * 10)  # More events = higher confidence
            }
    
    # Find best and worst time slots
    if time_insights:
        best_slot = max(time_insights.items(), key=lambda x: x[1]['avg_productivity'])
        worst_slot = min(time_insights.items(), key=lambda x: x[1]['avg_productivity'])
        
        return {
            'time_slots': time_insights,
            'best_time': {
                'slot': best_slot[0],
                'score': best_slot[1]['avg_productivity'],
                'confidence': best_slot[1]['confidence']
            },
            'worst_time': {
                'slot': worst_slot[0],
                'score': worst_slot[1]['avg_productivity'],
                'confidence': worst_slot[1]['confidence']
            }
        }
    
    return {'time_slots': {}, 'best_time': None, 'worst_time': None}

def analyze_productivity_by_day(conn: sqlite3.Connection, days_back: int = 30) -> Dict[str, Any]:
    """
    Analyze productivity patterns by day of week.
    Returns insights about which days are most productive.
    """
    cursor = conn.cursor()
    cutoff_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y-%m-%d')
    
    cursor.execute("""
        SELECT start_time, priority, category
        FROM events
        WHERE start_time >= ? AND type != 'floating'
    """, (cutoff_date,))
    
    events = cursor.fetchall()
    
    # Group by day of week
    day_events = defaultdict(list)
    for start, priority, category in events:
        try:
            start_dt = datetime.fromisoformat(start.replace('Z', '+00:00'))
            day_num = start_dt.weekday()
            day_name = get_day_name(day_num)
            
            priority_score = {'high': 3, 'medium': 2, 'low': 1}.get(priority, 2)
            day_events[day_name].append(priority_score)
        except:
            continue
    
    # Calculate averages
    day_insights = {}
    for day, scores in day_events.items():
        if len(scores) > 1:
            avg_score = statistics.mean(scores)
            day_insights[day] = {
                'avg_productivity': round(avg_score, 2),
                'event_count': len(scores),
                'confidence': min(100, len(scores) * 5)
            }
    
    # Find best days
    if day_insights:
        sorted_days = sorted(day_insights.items(), key=lambda x: x[1]['avg_productivity'], reverse=True)
        best_days = sorted_days[:2] if len(sorted_days) >= 2 else sorted_days
        
        return {
            'daily_patterns': day_insights,
            'best_days': [{'day': day, **data} for day, data in best_days]
        }
    
    return {'daily_patterns': {}, 'best_days': []}

def analyze_category_balance(conn: sqlite3.Connection, days_back: int = 30) -> Dict[str, Any]:
    """
    Analyze balance between different event categories.
    """
    cursor = conn.cursor()
    cutoff_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y-%m-%d')
    
    cursor.execute("""
        SELECT category, COUNT(*) as count,
               SUM(CAST((julianday(end_time) - julianday(start_time)) * 24 AS REAL)) as total_hours
        FROM events
        WHERE start_time >= ? AND type != 'floating'
        GROUP BY category
    """, (cutoff_date,))
    
    categories = cursor.fetchall()
    
    total_events = sum(c[1] for c in categories)
    total_hours = sum(c[2] for c in categories)
    
    category_data = {}
    for category, count, hours in categories:
        category_data[category] = {
            'count': count,
            'hours': round(hours, 1),
            'percentage': round((count / total_events * 100), 1) if total_events > 0 else 0,
            'hours_percentage': round((hours / total_hours * 100), 1) if total_hours > 0 else 0
        }
    
    # Identify imbalances
    insights = []
    if 'Work' in category_data and category_data['Work']['hours_percentage'] > 60:
        insights.append({
            'type': 'warning',
            'message': f"Work takes up {category_data['Work']['hours_percentage']}% of your time. Consider adding more personal time.",
            'category': 'balance'
        })
    
    if 'Personal' in category_data and category_data['Personal']['hours_percentage'] < 15:
        insights.append({
            'type': 'suggestion',
            'message': "Personal time is less than 15% of your schedule. Consider blocking time for self-care.",
            'category': 'balance'
        })
    
    return {
        'categories': category_data,
        'total_events': total_events,
        'total_hours': round(total_hours, 1),
        'balance_insights': insights
    }

def analyze_meeting_patterns(conn: sqlite3.Connection, days_back: int = 30) -> Dict[str, Any]:
    """
    Analyze meeting frequency and duration patterns.
    """
    cursor = conn.cursor()
    cutoff_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y-%m-%d')
    
    cursor.execute("""
        SELECT start_time, end_time, title
        FROM events
        WHERE start_time >= ? AND category = 'Meeting'
    """, (cutoff_date,))
    
    meetings = cursor.fetchall()
    
    if not meetings:
        return {'meeting_count': 0, 'insights': []}
    
    total_meetings = len(meetings)
    durations = []
    daily_meetings = defaultdict(int)
    
    for start, end, title in meetings:
        try:
            start_dt = datetime.fromisoformat(start.replace('Z', '+00:00'))
            end_dt = datetime.fromisoformat(end.replace('Z', '+00:00'))
            duration = (end_dt - start_dt).total_seconds() / 3600
            durations.append(duration)
            
            date_key = start_dt.date()
            daily_meetings[date_key] += 1
        except:
            continue
    
    avg_duration = statistics.mean(durations) if durations else 0
    avg_meetings_per_day = total_meetings / days_back
    
    insights = []
    if avg_meetings_per_day > 3:
        insights.append({
            'type': 'warning',
            'message': f"You average {avg_meetings_per_day:.1f} meetings per day. Consider consolidating or declining low-priority meetings.",
            'category': 'meetings'
        })
    
    if avg_duration > 1.5:
        insights.append({
            'type': 'suggestion',
            'message': f"Meetings average {avg_duration:.1f} hours. Try to keep meetings under 1 hour when possible.",
            'category': 'meetings'
        })
    
    return {
        'meeting_count': total_meetings,
        'avg_duration_hours': round(avg_duration, 2),
        'avg_per_day': round(avg_meetings_per_day, 1),
        'insights': insights
    }

def generate_insights(db_path: Optional[str] = None, days_back: int = 30) -> Dict[str, Any]:
    """
    Generate comprehensive insights based on event history.
    
    Args:
        db_path: Path to SQLite database
        days_back: Number of days to analyze (default 30)
    
    Returns:
        Dictionary containing various insights and recommendations
    """
    conn = sqlite3.connect(db_path or DB_FILE)
    
    try:
        insights = {
            'generated_at': datetime.now().isoformat(),
            'analysis_period_days': days_back,
            'time_patterns': analyze_productivity_by_time(conn, days_back),
            'day_patterns': analyze_productivity_by_day(conn, days_back),
            'category_balance': analyze_category_balance(conn, days_back),
            'meeting_patterns': analyze_meeting_patterns(conn, days_back)
        }
        
        # Generate summary recommendations
        recommendations = []
        
        # Time-based recommendations
        if insights['time_patterns']['best_time']:
            best = insights['time_patterns']['best_time']
            if best['confidence'] >= 50:
                recommendations.append({
                    'priority': 'high',
                    'title': f"Schedule important work during {best['slot']}",
                    'reason': f"This is your most productive time (confidence: {best['confidence']}%)",
                    'action': 'schedule_optimization'
                })
        
        # Day-based recommendations
        if insights['day_patterns']['best_days']:
            best_days = [d['day'] for d in insights['day_patterns']['best_days']]
            recommendations.append({
                'priority': 'medium',
                'title': f"Focus deep work on {' and '.join(best_days)}",
                'reason': "These are your most productive days",
                'action': 'schedule_optimization'
            })
        
        # Add category and meeting insights
        for insight in insights['category_balance']['balance_insights']:
            recommendations.append({
                'priority': 'medium',
                'title': insight['message'],
                'reason': 'Work-life balance suggestion',
                'action': 'add_events'
            })
        
        for insight in insights['meeting_patterns']['insights']:
            recommendations.append({
                'priority': 'medium' if insight['type'] == 'warning' else 'low',
                'title': insight['message'],
                'reason': 'Meeting efficiency',
                'action': 'review_schedule'
            })
        
        insights['recommendations'] = recommendations
        
        return insights
        
    finally:
        conn.close()
