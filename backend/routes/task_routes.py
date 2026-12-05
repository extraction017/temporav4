from routes.request_data import json_object
from flask import Blueprint, jsonify, request

from database import EventConflictError, LockedEventError
from utils.scheduling_validation import positive_integer, validate_metadata
from task_service import (
    correct_actual_effort, create_task, delete_task, get_task, list_tasks, report_work, schedule_task,
    transition_task, unschedule_task, update_task,
    set_task_priorities,
)


tasks_bp = Blueprint("tasks", __name__)


@tasks_bp.route("/tasks", methods=["GET"])
def get_tasks():
    try:
        return jsonify(list_tasks(request.args.get("status"))), 200
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@tasks_bp.route("/tasks", methods=["POST"])
def add_task():
    try:
        return jsonify(create_task(json_object())), 201
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@tasks_bp.put("/tasks/priorities")
def prioritize_tasks():
    data = json_object()
    if data.keys() != {"tasks", "priority"}:
        return {"error": "Select tasks and a priority."}, 400
    try:
        return {"updated": set_task_priorities(data["tasks"], data["priority"])}
    except EventConflictError as error:
        return {"error": str(error)}, 409
    except ValueError as error:
        return {"error": str(error)}, 400


@tasks_bp.route("/tasks/<int:task_id>", methods=["GET"])
def read_task(task_id):
    task = get_task(task_id)
    return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)


@tasks_bp.route("/tasks/<int:task_id>", methods=["PUT"])
def edit_task(task_id):
    try:
        task = update_task(task_id, json_object())
        return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)
    except (EventConflictError, LockedEventError) as error:
        return jsonify({"error": str(error)}), 409
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@tasks_bp.route("/tasks/<int:task_id>/schedule", methods=["POST"])
def allocate_task(task_id):
    data = json_object()
    try:
        validate_metadata(data)
        task = schedule_task(task_id, data.get("start"), data.get("end"), data.get("locked", False),
                             data.get("planned_minutes"))
        return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)
    except EventConflictError as error:
        return jsonify({"error": str(error)}), 409
    except (OverflowError, TypeError, ValueError) as error:
        return jsonify({"error": str(error)}), 400


@tasks_bp.route("/tasks/<int:task_id>/unschedule", methods=["POST"])
def deallocate_task(task_id):
    try:
        task = unschedule_task(task_id)
        return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)
    except ValueError as error:
        return jsonify({"error": str(error)}), 409


@tasks_bp.route("/tasks/<int:task_id>/allocations/<int:block_id>/report", methods=["PUT"])
def report_allocation(task_id, block_id):
    try:
        task = report_work(task_id, block_id, json_object())
        return (jsonify(task), 200) if task else (jsonify({"error": "Work block not found"}), 404)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@tasks_bp.route("/tasks/<int:task_id>/complete", methods=["POST"])
def complete_task(task_id):
    data = json_object(optional=True)
    actual = data.get("actual_duration")
    try:
        if actual is not None:
            actual = positive_integer(actual, "actual_duration")
        task = transition_task(task_id, "completed", actual)
        return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@tasks_bp.route("/tasks/<int:task_id>/actual-effort", methods=["PUT"])
def correct_task_effort(task_id):
    data = json_object()
    if data.keys() != {"actual_duration"}:
        return jsonify({"error": "Supply the actual duration or null"}), 400
    try:
        actual = data["actual_duration"]
        if actual is not None:
            actual = positive_integer(actual, "actual_duration")
        task = correct_actual_effort(task_id, actual)
        return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@tasks_bp.route("/tasks/<int:task_id>/reopen", methods=["POST"])
def reopen_task(task_id):
    try:
        task = transition_task(task_id, "open")
        return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)
    except ValueError as error:
        return jsonify({"error": str(error)}), 409


@tasks_bp.route("/tasks/<int:task_id>/cancel", methods=["POST"])
def cancel_task(task_id):
    try:
        task = transition_task(task_id, "cancelled")
        return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@tasks_bp.route("/tasks/<int:task_id>", methods=["DELETE"])
def remove_task(task_id):
    try:
        if not delete_task(task_id):
            return jsonify({"error": "Task not found"}), 404
        return jsonify({"message": "Task deleted"}), 200
    except ValueError as error:
        return jsonify({"error": str(error)}), 409
