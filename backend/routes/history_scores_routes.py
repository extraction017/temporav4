"""
Score History Routes
Endpoints for historical score tracking and goal management
"""

from flask import Blueprint, jsonify, request
from score_history import (
    record_daily_scores, 
    get_score_history, 
    backfill_score_history,
    create_goal,
    get_goals,
    update_goal_progress
)
import traceback

history_scores_bp = Blueprint('history_scores', __name__)

@history_scores_bp.route('/scores/history', methods=['GET'])
def get_scores_history():
    """
    Get historical score data for trend analysis.
    
    Query Parameters:
        days_back (int, optional): Number of days to retrieve (default: 30, max: 365)
    
    Returns:
        JSON array of score entries with dates, health scores, and productivity scores
    """
    try:
        days_back = request.args.get('days_back', 30, type=int)
        
        # Validate parameter
        if days_back < 1:
            return jsonify({"error": "days_back must be at least 1"}), 400
        if days_back > 365:
            return jsonify({"error": "days_back cannot exceed 365"}), 400
        
        history = get_score_history(days_back)
        
        return jsonify({
            'history': history,
            'days_returned': len(history),
            'days_requested': days_back
        }), 200
        
    except Exception as e:
        print(f"Error retrieving score history: {e}")
        traceback.print_exc()
        return jsonify({
            "error": "Failed to retrieve score history",
            "details": str(e)
        }), 500

@history_scores_bp.route('/scores/record', methods=['POST'])
def record_scores():
    """
    Manually record scores for a specific date.
    Used to populate historical data or correct past entries.
    
    Request Body:
        date (str, optional): Date in YYYY-MM-DD format (defaults to today)
    
    Returns:
        JSON with recorded score data
    """
    try:
        data = request.json or {}
        date = data.get('date')
        
        result = record_daily_scores(date)
        
        return jsonify({
            'message': 'Scores recorded successfully',
            'data': result
        }), 200
        
    except Exception as e:
        print(f"Error recording scores: {e}")
        traceback.print_exc()
        return jsonify({
            "error": "Failed to record scores",
            "details": str(e)
        }), 500

@history_scores_bp.route('/scores/backfill', methods=['POST'])
def backfill_scores():
    """
    Backfill historical scores for past days.
    Useful for populating data after implementing this feature.
    
    Request Body:
        days_back (int, optional): Number of days to backfill (default: 30, max: 90)
    
    Returns:
        JSON with backfill operation summary
    """
    try:
        data = request.json or {}
        days_back = data.get('days_back', 30)
        
        # Validate parameter
        if days_back < 1:
            return jsonify({"error": "days_back must be at least 1"}), 400
        if days_back > 90:
            return jsonify({"error": "days_back cannot exceed 90 for safety"}), 400
        
        result = backfill_score_history(days_back)
        
        return jsonify({
            'message': 'Backfill completed',
            'summary': result
        }), 200
        
    except Exception as e:
        print(f"Error backfilling scores: {e}")
        traceback.print_exc()
        return jsonify({
            "error": "Failed to backfill scores",
            "details": str(e)
        }), 500

@history_scores_bp.route('/goals', methods=['GET'])
def get_user_goals():
    """
    Get all user goals.
    
    Query Parameters:
        active_only (bool, optional): Only return active goals (default: true)
    
    Returns:
        JSON array of goals with progress information
    """
    try:
        active_only = request.args.get('active_only', 'true').lower() == 'true'
        
        goals = get_goals(active_only)
        
        return jsonify({
            'goals': goals,
            'count': len(goals)
        }), 200
        
    except Exception as e:
        print(f"Error retrieving goals: {e}")
        traceback.print_exc()
        return jsonify({
            "error": "Failed to retrieve goals",
            "details": str(e)
        }), 500

@history_scores_bp.route('/goals', methods=['POST'])
def create_user_goal():
    """
    Create a new goal.
    
    Request Body:
        type (str): Goal type ('health', 'productivity', or 'custom')
        target_value (int): Target score (0-100)
        title (str): Goal title
        target_date (str): Target completion date (YYYY-MM-DD)
        description (str, optional): Goal description
    
    Returns:
        JSON with created goal information
    """
    try:
        data = request.json
        
        # Validate required fields
        required_fields = ['type', 'target_value', 'title', 'target_date']
        for field in required_fields:
            if field not in data:
                return jsonify({"error": f"Missing required field: {field}"}), 400
        
        # Validate goal type
        if data['type'] not in ['health', 'productivity', 'custom']:
            return jsonify({"error": "Invalid goal type. Must be 'health', 'productivity', or 'custom'"}), 400
        
        # Validate target value
        target_value = data['target_value']
        if not isinstance(target_value, int) or target_value < 0 or target_value > 100:
            return jsonify({"error": "target_value must be an integer between 0 and 100"}), 400
        
        goal = create_goal(
            goal_type=data['type'],
            target_value=target_value,
            title=data['title'],
            target_date=data['target_date'],
            description=data.get('description', '')
        )
        
        return jsonify({
            'message': 'Goal created successfully',
            'goal': goal
        }), 201
        
    except Exception as e:
        print(f"Error creating goal: {e}")
        traceback.print_exc()
        return jsonify({
            "error": "Failed to create goal",
            "details": str(e)
        }), 500

@history_scores_bp.route('/goals/<int:goal_id>/progress', methods=['GET'])
def get_goal_progress(goal_id):
    """
    Update and get current progress for a specific goal.
    
    Returns:
        JSON with updated goal progress
    """
    try:
        progress = update_goal_progress(goal_id)
        
        return jsonify({
            'message': 'Goal progress updated',
            'progress': progress
        }), 200
        
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        print(f"Error updating goal progress: {e}")
        traceback.print_exc()
        return jsonify({
            "error": "Failed to update goal progress",
            "details": str(e)
        }), 500

@history_scores_bp.route('/goals/<int:goal_id>', methods=['DELETE'])
def delete_goal(goal_id):
    """
    Delete a goal.
    
    Returns:
        JSON confirmation of deletion
    """
    try:
        import sqlite3
        conn = sqlite3.connect('scheduling.db')
        cursor = conn.cursor()
        
        cursor.execute("DELETE FROM goals WHERE id = ?", (goal_id,))
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({"error": "Goal not found"}), 404
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'message': 'Goal deleted successfully',
            'goal_id': goal_id
        }), 200
        
    except Exception as e:
        print(f"Error deleting goal: {e}")
        traceback.print_exc()
        return jsonify({
            "error": "Failed to delete goal",
            "details": str(e)
        }), 500
