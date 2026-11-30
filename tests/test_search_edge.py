from datetime import datetime, timedelta

from app import app
from database import db


def test_search_handles_empty_results_and_special_characters():
    client = app.test_client()
    empty = client.get("/events/search?q=missing%20%26%20stuff")
    assert empty.status_code == 200
    assert empty.get_json()["count"] == 0

    start = datetime.now() + timedelta(days=1)
    db.create_event({
        "title": "Plan 100% safely",
        "type": "event",
        "category": "Personal",
        "priority": "medium",
        "start": start.isoformat(),
        "end": (start + timedelta(minutes=30)).isoformat(),
    })
    filtered = client.get("/events/search?category=NotACategory")

    assert filtered.status_code == 200
    assert filtered.get_json()["events"] == []
