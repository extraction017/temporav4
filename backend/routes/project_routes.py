from flask import Blueprint, jsonify

from database import db
from project_service import read_projects, save_project, summarize_projects
from routes.request_data import json_object
from task_service import list_tasks
from utils.datetime_utils import schedule_now


projects_bp = Blueprint("projects", __name__)


@projects_bp.route("/projects", methods=["GET"])
def get_projects():
    with db.get_connection() as conn:
        conn.execute("BEGIN")
        projects = read_projects(conn)
        now = schedule_now(preserve_instant=True)
        tasks = list_tasks(conn=conn, now=now, projects=projects) if projects else []
        return jsonify(summarize_projects(projects, tasks, now))


@projects_bp.route("/projects", methods=["POST"], defaults={"project_id": None})
@projects_bp.route("/projects/<int:project_id>", methods=["PUT"])
def edit_project(project_id):
    data = json_object()
    try:
        with db.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            project = save_project(conn, data, project_id)
            if project is None:
                return jsonify({"error": "Project not found"}), 404
            return jsonify(project), 201 if project_id is None else 200
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
