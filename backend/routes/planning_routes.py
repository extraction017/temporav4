from routes.request_data import json_object
from flask import Blueprint, jsonify

from planning_engine import PlanRejected, apply_plan as apply_schedule_plan, plan_tasks


planning_bp = Blueprint("planning", __name__)


@planning_bp.route("/planning/preview", methods=["POST"])
def preview_plan():
    data = json_object(optional=True)
    horizon_days = data.get("horizon_days", 14)
    if isinstance(horizon_days, bool) or not isinstance(horizon_days, int):
        return jsonify({"error": "horizon_days must be an integer"}), 400
    horizon_days = max(1, min(30, horizon_days))
    recovery_ids = data.get("task_ids", [data["task_id"]] if "task_id" in data else None)
    if "task_id" in data and "task_ids" in data:
        return jsonify({"error": "Supply a task or a list of tasks for recovery"}), 400
    if recovery_ids is not None and (not isinstance(recovery_ids, list) or not recovery_ids
                                     or any(type(value) is not int or value < 1 for value in recovery_ids)):
        return jsonify({"error": "Recovery task IDs must be positive integers"}), 400
    if recovery_ids is not None and len(recovery_ids) > 256:
        return jsonify({"error": "Select at most 256 tasks for a planning proposal"}), 400
    try:
        result = plan_tasks(horizon_days, recovery_ids=recovery_ids)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify(result), 200


@planning_bp.route("/planning/apply", methods=["POST"])
def apply_plan():
    data = json_object()
    moves = data.get("moves")
    new_allocations = data.get("new_allocations", [])
    if not isinstance(moves, list) or not isinstance(new_allocations, list):
        return jsonify({"error": "moves and new_allocations must be lists"}), 400
    if not moves and not new_allocations:
        return jsonify({"error": "moves or new_allocations must be non-empty"}), 400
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
    for allocation in new_allocations:
        if (
            not isinstance(allocation, dict)
            or not (type(allocation.get("task_id")) is int and "occurrence_key" not in allocation
                    or allocation.get("task_id") is None and isinstance(allocation.get("occurrence_key"), str))
            or not isinstance(allocation.get("new_start"), str)
            or not isinstance(allocation.get("new_end"), str)
        ):
            return jsonify({"error": "Each allocation needs a task or occurrence and its preview times"}), 400

    try:
        applied = apply_schedule_plan(plan_id, moves, new_allocations)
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
        "message": f"Applied {applied} calendar change{'s' if applied != 1 else ''}",
    }), 200
