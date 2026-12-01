from datetime import datetime, timedelta

from app import app
from database import db


def test_search_applies_text_category_and_priority_filters():
    start = datetime.now() + timedelta(days=1)
    event = db.create_event({
        "title": "Quarterly planning",
        "type": "event",
        "category": "Work",
        "priority": "high",
        "start": start.isoformat(),
        "end": (start + timedelta(hours=1)).isoformat(),
        "notes": "Roadmap review",
    })

    response = app.test_client().get(
        "/events/search?q=roadmap&category=Work&priority=high"
    )

    assert response.status_code == 200
    result = response.get_json()
    assert result["count"] == 1
    assert result["events"][0]["id"] == event["id"]
    assert result["filters_applied"]["search"] == "roadmap"
