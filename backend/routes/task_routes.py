from flask import Blueprint, jsonify, request

from database import EventConflictError
from task_service import (
    create_task, delete_task, get_task, list_tasks, schedule_task,
    transition_task, unschedule_task, update_task,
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
        return jsonify(create_task(request.get_json(silent=True) or {})), 201
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@tasks_bp.route("/tasks/<int:task_id>", methods=["GET"])
def read_task(task_id):
    task = get_task(task_id)
    return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)


@tasks_bp.route("/tasks/<int:task_id>", methods=["PUT"])
def edit_task(task_id):
    try:
        task = update_task(task_id, request.get_json(silent=True) or {})
        return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@tasks_bp.route("/tasks/<int:task_id>/schedule", methods=["POST"])
def allocate_task(task_id):
    data = request.get_json(silent=True) or {}
    try:
        task = schedule_task(task_id, data.get("start"), data.get("end"), bool(data.get("locked")))
        return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)
    except EventConflictError as error:
        return jsonify({"error": str(error)}), 409
    except (TypeError, ValueError) as error:
        return jsonify({"error": str(error)}), 400


@tasks_bp.route("/tasks/<int:task_id>/unschedule", methods=["POST"])
def deallocate_task(task_id):
    try:
        task = unschedule_task(task_id)
        return (jsonify(task), 200) if task else (jsonify({"error": "Task not found"}), 404)
    except ValueError as error:
        return jsonify({"error": str(error)}), 409


@tasks_bp.route("/tasks/<int:task_id>/complete", methods=["POST"])
def complete_task(task_id):
    data = request.get_json(silent=True) or {}
    actual = data.get("actual_duration")
    try:
        if actual is not None:
            actual = int(actual)
            if actual <= 0:
                raise ValueError("actual_duration must be positive")
        task = transition_task(task_id, "completed", actual)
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
