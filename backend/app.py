from pathlib import Path
from secrets import token_urlsafe

from flask import Flask, g, request, send_from_directory
from flask.json.provider import DefaultJSONProvider
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.exceptions import BadRequest, Forbidden, HTTPException, NotFound, RequestEntityTooLarge, UnsupportedMediaType
from backup import BACKUP_LIMIT
from calendar_files import CALENDAR_FILE_LIMIT
from utils.json_data import SQLITE_INTEGER_LIMIT, load_json
from version import VERSION

# Import route registration functions (each registers related endpoints)
from routes.event_routes import register_event_routes
from routes.preference_routes import register_preference_routes
from routes.statistics_routes import register_statistics_routes
from routes.search_routes import search_bp
from routes.history_routes import history_bp
from routes.template_routes import template_bp
from routes.planning_routes import planning_bp
from routes.personalization_routes import personalization_bp
from routes.project_routes import projects_bp
from routes.task_routes import tasks_bp
from routes.task_recurrence_routes import task_recurrences_bp
from routes.backup_routes import backup_bp
from routes.calendar_file_routes import calendar_files_bp
from routes.focus_routes import focus_bp
from routes.workspace_routes import workspace_bp

# Create Flask app
class LocalJSONProvider(DefaultJSONProvider):
    def loads(self, data, **kwargs):
        return super().loads(data, **kwargs) if kwargs else load_json(data)


app = Flask(__name__)
app.json = LocalJSONProvider(app)
app.config.update(
    TRUSTED_HOSTS=["localhost", "127.0.0.1"],
    MAX_CONTENT_LENGTH=256 * 1024,
)
DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
# Preserve unprefixed local API clients while serving the built browser app on the same origin.
app.wsgi_app = DispatcherMiddleware(app.wsgi_app, {"/api": app.wsgi_app})

FRONTEND_ORIGINS = [f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 5174)]


@app.before_request
def enforce_local_request():
    # Resolve the trusted host before custom request checks or any database work.
    own_origin = request.host_url.rstrip("/")
    origin = request.headers.get("Origin")
    release_origin = app.config.get("RELEASE_ORIGIN")
    if release_origin and own_origin != release_origin:
        raise BadRequest("Unexpected Tempora workspace address")
    if origin is not None and origin != own_origin and (release_origin or origin not in FRONTEND_ORIGINS):
        raise Forbidden("This browser origin is not allowed")
    if len(request.query_string) > 4096:
        raise BadRequest("Request query is too large")
    if any(type(value) is int and value > SQLITE_INTEGER_LIMIT for value in (request.view_args or {}).values()):
        raise NotFound()
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    fetch_site = request.headers.get("Sec-Fetch-Site")
    if origin is None and (fetch_site == "cross-site" or (release_origin and fetch_site != "same-origin")):
        raise Forbidden("Cross-site requests are not allowed")
    is_backup = request.endpoint in {"backup.validate", "backup.restore"}
    is_calendar = request.endpoint == "calendar_files.upload_calendar"
    if is_backup:
        request.max_content_length = BACKUP_LIMIT
    if is_calendar:
        request.max_content_length = CALENDAR_FILE_LIMIT
    if request.content_length is not None and request.content_length > request.max_content_length:
        raise RequestEntityTooLarge()
    if is_calendar and request.mimetype != "text/calendar":
        raise UnsupportedMediaType("Send a text/calendar file")
    if is_backup and not request.is_json:
        raise UnsupportedMediaType("Send an application/json request")
    if request.get_data(cache=True):
        if is_calendar or is_backup:
            return
        if not request.is_json:
            raise UnsupportedMediaType("Send an application/json request")
        try:
            data = request.get_json()
        except RecursionError:
            raise BadRequest("JSON request is nested too deeply") from None
        if not isinstance(data, dict):
            raise BadRequest("Request body must be an object")


@app.after_request
def security_headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if app.config.get("RELEASE_ORIGIN"):
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    elif (origin := request.headers.get("Origin")) in FRONTEND_ORIGINS:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Expose-Headers"] = "Content-Disposition"
        response.vary.add("Origin")
        if request.method == "OPTIONS":
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, If-Match"
    if request.endpoint == "workspace" and response.status_code in {200, 304}:
        # FullCalendar sizes elements with style attributes. The toast library inserts
        # style elements using the matching nonce supplied to its CSS runtime.
        response.headers["Content-Security-Policy"] = (
            f"default-src 'self'; script-src 'self' 'nonce-{g.style_nonce}'; "
            f"style-src 'self' 'nonce-{g.style_nonce}'; style-src-attr 'unsafe-inline'; "
            "img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
    else:
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    return response


@app.errorhandler(HTTPException)
def http_error(error):
    response = error.get_response()
    response.set_data(app.json.dumps({"error": error.description}))
    response.mimetype = "application/json"
    return response


# Register routes (same pattern as original app.py)
# Each function registers related endpoints with the Flask app
register_event_routes(app)
register_preference_routes(app)
register_statistics_routes(app)

# Register blueprint routes
app.register_blueprint(search_bp)
app.register_blueprint(history_bp)
app.register_blueprint(template_bp)
app.register_blueprint(planning_bp)
app.register_blueprint(personalization_bp)
app.register_blueprint(projects_bp)
app.register_blueprint(tasks_bp)
app.register_blueprint(task_recurrences_bp)
app.register_blueprint(backup_bp)
app.register_blueprint(calendar_files_bp)
app.register_blueprint(focus_bp)
app.register_blueprint(workspace_bp)


@app.get("/app")
def workspace():
    try:
        page = (app.config.get("FRONTEND_DIST", DIST) / "index.html").read_text(encoding="utf-8")
    except FileNotFoundError:
        raise BadRequest("Build the frontend with npm run build before opening this workspace") from None
    g.style_nonce = token_urlsafe(24)
    release_flag = ";window.temporaRelease=true" if app.config.get("RELEASE_ORIGIN") else ""
    script = f'<script nonce="{g.style_nonce}">window.__nonce__=document.currentScript.nonce{release_flag}</script>'
    return page.replace("</head>", script + "\n</head>", 1)


@app.get("/assets/<path:name>")
def workspace_asset(name):
    return send_from_directory(app.config.get("FRONTEND_DIST", DIST) / "assets", name)


@app.get("/app-icon.ico")
def workspace_icon():
    return send_from_directory(app.config.get("FRONTEND_DIST", DIST), "app-icon.ico")


# Health check endpoint
@app.route("/")
def index():
    """Simple health check endpoint to verify server is running."""
    return {
        "status": "running",
        "version": VERSION,
        "message": "Tempora Backend API",
    }


if __name__ == "__main__":
    from database import db

    db.init_db()
    app.run(host="127.0.0.1", port=5000, debug=False)
