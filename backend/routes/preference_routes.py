"""
Preference Routes

HTTP endpoints for user preferences:
- GET /preferences - Get user scheduling preferences
- PUT /preferences - Update user preferences
"""

from routes.request_data import json_object
from flask import jsonify
from database import db


def register_preference_routes(app):
    """Register all preference-related routes with the Flask app."""
    
    @app.route("/preferences", methods=["GET"])
    def get_preferences():
        """Get user scheduling preferences."""
        prefs = db.get_user_preferences()
        return jsonify(prefs), 200

    @app.route("/preferences", methods=["PUT"])
    def update_preferences():
        """Update user scheduling preferences."""
        data = json_object()
        
        try:
            updated_prefs = db.update_user_preferences(data)
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        return jsonify({
            "message": "Preferences updated successfully",
            "preferences": updated_prefs
        }), 200
