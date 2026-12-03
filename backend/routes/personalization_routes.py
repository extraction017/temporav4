from flask import Blueprint, jsonify

from database import db
from personalization import derive_profile, read_observations, utc_stamp
from routes.request_data import json_object
from utils.datetime_utils import schedule_now


personalization_bp = Blueprint("personalization", __name__)


@personalization_bp.route("/personalization", methods=["GET"])
def get_personalization():
    with db.get_connection() as conn:
        conn.execute("BEGIN")
        return jsonify(derive_profile(read_observations(conn), schedule_now(preserve_instant=True)))


@personalization_bp.route("/personalization", methods=["PUT"])
def update_personalization():
    data = json_object()
    now = schedule_now(preserve_instant=True)
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if data.keys() == {"enabled"} and isinstance(data["enabled"], bool):
            conn.execute("UPDATE personalization SET enabled = ? WHERE id = 1", (data["enabled"],))
        elif data.keys() == {"reset"} and data["reset"] is True:
            conn.execute("UPDATE personalization SET reset_at = ? WHERE id = 1", (utc_stamp(now),))
        else:
            return jsonify({"error": "Supply enabled or reset"}), 400
        return jsonify(derive_profile(read_observations(conn), now))
