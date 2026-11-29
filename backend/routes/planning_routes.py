from flask import Blueprint, jsonify, request

from database import db
from planning_engine import plan_tasks
from utils.datetime_utils import parse_datetime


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

    approved = []
    rejected = []
    for update in updates:
        event = db.get_event_by_id(update["id"])
        if not event or event["type"] != "floating":
            rejected.append(update["id"])
            continue
        if event.get("locked"):
            rejected.append(update["id"])
            continue
        if db.check_conflicts(update["start"], update["end"], exclude_id=update["id"]):
            rejected.append(update["id"])
            continue
        if not parse_datetime(update["start"]) or not parse_datetime(update["end"]):
            rejected.append(update["id"])
            continue
        start = parse_datetime(update["start"])
        end = parse_datetime(update["end"])
        if end <= start:
            rejected.append(update["id"])
            continue
        approved.append(update)

    non_conflicting = []
    for update in approved:
        start = parse_datetime(update["start"])
        end = parse_datetime(update["end"])
        conflict_with_proposal = any(
            update["id"] != other["id"]
            and start < parse_datetime(other["end"])
            and end > parse_datetime(other["start"])
            for other in approved
        )
        if conflict_with_proposal:
            rejected.append(update["id"])
        else:
            non_conflicting.append(update)

    applied = db.bulk_update_event_times(non_conflicting)
    return jsonify({
        "success": True,
        "applied": applied,
        "rejected": rejected,
        "message": f"Rescheduled {applied} flexible task{'s' if applied != 1 else ''}",
    }), 200
