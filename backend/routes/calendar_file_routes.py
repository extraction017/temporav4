from datetime import date
from io import BytesIO

from flask import Blueprint, request, send_file
from werkzeug.exceptions import BadRequest, Conflict

from calendar_files import export_file, import_file, parse_file, preview_file
from database import EventConflictError, db


calendar_files_bp = Blueprint("calendar_files", __name__)


@calendar_files_bp.get("/calendar/export")
def download_calendar():
    try:
        start = date.fromisoformat(request.args.get("start", ""))
        end = date.fromisoformat(request.args.get("end", ""))
    except ValueError:
        raise BadRequest("Choose a start date and an exclusive end date") from None
    try:
        data = export_file(start, end)
    except ValueError as error:
        raise BadRequest(str(error)) from None
    return send_file(BytesIO(data), mimetype="text/calendar", as_attachment=True,
                     download_name=f"tempora-calendar-{start.isoformat()}.ics")


@calendar_files_bp.post("/calendar/import/preview")
@calendar_files_bp.post("/calendar/import")
def upload_calendar():
    raw = request.get_data()
    try:
        entries, skipped = parse_file(raw)
        if request.path.endswith("/preview"):
            with db.get_connection() as conn:
                ready, events, digest = preview_file(conn, entries, raw)
            return {"ready": len(ready), "events": events, "skipped": skipped, "digest": digest}
        expected = next(iter(request.if_match), None)
        if not expected or request.if_match.star_tag:
            raise BadRequest("Preview the calendar file before importing")
        return {"imported": import_file(entries, raw, expected)}, 201
    except EventConflictError as error:
        raise Conflict(str(error)) from None
    except ValueError as error:
        raise BadRequest(str(error)) from None
