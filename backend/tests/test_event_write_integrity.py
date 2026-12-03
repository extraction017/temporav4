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
