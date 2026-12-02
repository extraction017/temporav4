from flask import Blueprint, jsonify

from database import db
from routes.request_data import json_object
from task_recurrences import get_recurrences, save_recurrence


task_recurrences_bp = Blueprint("task_recurrences", __name__)


@task_recurrences_bp.route("/task-recurrences", methods=["GET"])
def read_recurrences():
    with db.get_connection() as conn:
        return jsonify(get_recurrences(conn))


@task_recurrences_bp.route("/task-recurrences", methods=["POST"], defaults={"recurrence_id": None})
@task_recurrences_bp.route("/task-recurrences/<int:recurrence_id>", methods=["PUT"])
def edit_recurrence(recurrence_id):
    data = json_object()
    try:
        with db.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            result = save_recurrence(conn, data, recurrence_id)
            if result is None:
                return jsonify({"error": "Recurrence not found"}), 404
            return jsonify(result), 201 if recurrence_id is None else 200
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
