"""
Insights Routes
Endpoints for personalized insights and recommendations
"""

from flask import Blueprint, jsonify, request
from insights import generate_insights
import traceback

insights_bp = Blueprint('insights', __name__)

@insights_bp.route('/insights', methods=['GET'])
def get_insights():
    """
    Generate personalized insights based on event history.
    
    Query Parameters:
        days_back (int, optional): Number of days to analyze (default: 30)
    
    Returns:
        JSON object with insights including:
        - time_patterns: Best times of day for productivity
        - day_patterns: Most productive days of week
        - category_balance: Distribution of event categories
        - meeting_patterns: Meeting frequency and duration stats
        - recommendations: Actionable suggestions
    """
    try:
        days_back = request.args.get('days_back', 30, type=int)
        
        # Validate days_back parameter
        if days_back < 1:
            return jsonify({"error": "days_back must be at least 1"}), 400
        if days_back > 365:
            return jsonify({"error": "days_back cannot exceed 365"}), 400
        
        insights = generate_insights(days_back=days_back)
        
        return jsonify(insights), 200
        
    except Exception as e:
        print(f"Error generating insights: {e}")
        traceback.print_exc()
        return jsonify({
            "error": "Failed to generate insights",
            "details": str(e)
        }), 500

@insights_bp.route('/insights/refresh', methods=['POST'])
def refresh_insights():
    """
    Manually trigger insights regeneration.
    Useful after significant schedule changes.
    """
    try:
        days_back = request.json.get('days_back', 30) if request.json else 30
        
        insights = generate_insights(days_back=days_back)
        
        return jsonify({
            "message": "Insights refreshed successfully",
            "insights": insights
        }), 200
        
    except Exception as e:
        print(f"Error refreshing insights: {e}")
        traceback.print_exc()
        return jsonify({
            "error": "Failed to refresh insights",
            "details": str(e)
        }), 500
