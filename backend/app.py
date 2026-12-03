from pathlib import Path

from flask import Flask, request, send_from_directory
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.exceptions import BadRequest, Forbidden, HTTPException, RequestEntityTooLarge, UnsupportedMediaType
from flask_cors import CORS
from backup import BACKUP_LIMIT

# Import route registration functions (each registers related endpoints)
from routes.event_routes import register_event_routes
from routes.preference_routes import register_preference_routes
from routes.score_routes import register_score_routes
from routes.statistics_routes import register_statistics_routes
from routes.search_routes import search_bp
from routes.history_routes import history_bp
from routes.insights_routes import insights_bp
from routes.history_scores_routes import history_scores_bp
from routes.template_routes import template_bp
from routes.planning_routes import planning_bp
from routes.personalization_routes import personalization_bp
from routes.project_routes import projects_bp
from routes.task_routes import tasks_bp
from routes.task_recurrence_routes import task_recurrences_bp
from routes.backup_routes import backup_bp

# Create Flask app
app = Flask(__name__)
app.config.update(
    TRUSTED_HOSTS=["localhost", "127.0.0.1"],
    MAX_CONTENT_LENGTH=256 * 1024,
)
DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
# Preserve unprefixed local API clients while serving the built browser app on the same origin.
app.wsgi_app = DispatcherMiddleware(app.wsgi_app, {"/api": app.wsgi_app})

FRONTEND_ORIGINS = [f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 5174)]
CORS(
    app,
    origins=FRONTEND_ORIGINS,
    methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "If-Match"],
    expose_headers=["Content-Disposition"],
)


@app.before_request
def enforce_local_request():
    # Resolve the trusted host before custom request checks or any database work.
    own_origin = request.host_url.rstrip("/")
    origin = request.headers.get("Origin")
    if origin is not None and origin != own_origin and origin not in FRONTEND_ORIGINS:
        raise Forbidden("This browser origin is not allowed")
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    if origin is None and request.headers.get("Sec-Fetch-Site") == "cross-site":
        raise Forbidden("Cross-site requests are not allowed")
    is_backup = request.endpoint in {"backup.validate", "backup.restore"}
    if is_backup:
        request.max_content_length = BACKUP_LIMIT
    if request.content_length is not None and request.content_length > request.max_content_length:
        raise RequestEntityTooLarge()
    if request.get_data(cache=True):
        if not request.is_json:
            raise UnsupportedMediaType("Send an application/json request")
        if not is_backup:
            try:
                data = request.get_json()
            except (RecursionError, ValueError):
                raise BadRequest("Invalid JSON request") from None
            if not isinstance(data, dict):
                raise BadRequest("Request body must be an object")


@app.after_request
def security_headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.endpoint == "workspace" and response.status_code in {200, 304}:
        # FullCalendar and task status charts size elements with inline style attributes.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; "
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
register_score_routes(app)
register_statistics_routes(app)

# Register blueprint routes
app.register_blueprint(search_bp)
app.register_blueprint(history_bp)
app.register_blueprint(insights_bp)
app.register_blueprint(history_scores_bp)
app.register_blueprint(template_bp)
app.register_blueprint(planning_bp)
app.register_blueprint(personalization_bp)
app.register_blueprint(projects_bp)
app.register_blueprint(tasks_bp)
app.register_blueprint(task_recurrences_bp)
app.register_blueprint(backup_bp)


@app.get("/app")
def workspace():
    return send_from_directory(DIST, "index.html")


@app.get("/assets/<path:name>")
def workspace_asset(name):
    return send_from_directory(DIST / "assets", name)


# Health check endpoint
@app.route("/")
def index():
    """Simple health check endpoint to verify server is running."""
    return {
        "status": "running",
        "version": "4.0-alpha.6-dev",
        "message": "Tempora Backend API",
        "endpoints": {
            "events": "/events",
            "preferences": "/preferences",
            "health_score": "/health-score",
            "productivity_score": "/productivity-score",
            "statistics": "/statistics",
            "planning": "/planning/preview"
        }
    }


if __name__ == "__main__":
    from database import db

    db.init_db()
    app.run(host="127.0.0.1", port=5000, debug=False)
