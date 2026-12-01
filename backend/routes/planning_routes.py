from flask import Blueprint, jsonify, request

from planning_engine import PlanRejected, apply_plan as apply_schedule_plan, plan_tasks


planning_bp = Blueprint("planning", __name__)


@planning_bp.route("/planning/preview", methods=["POST"])
def preview_plan():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be an object"}), 400
    horizon_days = data.get("horizon_days", 14)
    if isinstance(horizon_days, bool) or not isinstance(horizon_days, int):
        return jsonify({"error": "horizon_days must be an integer"}), 400
    horizon_days = max(1, min(30, horizon_days))
    result = plan_tasks(horizon_days)
    return jsonify(result), 200


@planning_bp.route("/planning/apply", methods=["POST"])
def apply_plan():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be an object"}), 400
    moves = data.get("moves")
    if not isinstance(moves, list) or not moves:
        return jsonify({"error": "moves must be a non-empty list"}), 400
    plan_id = data.get("plan_id")
    if not isinstance(plan_id, str) or len(plan_id) != 64:
        return jsonify({"error": "plan_id must be a valid preview identifier"}), 400
    required_fields = {"id", "old_start", "old_end", "new_start", "new_end"}
    for move in moves:
        if (
            not isinstance(move, dict)
            or isinstance(move.get("id"), bool)
            or not isinstance(move.get("id"), int)
            or not required_fields.issubset(move)
            or any(not isinstance(move[field], str) for field in required_fields - {"id"})
        ):
            return jsonify({"error": "Each move must contain an id and valid preview times"}), 400

    try:
        applied = apply_schedule_plan(plan_id, moves)
    except PlanRejected as error:
        return jsonify({
            "success": False,
            "applied": 0,
            "rejected": error.rejected,
            "error": str(error),
        }), 409

    return jsonify({
        "success": True,
        "applied": applied,
        "rejected": [],
        "message": f"Rescheduled {applied} flexible task{'s' if applied != 1 else ''}",
    }), 200
