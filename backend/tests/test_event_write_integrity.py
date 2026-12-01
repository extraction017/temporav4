from datetime import datetime, timedelta

from app import app
from database import EventConflictError, db


def _event(title, start, locked=False):
    return db.create_event({
        "title": title,
        "type": "event",
        "category": "Meeting",
        "priority": "medium",
        "start": start.isoformat(),
        "end": (start + timedelta(hours=1)).isoformat(),
        "locked": locked,
    })


def test_database_creation_rejects_an_overlap_atomically():
    start = datetime.now() + timedelta(days=1)
    _event("First", start)

    try:
        _event("Overlapping", start + timedelta(minutes=30))
    except EventConflictError:
        pass
    else:
        raise AssertionError("Overlapping event was inserted")

    assert len(db.get_all_events()) == 1


def test_failed_time_updates_do_not_create_undo_entries():
    start = datetime.now() + timedelta(days=1)
    event = _event("Movable", start)
    _event("Occupied", start + timedelta(hours=1))
    client = app.test_client()

    conflict = client.put(
        f"/events/{event['id']}",
        json={
            "start": (start + timedelta(minutes=90)).isoformat(),
            "end": (start + timedelta(minutes=150)).isoformat(),
        },
    )
    assert conflict.status_code == 409
    assert db.get_event_by_id(event["id"])["start"] == event["start"]
    with db.get_connection() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM event_history"
        ).fetchone()[0] == 0

    locked = _event("Locked", start + timedelta(hours=3), locked=True)
    rejected = client.put(
        f"/events/{locked['id']}",
        json={
            "start": (start + timedelta(hours=5)).isoformat(),
            "end": (start + timedelta(hours=6)).isoformat(),
        },
    )
    assert rejected.status_code == 409
    assert db.get_event_by_id(locked["id"])["start"] == locked["start"]
    with db.get_connection() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM event_history"
        ).fetchone()[0] == 0


def test_score_impact_accepts_full_iso_event_datetime():
    client = app.test_client()
    response = client.post(
        "/score-impact",
        json={
            "event": {
                "title": "Browser edit",
                "start": "2026-12-02T11:15:00",
                "end": "2026-12-02T12:15:00",
                "category": "Work",
                "priority": "medium",
            },
            "context": "edit",
            "exclude_id": 999,
        },
    )
    assert response.status_code == 200
    assert "health_delta" in response.get_json()
