"""
Score History Module
Records and manages historical score data for trend analysis
"""

from datetime import datetime, timedelta
import json
from typing import Dict, List, Any, Optional
from health_score import HealthScoreCalculator
from productivity_score import ProductivityScoreCalculator
from database import DatabaseManager


def _database_manager(db_path: Optional[str]) -> DatabaseManager:
    return DatabaseManager(db_path)


def record_daily_scores(date: Optional[str] = None, db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Record health and productivity scores for a specific date.
    If no date provided, records for today.
    
    Args:
        date: Date in YYYY-MM-DD format (optional, defaults to today)
        db_path: Path to database
    
    Returns:
        Dictionary with recorded scores
    """
    if date is None:
        date = datetime.now().strftime('%Y-%m-%d')
    
    database = _database_manager(db_path)
    with database.get_connection() as conn:
        # Get events for the specific date
        start_datetime = date + "T00:00:00"
        end_datetime = date + "T23:59:59"
        rows = conn.execute(
            "SELECT * FROM events WHERE start_time >= ? AND start_time <= ? ORDER BY start_time",
            (start_datetime, end_datetime),
        ).fetchall()
        events = [database._row_to_dict(row) for row in rows]
        preference = conn.execute(
            "SELECT sleep_start, sleep_end, work_start, work_end, round_to_minutes "
            "FROM user_preferences WHERE user_id = ?",
            (1,),
        ).fetchone()
        preferences = {
            "sleep_start": preference["sleep_start"],
            "sleep_end": preference["sleep_end"],
            "work_start": preference["work_start"],
            "work_end": preference["work_end"],
            "round_to_minutes": preference["round_to_minutes"],
        } if preference else {
            "sleep_start": "23:00",
            "sleep_end": "07:00",
            "work_start": "09:00",
            "work_end": "18:00",
            "round_to_minutes": 5,
        }
        
        # Calculate scores using the calculators
        health_calculator = HealthScoreCalculator(events, preferences)
        productivity_calculator = ProductivityScoreCalculator(events, preferences)
        
        health_data = health_calculator.calculate_score()
        productivity_data = productivity_calculator.calculate_score()
        
        health_score = health_data['score']
        productivity_score = productivity_data['score']
        
        # Store breakdown as JSON
        health_breakdown = json.dumps(health_data.get('breakdown', {}))
        productivity_breakdown = json.dumps(productivity_data.get('breakdown', {}))
        
        # Insert or update score history
        conn.execute("""
            INSERT INTO score_history (date, health_score, productivity_score, health_breakdown, productivity_breakdown)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                health_score = excluded.health_score,
                productivity_score = excluded.productivity_score,
                health_breakdown = excluded.health_breakdown,
                productivity_breakdown = excluded.productivity_breakdown,
                recorded_at = CURRENT_TIMESTAMP
        """, (date, health_score, productivity_score, health_breakdown, productivity_breakdown))
        return {
            'date': date,
            'health_score': health_score,
            'productivity_score': productivity_score,
            'recorded': True
        }

def get_score_history(days_back: int = 30, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Retrieve historical scores for the specified number of days.
    
    Args:
        days_back: Number of days to retrieve
        db_path: Path to database
    
    Returns:
        List of score entries with date and scores
    """
    with _database_manager(db_path).get_connection() as conn:
        cutoff_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y-%m-%d')
        
        rows = conn.execute("""
            SELECT date, health_score, productivity_score, 
                   health_breakdown, productivity_breakdown, recorded_at
            FROM score_history
            WHERE date >= ?
            ORDER BY date ASC
        """, (cutoff_date,))
        
        history = []
        for row in rows:
            history.append({
                'date': row[0],
                'health_score': row[1],
                'productivity_score': row[2],
                'health_breakdown': json.loads(row[3]) if row[3] else {},
                'productivity_breakdown': json.loads(row[4]) if row[4] else {},
                'recorded_at': row[5]
            })
        return history

def backfill_score_history(days_back: int = 30, db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Backfill score history for the past N days.
    Useful for populating historical data after implementing this feature.
    
    Args:
        days_back: Number of days to backfill
        db_path: Path to database
    
    Returns:
        Summary of backfill operation
    """
    results = {
        'success_count': 0,
        'error_count': 0,
        'dates_processed': []
    }
    
    for i in range(days_back):
        date = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
        try:
            record_daily_scores(date, db_path)
            results['success_count'] += 1
            results['dates_processed'].append(date)
        except Exception as e:
            print(f"Failed to record scores for {date}: {e}")
            results['error_count'] += 1
    
    return results

def create_goal(goal_type: str, target_value: int, title: str, 
                target_date: str, description: str = "", db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Create a new goal for health or productivity tracking.
    
    Args:
        goal_type: Type of goal ('health', 'productivity', or 'custom')
        target_value: Target score (0-100)
        title: Goal title
        target_date: Target completion date (YYYY-MM-DD)
        description: Optional description
        db_path: Path to database
    
    Returns:
        Dictionary with created goal info
    """
    with _database_manager(db_path).get_connection() as conn:
        start_date = datetime.now().strftime('%Y-%m-%d')
        
        # Get current value based on goal type
        current_value = 0
        if goal_type in ['health', 'productivity']:
            # Get latest score from history
            result = conn.execute(f"""
                SELECT {goal_type}_score 
                FROM score_history 
                ORDER BY date DESC 
                LIMIT 1
            """).fetchone()
            if result:
                current_value = result[0]
        
        cursor = conn.execute("""
            INSERT INTO goals (type, target_value, current_value, start_date, target_date, title, description)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (goal_type, target_value, current_value, start_date, target_date, title, description))
        
        goal_id = cursor.lastrowid
        
        return {
            'id': goal_id,
            'type': goal_type,
            'target_value': target_value,
            'current_value': current_value,
            'title': title,
            'start_date': start_date,
            'target_date': target_date,
            'progress_percent': int((current_value / target_value * 100)) if target_value > 0 else 0
        }
        
def get_goals(active_only: bool = True, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Retrieve user goals.
    
    Args:
        active_only: If True, only return active (not achieved) goals
        db_path: Path to database
    
    Returns:
        List of goals with progress information
    """
    with _database_manager(db_path).get_connection() as conn:
        query = """
            SELECT id, type, target_value, current_value, start_date, target_date,
                   title, description, achieved, achieved_at, created_at
            FROM goals
            WHERE 1=1
        """
        
        if active_only:
            query += " AND achieved = 0"
        
        query += " ORDER BY target_date ASC"
        
        rows = conn.execute(query).fetchall()
        
        goals = []
        for row in rows:
            goal = {
                'id': row[0],
                'type': row[1],
                'target_value': row[2],
                'current_value': row[3],
                'start_date': row[4],
                'target_date': row[5],
                'title': row[6],
                'description': row[7],
                'achieved': bool(row[8]),
                'achieved_at': row[9],
                'created_at': row[10],
                'progress_percent': int((row[3] / row[2] * 100)) if row[2] > 0 else 0
            }
            
            # Calculate days remaining
            target_dt = datetime.fromisoformat(row[5])
            now = datetime.now()
            days_remaining = (target_dt - now).days
            goal['days_remaining'] = days_remaining
            goal['is_overdue'] = days_remaining < 0
            
            goals.append(goal)
        return goals


def delete_goal(goal_id: int, db_path: Optional[str] = None) -> bool:
    with _database_manager(db_path).get_connection() as conn:
        cursor = conn.execute("DELETE FROM goals WHERE id = ?", (goal_id,))
        return cursor.rowcount > 0


def update_goal_progress(goal_id: int, db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Update goal progress based on current scores.
    
    Args:
        goal_id: ID of goal to update
        db_path: Path to database
    
    Returns:
        Updated goal information
    """
    with _database_manager(db_path).get_connection() as conn:
        # Get goal details
        goal = conn.execute(
            "SELECT type, target_value FROM goals WHERE id = ?", (goal_id,)
        ).fetchone()
        
        if not goal:
            raise ValueError(f"Goal {goal_id} not found")
        
        goal_type, target_value = goal
        
        # Get current score
        if goal_type in ['health', 'productivity']:
            result = conn.execute(f"""
                SELECT {goal_type}_score 
                FROM score_history 
                ORDER BY date DESC 
                LIMIT 1
            """).fetchone()
            current_value = result[0] if result else 0
            
            # Check if goal achieved
            achieved = current_value >= target_value
            
            if achieved:
                conn.execute("""
                    UPDATE goals 
                    SET current_value = ?, achieved = 1, achieved_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (current_value, goal_id))
            else:
                conn.execute("""
                    UPDATE goals 
                    SET current_value = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (current_value, goal_id))
            
            return {
                'goal_id': goal_id,
                'current_value': current_value,
                'target_value': target_value,
                'achieved': achieved,
                'progress_percent': int((current_value / target_value * 100)) if target_value > 0 else 0
            }
        
        return {'goal_id': goal_id, 'message': 'Goal type does not support auto-update'}
        
