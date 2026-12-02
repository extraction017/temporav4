from datetime import datetime, timedelta
import sqlite3

import pytest

from app import app
from database import DatabaseManager, EventConflictError, db


@pytest.fixture(autouse=True)
def recurring_availability():
    db.update_user_preferences({"availability": [[["09:00", "17:00"]]] * 7})


def _start_date(days=2):
    return (datetime.now() + timedelta(days=days)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )


def _create_series(client, start_date=None, title="Weekly", time="10:00"):
    response = client.post(
        "/events",
        json={
            "title": title,
            "type": "recurring",
            "priority": "medium",
            "category": "Meeting",
            "duration": 30,
            "frequency": 7,
            "start_date": (start_date or _start_date()).isoformat(),
            "preferred_time": {
                "enabled": True,
                "start": time,
                "end": (
                    f"{int(time[:2]) + 1:02d}:{time[3:]}"
                ),
            },
        },
    )
    assert response.status_code == 201, response.get_json()
    series_id = response.get_json()["series_id"]
    events = [event for event in db.get_all_events()
              if event.get("series_id") == series_id]
    return series_id, events


def test_recurring_creation_commits_a_conflict_free_series_atomically():
    client = app.test_client()
    series_id, events = _create_series(client)

    assert len(events) == 5
    assert len({event["id"] for event in events}) == 5
    assert all(event["series_id"] == series_id for event in events)
    assert all(
        datetime.fromisoformat(left["end"])
        <= datetime.fromisoformat(right["start"])
        for left, right in zip(events, events[1:])
    )


def test_first_occurrence_respects_the_requested_start_time():
    client = app.test_client()
    start = _start_date().replace(hour=14)
    response = client.post("/events", json={
        "title": "Afternoon series", "type": "recurring", "priority": "medium",
        "duration": 30, "frequency": 7, "start_date": start.isoformat(),
    })

    assert response.status_code == 201
    assert db.get_all_events()[0]["start"] >= start.isoformat()


def test_batch_insert_rolls_back_every_event_on_a_conflict():
    start = _start_date()
    event = {
        "title": "Batch item",
        "type": "recurring_instance",
        "priority": "medium",
        "category": "Meeting",
        "start": start.isoformat(),
        "end": (start + timedelta(minutes=30)).isoformat(),
        "series_id": "batch",
    }

    with pytest.raises(EventConflictError):
        db.create_event_batch(
            [event, {**event, "title": "Overlapping batch item"}],
            history_operation="create",
        )

    assert db.get_all_events() == []
    with db.get_connection() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM event_history"
        ).fetchone()[0] == 0


def test_future_duration_change_rejects_conflict_without_partial_updates():
    client = app.test_client()
    _, events = _create_series(client)
    target = events[1]
    start = datetime.fromisoformat(target["start"])
    db.create_event({
        "title": "Occupied",
        "type": "event",
        "priority": "medium",
        "category": "Meeting",
        "start": (start + timedelta(minutes=45)).isoformat(),
        "end": (start + timedelta(minutes=75)).isoformat(),
    })
    with db.get_connection() as connection:
        history_before = connection.execute(
            "SELECT COUNT(*) FROM event_history"
        ).fetchone()[0]

    response = client.put(
        f"/events/{target['id']}",
        json={"scope": "future", "duration": 90},
    )

    assert response.status_code == 409
    assert all(event["duration"] == 30 for event in db.get_all_events()
               if event.get("series_id") == events[0]["series_id"])
    with db.get_connection() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM event_history"
        ).fetchone()[0] == history_before


def test_locked_occurrence_rejects_a_series_duration_change():
    client = app.test_client()
    _, events = _create_series(client)
    target = events[1]
    assert client.post(f"/events/{target['id']}/lock").status_code == 200

    response = client.put(
        f"/events/{target['id']}",
        json={"scope": "all", "duration": 45},
    )

    assert response.status_code == 409
    assert all(event["duration"] == 30 for event in db.get_all_events()
               if event.get("series_id") == events[0]["series_id"])
    with db.get_connection() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM event_history"
        ).fetchone()[0] == 1


def test_failed_occurrence_does_not_leave_a_partial_series(monkeypatch):
    import scheduling.recurring_handler as recurring_handler

    calls = 0

    def provide_only_one_slot(start, end, duration, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return start, start + duration
        return None

    monkeypatch.setattr(
        recurring_handler, "find_available_slot", provide_only_one_slot
    )
    response = app.test_client().post(
        "/events",
        json={
            "title": "Incomplete series",
            "type": "recurring",
            "priority": "medium",
            "category": "Meeting",
            "duration": 30,
            "frequency": 7,
            "start_date": _start_date().isoformat(),
        },
    )

    assert response.status_code == 409
    assert db.get_all_events() == []


def test_legacy_orphan_occurrences_are_not_grouped_by_matching_titles():
    start = _start_date()
    first = db.create_event({
        "title": "Legacy meeting",
        "type": "recurring_instance",
        "priority": "medium",
        "category": "Meeting",
        "start": start.isoformat(),
        "end": (start + timedelta(minutes=30)).isoformat(),
        "duration": 30,
        "frequency": 7,
    })
    second = db.create_event({
        "title": "Legacy meeting",
        "type": "recurring_instance",
        "priority": "medium",
        "category": "Meeting",
        "start": (start + timedelta(hours=1)).isoformat(),
        "end": (start + timedelta(hours=1, minutes=30)).isoformat(),
        "duration": 30,
        "frequency": 7,
    })

    response = app.test_client().delete(
        f"/events/{first['id']}?mode=all_future"
    )

    assert response.status_code == 200
    assert db.get_event_by_id(first["id"]) is None
    assert db.get_event_by_id(second["id"]) is not None


def test_series_duration_update_and_undo_restore_every_occurrence():
    client = app.test_client()
    series_id, events = _create_series(client)

    response = client.put(
        f"/events/{events[0]['id']}",
        json={"scope": "all", "duration": 45},
    )
    assert response.status_code == 200
    assert all(
        datetime.fromisoformat(event["end"])
        - datetime.fromisoformat(event["start"]) == timedelta(minutes=45)
        for event in db.get_all_events()
        if event.get("series_id") == series_id
    )

    undone = client.post("/undo")

    assert undone.status_code == 200
    restored = [
        event for event in db.get_all_events()
        if event.get("series_id") == series_id
    ]
    assert len(restored) == len(events)
    assert all(event["duration"] == 30 for event in restored)


def test_undo_does_not_move_an_occurrence_locked_after_series_update():
    client = app.test_client()
    series_id, events = _create_series(client)
    updated = client.put(
        f"/events/{events[0]['id']}",
        json={"scope": "all", "duration": 45},
    )
    assert updated.status_code == 200
    assert client.post(f"/events/{events[1]['id']}/lock").status_code == 200

    undone = client.post("/undo")

    assert undone.status_code == 409
    assert all(
        event["duration"] == 45
        for event in db.get_all_events()
        if event.get("series_id") == series_id
    )


def test_future_delete_and_undo_are_scoped_to_the_stable_series_id():
    client = app.test_client()
    series_id, series = _create_series(client, title="Same title", time="10:00")
    other_series_id, other_series = _create_series(
        client, start_date=_start_date(3), title="Same title", time="14:00"
    )
    target = series[1]

    response = client.delete(
        f"/events/{target['id']}?mode=all_future"
    )
    assert response.status_code == 200
    remaining = db.get_all_events()
    assert len([event for event in remaining
                if event.get("series_id") == series_id]) == 1
    assert len([event for event in remaining
                if event.get("series_id") == other_series_id]) == len(other_series)

    undone = client.post("/undo")
    assert undone.status_code == 200
    restored = db.get_all_events()
    assert len([event for event in restored
                if event.get("series_id") == series_id]) == len(series)
    assert len([event for event in restored
                if event.get("series_id") == other_series_id]) == len(other_series)


def test_recurrence_creation_undo_removes_every_created_instance():
    client = app.test_client()
    series_id, events = _create_series(client)

    undone = client.post("/undo")

    assert undone.status_code == 200
    assert not [
        event for event in db.get_all_events()
        if event.get("series_id") == series_id
    ]
    assert len(events) == 5


def test_old_event_schema_is_migrated_with_series_identity(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            priority TEXT NOT NULL,
            type TEXT NOT NULL,
            category TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            locked INTEGER DEFAULT 0,
            parent_id INTEGER,
            duration INTEGER,
            frequency INTEGER,
            earliest_start TEXT,
            deadline TEXT,
            preferred_time TEXT,
            notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (parent_id) REFERENCES events(id) ON DELETE CASCADE
        )"""
    )
    connection.commit()
    connection.close()

    DatabaseManager(path).init_db()

    with sqlite3.connect(path) as migrated:
        columns = {
            row[1] for row in migrated.execute("PRAGMA table_info(events)")
        }
        assert "series_id" in columns
