"""
Score Routes

HTTP endpoints for health and productivity scoring:
- GET /health-score - Calculate health score for a week
- GET /productivity-score - Calculate productivity score for a week
- POST /score-impact - Predict score impact of adding/modifying an event
"""

from flask import current_app, request, jsonify
from datetime import datetime, timedelta
from utils.datetime_utils import parse_datetime
from database import db
from health_score import HealthScoreCalculator
from productivity_score import ProductivityScoreCalculator
from score_predictor import predict_score_impact
from routes.request_data import json_object
from utils.scheduling_validation import validate_metadata


def register_score_routes(app):
    """Register all score-related routes with the Flask app."""
    
    @app.route("/health-score", methods=["GET"])
    def get_health_score():
        """
        Calculate health score for specified week.
        Query params:
            week_offset: 0 for current week, -1 for last week, etc. (default: 0)
        """
        try:
            week_offset = int(request.args.get('week_offset', 0))
            
            # Calculate date range (Monday-Sunday)
            today = datetime.now().date()
            monday = today - timedelta(days=today.weekday())
            start_date = monday + timedelta(weeks=week_offset)
            end_date = start_date + timedelta(days=6)  # Sunday
            
            # Get data
            events = db.get_events_in_range(
                start_date.isoformat() + "T00:00:00",
                end_date.isoformat() + "T23:59:59"
            )
            preferences = db.get_user_preferences()
            
            # Calculate health score
            calculator = HealthScoreCalculator(events, preferences)
            result = calculator.calculate_score()
            
            # Add date range and preferences to response
            result['week_start'] = start_date.isoformat()
            result['week_end'] = end_date.isoformat()
            result['preferences'] = preferences
            
            return jsonify(result), 200
            
        except (ValueError, OverflowError):
            return jsonify({"error": "Choose a valid week offset"}), 400
        except Exception as error:
            current_app.logger.error("Failed to calculate health score (%s)", type(error).__name__)
            return jsonify({
                "error": "Failed to calculate health score"
            }), 500

    @app.route("/productivity-score", methods=["GET"])
    def get_productivity_score():
        """
        Calculate productivity/efficiency score for specified week.
        Query params:
            week_offset: 0 for current week, -1 for last week, etc. (default: 0)
        """
        try:
            week_offset = int(request.args.get('week_offset', 0))
            
            # Calculate date range (Monday-Sunday)
            today = datetime.now().date()
            monday = today - timedelta(days=today.weekday())
            start_date = monday + timedelta(weeks=week_offset)
            end_date = start_date + timedelta(days=6)  # Sunday
            
            # Get data
            events = db.get_events_in_range(
                start_date.isoformat() + "T00:00:00",
                end_date.isoformat() + "T23:59:59"
            )
            preferences = db.get_user_preferences()
            
            # Calculate productivity score
            calculator = ProductivityScoreCalculator(events, preferences)
            result = calculator.calculate_score()
            
            # Add date range to response
            result['week_start'] = start_date.isoformat()
            result['week_end'] = end_date.isoformat()
            
            return jsonify(result), 200
            
        except (ValueError, OverflowError):
            return jsonify({"error": "Choose a valid week offset"}), 400
        except Exception as error:
            current_app.logger.error("Failed to calculate productivity score (%s)", type(error).__name__)
            return jsonify({
                "error": "Failed to calculate productivity score"
            }), 500

    @app.route("/score-impact", methods=["POST"])
    def score_impact():
        """
        Predict score impact of adding/modifying an event
        Shows real-time feedback like "+5 Health, -2 Productivity"
        
        Request body:
            {
                "event": {
                    "title": "Team Meeting",
                    "start": "2026-01-15T10:00:00",
                    "end": "2026-01-15T11:00:00",
                    "category": "Meeting",
                    "priority": "medium"
                },
                "context": "create" | "edit",
                "exclude_id": 123  // For edits: exclude this event from comparison
            }
        
        Response:
            {
                "success": true,
                "health_delta": 5,
                "productivity_delta": -2,
                "details": {...},
                "assessment": "positive" | "neutral" | "negative"
            }
        """
        try:
            data = json_object(optional=True)
            
            if not data or 'event' not in data:
                return jsonify({"error": "Missing 'event' in request body"}), 400
            
            new_event = data['event']
            if not isinstance(new_event, dict):
                return jsonify({"error": "event must be an object"}), 400
            exclude_id = data.get('exclude_id')
            
            # Validate required fields
            required_fields = ['title', 'start', 'end', 'category']
            for field in required_fields:
                if field not in new_event:
                    return jsonify({"error": f"Missing required field: {field}"}), 400
            validate_metadata(new_event)
            
            # Get week range around the event
            start_date = parse_datetime(new_event['start'])
            if start_date is None:
                return jsonify({"error": "Invalid event start datetime"}), 400
            end_date = parse_datetime(new_event["end"])
            if end_date is None or end_date <= start_date:
                return jsonify({"error": "Event end must be after its start"}), 400
            week_start = start_date - timedelta(days=start_date.weekday())
            week_end = week_start + timedelta(days=6)
            week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)
            week_end = week_end.replace(hour=23, minute=59, second=59, microsecond=0)
            
            # Get existing events
            existing_events = db.get_events_in_range(
                week_start.isoformat(),
                week_end.isoformat()
            )
            
            # Exclude event being edited
            if exclude_id:
                existing_events = [e for e in existing_events if e['id'] != exclude_id]
            
            # Get preferences
            preferences = db.get_user_preferences()
            
            # Predict impact
            impact = predict_score_impact(new_event, existing_events, preferences)
            
            # Determine overall assessment
            total_impact = impact['health_delta'] + impact['productivity_delta']
            if total_impact > 5:
                assessment = 'positive'
            elif total_impact < -5:
                assessment = 'negative'
            else:
                assessment = 'neutral'
            
            return jsonify({
                "success": True,
                "health_delta": impact['health_delta'],
                "productivity_delta": impact['productivity_delta'],
                "details": impact.get('details', {}),
                "assessment": assessment
            }), 200
            
        except (ValueError, OverflowError):
            return jsonify({"error": "Choose a valid event interval and metadata"}), 400
        except Exception as error:
            current_app.logger.error("Failed to predict score impact (%s)", type(error).__name__)
            return jsonify({
                "error": "Failed to predict score impact"
            }), 500
