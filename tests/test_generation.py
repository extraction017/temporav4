from datetime import datetime, timedelta

from app import app
from database import db


def test_event_api_creates_and_returns_a_deterministic_commitment():
    start = datetime.now().replace(
        hour=9, minute=0, second=0, microsecond=0
    ) + timedelta(days=1)
    if start <= datetime.now():
        start += timedelta(days=1)
    payload = {
        "title": "Browser verification appointment",
        "priority": "high",
        "category": "Meeting",
        "type": "event",
        "start": start.isoformat(),
        "end": (start + timedelta(hours=1)).isoformat(),
    }

    client = app.test_client()
    created = client.post("/events", json=payload)

    assert created.status_code == 201
    event = created.get_json()
    assert event["title"] == payload["title"]
    assert event["start"] == payload["start"]
    assert client.get("/events").get_json() == [event]
    assert db.get_event_by_id(event["id"])["end"] == payload["end"]

    undone = client.post("/undo")
    assert undone.status_code == 200
    assert undone.get_json()["operation"] == "create"
    assert client.get("/events").get_json() == []
