from flask import Flask
from werkzeug.exceptions import HTTPException
from flask_cors import CORS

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

# Create Flask app
app = Flask(__name__)

# Configure CORS (Cross-Origin Resource Sharing)
# Allows frontend (running on port 5173/5174) to communicate with backend (port 5000)
# Without this, browsers block the connection for security reasons
CORS(
    app,
    origins=[f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 5174)],
    supports_credentials=True,
    methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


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


# Health check endpoint
@app.route("/")
def index():
    """Simple health check endpoint to verify server is running."""
    return {
        "status": "running",
        "version": "4.0-alpha.5-dev",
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
