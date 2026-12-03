import sqlite3
from datetime import datetime, timezone
from io import BytesIO

from flask import Blueprint, current_app, request, send_file
from werkzeug.exceptions import BadRequest

from backup import BackupTooLarge, InvalidBackup, create_backup, restore_backup, validate_backup


backup_bp = Blueprint("backup", __name__)


@backup_bp.errorhandler(InvalidBackup)
def invalid_backup(error):
    return {"error": str(error)}, 400


@backup_bp.errorhandler(BackupTooLarge)
def oversized_backup(error):
    return {"error": str(error)}, 413


@backup_bp.errorhandler(OSError)
@backup_bp.errorhandler(sqlite3.Error)
def unavailable_backup(error):
    current_app.logger.error("Calendar backup operation failed (%s)", type(error).__name__)
    return {"error": "Could not access a backup. Check available disk space and try again."}, 503


@backup_bp.get("/backup")
def download():
    raw = create_backup()
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H%M%SZ")
    return send_file(BytesIO(raw), mimetype="application/json", as_attachment=True,
                     download_name=f"tempora-backup-{date}.json")


@backup_bp.post("/backup/validate")
def validate():
    _, summary = validate_backup(request.get_data())
    return summary


@backup_bp.post("/backup/restore")
def restore():
    digest = request.if_match
    if not digest or digest.star_tag:
        raise BadRequest("Validate the backup before restoring")
    raw = request.get_data()
    return {"recovery_file": restore_backup(raw, next(iter(digest), None))}
