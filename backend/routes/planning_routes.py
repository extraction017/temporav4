from flask import Blueprint, jsonify, request

from database import db
from planning_engine import plan_tasks


planning_bp = Blueprint("planning", __name__)


@planning_bp.route("/planning/preview", methods=["POST"])
def preview_plan():
    data = request.get_json(silent=True) or {}
    horizon_days = max(1, min(30, int(data.get("horizon_days", 14))))
    result = plan_tasks(horizon_days)
    return jsonify(result), 200


@planning_bp.route("/planning/apply", methods=["POST"])
def apply_plan():
    data = request.get_json(silent=True) or {}
    moves = data.get("moves")
    if not isinstance(moves, list):
        return jsonify({"error": "moves must be a list"}), 400

    updates = [
        {"id": move["id"], "start": move["new_start"], "end": move["new_end"]}
        for move in moves
        if isinstance(move, dict) and move.get("id") and move.get("new_start") and move.get("new_end")
    ]

    applied = db.bulk_update_event_times(updates)
    return jsonify({
        "success": True,
        "applied": applied,
        "message": f"Rescheduled {applied} flexible task{'s' if applied != 1 else ''}",
    }), 200
