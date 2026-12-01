from contextvars import copy_context
from datetime import datetime, timedelta, timezone
from threading import Event, Thread

from app import app
from database import db


def _next_workday():
    return datetime.now().replace(
        hour=0, minute=0, second=0, microsecond=0
    ) + timedelta(days=1)


def _add_anchor(
    day, start_hour=12, start_minute=0, duration_minutes=60, locked=False
):
    start = day.replace(hour=start_hour, minute=start_minute)
    return db.create_event({
        "title": "Fixed meeting",
        "type": "event",
        "category": "Meeting",
        "priority": "high",
        "start": start.isoformat(),
        "end": (start + timedelta(minutes=duration_minutes)).isoformat(),
        "locked": locked,
    })


def _add_task(
    day, title="Proposal", locked=False, deadline_hour=17, duration=60,
    start_hour=10,
):
    start = day.replace(hour=start_hour)
    return db.create_event({
        "title": title,
        "type": "floating",
        "category": "Work",
        "priority": "high",
        "start": start.isoformat(),
        "end": (start + timedelta(minutes=duration)).isoformat(),
        "locked": locked,
        "duration": duration,
        "earliest_start": day.replace(hour=9).isoformat(),
        "deadline": day.replace(hour=deadline_hour).isoformat(),
        "preferred_time": {"enabled": False},
    })


def _move_work_hours_to_noon():
    preferences = db.get_user_preferences()
    preferences["work_start"] = "12:00"
    db.update_user_preferences(preferences)


def _preview(client):
    response = client.post("/planning/preview", json={"horizon_days": 3})
    assert response.status_code == 200
    return response.get_json()


def test_preview_apply_and_repeated_apply_are_stale_safe():
    day = _next_workday()
    _move_work_hours_to_noon()
    anchor = _add_anchor(day, locked=True)
    task = _add_task(day)
    client = app.test_client()

    preview = _preview(client)

    assert preview["task_count"] == 1
    assert preview["infeasible"] == []
    assert len(preview["moves"]) == 1
    repeated_preview = _preview(client)
    assert repeated_preview["plan_id"] == preview["plan_id"]
    move = preview["moves"][0]
    assert move["new_start"] != move["old_start"]
    moved_start = datetime.fromisoformat(move["new_start"])
    moved_end = datetime.fromisoformat(move["new_end"])
    assert moved_end - moved_start == timedelta(minutes=task["duration"])
    assert moved_start.date() == day.date()
    assert not (
        moved_start < datetime.fromisoformat(anchor["end"])
        and moved_end > datetime.fromisoformat(anchor["start"])
    )

    result = client.post(
        "/planning/apply",
        json={"plan_id": preview["plan_id"], "moves": preview["moves"]},
    )
    assert result.status_code == 200, result.get_json()
    assert result.get_json()["applied"] == 1
    updated = db.get_event_by_id(task["id"])
    assert updated["start"] == move["new_start"]
    assert updated["end"] == move["new_end"]

    repeated = client.post(
        "/planning/apply",
        json={"plan_id": preview["plan_id"], "moves": preview["moves"]},
    )
    assert repeated.status_code == 409
    assert repeated.get_json()["applied"] == 0

    # The former slot became ineligible when work hours changed. Undo cannot
    # restore it until those hours allow it again.
    rejected_undo = client.post("/undo")
    assert rejected_undo.status_code == 409
    assert db.get_event_by_id(task["id"]) == updated
    db.update_user_preferences({"work_start": "09:00"})

    undone = client.post("/undo")
    assert undone.status_code == 200
    assert undone.get_json()["operation"] == "optimize"
    restored = db.get_event_by_id(task["id"])
    assert restored["start"] == task["start"]
    assert restored["end"] == task["end"]


def test_conflicting_and_infeasible_moves_roll_back_as_one_transaction():
    day = _next_workday()
    _move_work_hours_to_noon()
    anchor = _add_anchor(day)
    first = _add_task(day, "First task")
    second = _add_task(day, "Second task", start_hour=11)
    client = app.test_client()
    preview = _preview(client)
    assert len(preview["moves"]) == 2

    overlapping = [dict(move) for move in preview["moves"]]
    overlapping[1]["new_start"] = overlapping[0]["new_start"]
    overlapping[1]["new_end"] = overlapping[0]["new_end"]
    conflict = client.post(
        "/planning/apply",
        json={"plan_id": preview["plan_id"], "moves": overlapping},
    )
    assert conflict.status_code == 409
    assert set(conflict.get_json()["rejected"]) == {first["id"], second["id"]}

    overdue = [dict(move) for move in preview["moves"]]
    overdue[1]["new_start"] = day.replace(hour=16, minute=30).isoformat()
    overdue[1]["new_end"] = day.replace(hour=17, minute=30).isoformat()
    deadline_conflict = client.post(
        "/planning/apply",
        json={"plan_id": preview["plan_id"], "moves": overdue},
    )
    assert deadline_conflict.status_code == 409
    assert second["id"] in deadline_conflict.get_json()["rejected"]

    assert db.get_event_by_id(first["id"])["start"] == first["start"]
    assert db.get_event_by_id(second["id"])["start"] == second["start"]
    assert db.get_event_by_id(anchor["id"])["start"] == anchor["start"]


def test_stale_preview_is_rejected_after_task_or_anchor_changes():
    day = _next_workday()
    _move_work_hours_to_noon()
    _add_anchor(day)
    task = _add_task(day)
    client = app.test_client()
    preview = _preview(client)
    db.update_event(task["id"], {"title": "Changed after preview"})

    response = client.post(
        "/planning/apply",
        json={"plan_id": preview["plan_id"], "moves": preview["moves"]},
    )

    assert response.status_code == 409
    assert "stale" in response.get_json()["error"]
    changed = db.get_event_by_id(task["id"])
    assert changed["start"] == task["start"]
    assert changed["title"] == "Changed after preview"


def test_apply_rejects_preview_after_a_concurrent_database_change():
    day = _next_workday()
    _move_work_hours_to_noon()
    task = _add_task(day)
    client = app.test_client()
    preview = _preview(client)
    started = Event()
    result = {}

    def apply_preview():
        started.set()
        with app.test_client() as concurrent_client:
            result["response"] = concurrent_client.post(
                "/planning/apply",
                json={"plan_id": preview["plan_id"], "moves": preview["moves"]},
            )

    worker = Thread(target=copy_context().run, args=(apply_preview,))
    with db.get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "UPDATE events SET title = ?, updated_at = ? WHERE id = ?",
            (
                "Concurrent change",
                datetime.now().isoformat(timespec="microseconds"),
                task["id"],
            ),
        )
        worker.start()
        assert started.wait(timeout=5)

    worker.join(timeout=5)
    assert not worker.is_alive()
    response = result["response"]

    assert response.status_code == 409
    assert "stale" in response.get_json()["error"]
    changed = db.get_event_by_id(task["id"])
    assert changed["title"] == "Concurrent change"
    assert changed["start"] == task["start"]


def test_apply_rejects_valid_but_unpreviewed_schedule_changes():
    day = _next_workday()
    _move_work_hours_to_noon()
    task = _add_task(day)
    client = app.test_client()
    preview = _preview(client)
    altered_moves = [dict(move) for move in preview["moves"]]
    altered_moves[0]["new_start"] = day.replace(hour=16).isoformat()
    altered_moves[0]["new_end"] = day.replace(hour=17).isoformat()

    response = client.post(
        "/planning/apply",
        json={"plan_id": preview["plan_id"], "moves": altered_moves},
    )

    assert response.status_code == 409
    assert "modified" in response.get_json()["error"]
    assert db.get_event_by_id(task["id"])["start"] == task["start"]


def test_apply_rolls_back_all_moves_when_a_database_write_fails():
    day = _next_workday()
    _move_work_hours_to_noon()
    first = _add_task(day, "First task")
    second = _add_task(day, "Second task", start_hour=11)
    client = app.test_client()
    preview = _preview(client)
    assert len(preview["moves"]) == 2
    with db.get_connection() as connection:
        connection.execute(
            f"""
            CREATE TRIGGER reject_second_schedule_move
            BEFORE UPDATE OF start_time ON events
            WHEN OLD.id = {second['id']}
            BEGIN
                SELECT RAISE(ABORT, 'injected schedule write failure');
            END
            """
        )

    response = client.post(
        "/planning/apply",
        json={"plan_id": preview["plan_id"], "moves": preview["moves"]},
    )

    assert response.status_code == 500
    assert db.get_event_by_id(first["id"])["start"] == first["start"]
    assert db.get_event_by_id(second["id"])["start"] == second["start"]
    with db.get_connection() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM event_history"
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM planning_previews WHERE plan_id = ?",
            (preview["plan_id"],),
        ).fetchone()[0] == 1


def test_locked_floating_tasks_are_not_planned_or_movable():
    day = _next_workday()
    _move_work_hours_to_noon()
    task = _add_task(day, locked=True)
    client = app.test_client()
    preview = _preview(client)

    assert preview["task_count"] == 0
    assert preview["moves"] == []
    move = {
        "id": task["id"],
        "old_start": task["start"],
        "old_end": task["end"],
        "new_start": day.replace(hour=12).isoformat(),
        "new_end": day.replace(hour=13).isoformat(),
    }
    response = client.post(
        "/planning/apply",
        json={"plan_id": preview["plan_id"], "moves": [move]},
    )
    assert response.status_code == 409
    assert task["id"] in response.get_json()["rejected"]
    assert db.get_event_by_id(task["id"])["start"] == task["start"]


def test_infeasible_task_is_reported_when_its_deadline_window_is_full():
    day = _next_workday()
    start = day.replace(hour=9)
    while start < day.replace(hour=18):
        _add_anchor(
            day, start.hour, start.minute, duration_minutes=30
        )
        start += timedelta(minutes=30)
    task = _add_task(day, deadline_hour=18, duration=120, start_hour=7)
    client = app.test_client()

    preview = client.post("/planning/preview", json={"horizon_days": 2})

    assert preview.status_code == 200
    result = preview.get_json()
    assert result["moves"] == []
    assert result["infeasible"] == [{
        "id": task["id"],
        "title": task["title"],
        "reason": "No available work-time slot before its deadline",
    }]


def test_planning_routes_reject_invalid_request_shapes():
    client = app.test_client()

    assert client.post("/planning/preview", json={"horizon_days": "2"}).status_code == 400
    assert client.post("/planning/apply", json=[]).status_code == 400
    assert client.post("/planning/apply", json={"moves": []}).status_code == 400


def test_datetime_parser_preserves_instants_as_local_wall_time():
    from utils.datetime_utils import parse_datetime

    timestamp = "2026-03-29T01:30:00+02:00"
    expected = datetime(2026, 3, 29, 0, 30)

    assert parse_datetime(timestamp) == expected


def test_candidate_slots_round_up_after_earliest_without_before_deadline():
    from scheduling.core import find_candidate_slots

    preferences = {
        "work_start": "09:00",
        "work_end": "18:00",
        "sleep_start": "23:00",
        "sleep_end": "07:00",
        "round_to_minutes": 15,
    }
    day = _next_workday()
    earliest = day.replace(hour=9, minute=7)
    deadline = day.replace(hour=10, minute=0)
    task = {
        "start": earliest.isoformat(),
        "end": deadline.isoformat(),
        "duration": 30,
        "priority": "medium",
        "category": "Work",
        "preferred_time": {"enabled": False},
    }

    candidates = find_candidate_slots(
        task, [], preferences, earliest, deadline, day.replace(hour=8)
    )

    assert candidates
    assert candidates[0][1] == day.replace(hour=9, minute=15)
    assert candidates[0][2] <= deadline


def test_sleep_and_work_boundaries_exclude_midnight_crossing_slot():
    from scheduling.core import find_candidate_slots

    preferences = {
        "work_start": "07:00",
        "work_end": "18:00",
        "sleep_start": "23:00",
        "sleep_end": "07:00",
        "round_to_minutes": 15,
    }
    day = _next_workday()
    earliest = day.replace(hour=7)
    deadline = day.replace(hour=9)
    task = {
        "start": earliest.isoformat(),
        "end": deadline.isoformat(),
        "duration": 120,
        "priority": "medium",
        "category": "Personal",
        "preferred_time": {"enabled": False},
    }

    candidates = find_candidate_slots(
        task, [], preferences, earliest, deadline, day.replace(hour=6)
    )

    assert len(candidates) == 1
    assert candidates[0][1] == day.replace(hour=7)
    assert candidates[0][2] == day.replace(hour=9)


def test_europe_berlin_spring_nonexistent_and_conversion_helpers():
    from utils.datetime_utils import (
        local_datetime_to_utc,
        resolve_local_datetime,
        utc_datetime_to_local,
    )

    try:
        resolve_local_datetime("2027-03-28T02:30:00", "Europe/Berlin")
        assert False, "Nonexistent local time must be rejected"
    except ValueError as error:
        assert "Nonexistent local time" in str(error)

    utc = local_datetime_to_utc(
        "2027-03-28T03:30:00", "Europe/Berlin"
    )
    assert utc.isoformat() == "2027-03-28T01:30:00+00:00"
    assert utc_datetime_to_local(
        "2027-03-28T01:30:00Z", "Europe/Berlin"
    ).isoformat() == "2027-03-28T03:30:00+02:00"


def test_europe_berlin_autumn_ambiguous_explicit_earlier_later_and_reject():
    from utils.datetime_utils import resolve_local_datetime

    ambiguous = "2027-10-31T02:30:00"
    earlier = resolve_local_datetime(
        ambiguous, "Europe/Berlin", ambiguous="earlier"
    )
    later = resolve_local_datetime(
        ambiguous, "Europe/Berlin", ambiguous="later"
    )
    assert earlier.utcoffset().total_seconds() == 2 * 60 * 60
    assert later.utcoffset().total_seconds() == 60 * 60
    assert earlier.astimezone(__import__("datetime").timezone.utc).isoformat() == "2027-10-31T00:30:00+00:00"
    assert later.astimezone(__import__("datetime").timezone.utc).isoformat() == "2027-10-31T01:30:00+00:00"

    try:
        resolve_local_datetime(
            ambiguous, "Europe/Berlin", ambiguous="reject"
        )
        assert False, "Ambiguous local time must be rejected when configured"
    except ValueError as error:
        assert "Ambiguous local time" in str(error)


def test_spring_interval_crossing_dst_has_elapsed_task_duration():
    from utils.datetime_utils import (
        elapsed_minutes,
        resolve_local_datetime,
    )

    start = resolve_local_datetime(
        "2027-03-28T01:30:00", "Europe/Berlin"
    )
    end = resolve_local_datetime(
        "2027-03-28T03:30:00", "Europe/Berlin"
    )
    assert elapsed_minutes(start, end) == 60
    assert (end.replace(tzinfo=None) - start.replace(tzinfo=None)).total_seconds() == 2 * 60 * 60


def test_dst_earliest_and_deadline_reject_outside_window():
    from scheduling.core import find_candidate_slots
    from utils.datetime_utils import resolve_local_datetime

    preferences = {
        "work_start": "01:00",
        "work_end": "05:00",
        "sleep_start": "20:00",
        "sleep_end": "21:00",
        "round_to_minutes": 15,
    }
    earliest = resolve_local_datetime(
        "2027-03-28T03:00:00", "Europe/Berlin"
    ).replace(tzinfo=None)
    deadline = resolve_local_datetime(
        "2027-03-28T04:00:00", "Europe/Berlin"
    ).replace(tzinfo=None)
    task = {
        "duration": 60,
        "priority": "medium",
        "category": "Work",
        "preferred_time": {"enabled": False},
    }

    spring_gap_candidates = find_candidate_slots(
        task, [], preferences, earliest, deadline,
        datetime(2027, 3, 28, 1),
    )
    assert spring_gap_candidates
    _, start, end = spring_gap_candidates[0]
    assert start.isoformat() == "2027-03-28T03:00:00"
    assert end.isoformat() == "2027-03-28T04:00:00"


def test_overnight_sleep_protects_the_previous_day_interval():
    from scheduling.core import overlaps_sleep

    preferences = {"sleep_start": "23:00", "sleep_end": "07:00"}

    assert overlaps_sleep(
        datetime(2027, 3, 29, 2), datetime(2027, 3, 29, 3), preferences
    )
    assert not overlaps_sleep(
        datetime(2027, 3, 29, 7), datetime(2027, 3, 29, 8), preferences
    )


def test_candidate_iteration_skips_nonexistent_spring_hour():
    from scheduling.core import find_candidate_slots

    preferences = {
        "work_start": "01:00",
        "work_end": "05:00",
        "sleep_start": "20:00",
        "sleep_end": "21:00",
        "round_to_minutes": 15,
    }
    task = {
        "duration": 15,
        "priority": "medium",
        "category": "Work",
        "preferred_time": {"enabled": False},
    }
    schedule = [{
        "start": "2027-03-28T01:00:00",
        "end": "2027-03-28T03:15:00",
    }]

    candidates = find_candidate_slots(
        task,
        schedule,
        preferences,
        datetime(2027, 3, 28, 1),
        datetime(2027, 3, 28, 4),
        datetime(2027, 3, 28, 1),
    )

    assert candidates
    assert datetime(2027, 3, 28, 3, 15) in [
        candidate[1] for candidate in candidates
    ]
    assert all(candidate[1].hour != 2 for candidate in candidates)


def test_candidate_iteration_skips_both_repeated_autumn_hours():
    from scheduling.core import find_candidate_slots

    preferences = {
        "work_start": "01:00",
        "work_end": "04:00",
        "sleep_start": "20:00",
        "sleep_end": "21:00",
        "round_to_minutes": 15,
    }
    task = {
        "duration": 30,
        "priority": "medium",
        "category": "Work",
        "preferred_time": {"enabled": False},
    }

    candidates = find_candidate_slots(
        task,
        [],
        preferences,
        datetime(2027, 10, 31, 1, 30),
        datetime(2027, 10, 31, 3, 30),
        datetime(2027, 10, 31, 0, 30),
    )

    assert candidates
    assert candidates[0][1] == datetime(2027, 10, 31, 3)
    assert all(candidate[1].hour != 2 for candidate in candidates)


def test_autumn_transition_candidate_duration_uses_elapsed_time():
    from scheduling.core import find_candidate_slots
    from utils.datetime_utils import resolve_local_datetime

    preferences = {
        "work_start": "01:00",
        "work_end": "04:00",
        "sleep_start": "20:00",
        "sleep_end": "21:00",
        "round_to_minutes": 15,
    }
    task = {
        "duration": 180,
        "priority": "medium",
        "category": "Work",
        "preferred_time": {"enabled": False},
    }
    candidates = find_candidate_slots(
        task,
        [],
        preferences,
        datetime(2027, 10, 31, 1, 30),
        datetime(2027, 10, 31, 3, 45),
        datetime(2027, 10, 31, 0, 30),
    )
    slot = next(
        candidate for candidate in candidates
        if candidate[1] == datetime(2027, 10, 31, 1, 30)
    )
    start = resolve_local_datetime(slot[1], "Europe/Berlin")
    end = resolve_local_datetime(slot[2], "Europe/Berlin")

    assert slot[2] == datetime(2027, 10, 31, 3, 30)
    assert (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)) == timedelta(minutes=180)


def test_spring_candidate_duration_uses_elapsed_time():
    from scheduling.core import find_candidate_slots
    from utils.datetime_utils import resolve_local_datetime

    preferences = {
        "work_start": "01:00",
        "work_end": "05:00",
        "sleep_start": "20:00",
        "sleep_end": "21:00",
        "round_to_minutes": 15,
    }
    task = {
        "duration": 60,
        "priority": "medium",
        "category": "Work",
        "preferred_time": {"enabled": False},
    }
    candidates = find_candidate_slots(
        task,
        [],
        preferences,
        datetime(2027, 3, 28, 1, 30),
        datetime(2027, 3, 28, 4),
        datetime(2027, 3, 28, 1),
    )
    slot = next(
        candidate for candidate in candidates
        if candidate[1] == datetime(2027, 3, 28, 1, 30)
    )
    start = resolve_local_datetime(slot[1], "Europe/Berlin")
    end = resolve_local_datetime(slot[2], "Europe/Berlin")

    assert slot[2] == datetime(2027, 3, 28, 3, 30)
    assert (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)) == timedelta(minutes=60)


def test_candidate_scoring_uses_elapsed_deadline_slack_across_spring_gap():
    from scheduling.core import score_candidate

    preferences = {
        "work_start": "01:00",
        "work_end": "07:00",
        "sleep_start": "20:00",
        "sleep_end": "21:00",
        "round_to_minutes": 15,
    }
    task = {
        "duration": 60,
        "priority": "medium",
        "category": "Work",
        "preferred_time": {"enabled": False},
    }
    start = datetime(2027, 3, 28, 1, 30)
    end = datetime(2027, 3, 28, 3, 30)

    near_score = score_candidate(
        task, start, end, [], preferences, datetime(2027, 3, 28, 5, 45)
    )
    distant_score = score_candidate(
        task, start, end, [], preferences, datetime(2027, 3, 28, 6, 45)
    )

    assert near_score - distant_score == 40


def test_impossible_nonexistent_spring_window_returns_no_candidates():
    from scheduling.core import find_candidate_slots

    preferences = {
        "work_start": "01:00",
        "work_end": "05:00",
        "sleep_start": "20:00",
        "sleep_end": "21:00",
        "round_to_minutes": 15,
    }
    task = {"duration": 15, "priority": "medium", "category": "Work"}

    assert find_candidate_slots(
        task,
        [],
        preferences,
        datetime(2027, 3, 28, 2, 15),
        datetime(2027, 3, 28, 2, 45),
        datetime(2027, 3, 28, 1),
    ) == []


def test_nonexistent_earliest_start_is_rejected_by_generation_and_preview(monkeypatch):
    import planning_engine
    from scheduling.core import find_candidate_slots

    preferences = {
        "work_start": "01:00",
        "work_end": "05:00",
        "sleep_start": "20:00",
        "sleep_end": "21:00",
        "round_to_minutes": 15,
    }
    task = {
        "duration": 30,
        "priority": "high",
        "category": "Work",
        "start": "2027-03-28T04:00:00",
        "end": "2027-03-28T04:30:00",
        "earliest_start": "2027-03-28T02:30:00",
        "deadline": "2027-03-28T04:30:00",
    }

    assert find_candidate_slots(
        task,
        [],
        preferences,
        task["earliest_start"],
        task["deadline"],
        datetime(2027, 3, 28, 1),
    ) == []

    db.update_user_preferences({
        **db.get_user_preferences(),
        **preferences,
    })
    event = db.create_event({
        "title": "Nonexistent earliest task",
        "type": "floating",
        "category": "Work",
        "priority": "high",
        "start": task["start"],
        "end": task["end"],
        "duration": task["duration"],
        "earliest_start": task["earliest_start"],
        "deadline": task["deadline"],
        "preferred_time": {"enabled": False},
    })
    monkeypatch.setattr(
        planning_engine, "schedule_now",
        lambda **kwargs: datetime(2027, 3, 28, 1),
    )

    preview = _preview(app.test_client())

    assert preview["moves"] == []
    assert preview["infeasible"] == [{
        "id": event["id"],
        "title": event["title"],
        "reason": "No available work-time slot before its deadline",
    }]
    with db.get_connection() as connection:
        events, current_preferences = planning_engine._read_schedule(connection)
    proposed = {
        "id": event["id"],
        "old_start": event["start"],
        "old_end": event["end"],
        "new_start": "2027-03-28T03:00:00",
        "new_end": "2027-03-28T03:30:00",
    }

    updates, rejected = planning_engine._validate_moves(
        events, current_preferences, [proposed], datetime(2027, 3, 28, 1)
    )

    assert updates is None
    assert rejected == [event["id"]]


def test_nonexistent_earliest_start_is_rejected_on_create_and_update():
    client = app.test_client()
    invalid_earliest = "2027-03-28T02:30:00"
    payload = {
        "title": "Invalid earliest task",
        "type": "floating",
        "category": "Work",
        "priority": "high",
        "duration": 30,
        "earliest_start": invalid_earliest,
        "deadline": "2027-03-28T04:30:00",
    }

    created = client.post("/events", json=payload)

    assert created.status_code == 400
    assert "Nonexistent local time" in created.get_json()["error"]
    assert db.get_all_events() == []

    existing = db.create_event({
        **payload,
        "earliest_start": "2027-03-28T01:30:00",
        "start": "2027-03-28T03:00:00",
        "end": "2027-03-28T03:30:00",
    })
    updated = client.put(
        f"/events/{existing['id']}",
        json={"earliest_start": invalid_earliest},
    )

    assert updated.status_code == 400
    assert updated.get_json()["error"] == "Invalid earliest start"
    assert db.get_event_by_id(existing["id"])["earliest_start"] == "2027-03-28T01:30:00"


def test_schedule_now_can_preserve_repeated_hour_instant(monkeypatch):
    import utils.datetime_utils as datetime_utils

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 10, 31, 1, 30, tzinfo=timezone.utc)

    monkeypatch.setattr(datetime_utils, "datetime", FixedDateTime)

    now = datetime_utils.schedule_now(preserve_instant=True)

    assert now.isoformat() == "2027-10-31T02:30:00+01:00"
    assert now.fold == 1


def test_preview_apply_preserves_actual_now_in_repeated_hour(monkeypatch):
    import planning_engine
    from utils.datetime_utils import resolve_local_datetime

    preferences = db.get_user_preferences()
    preferences.update({
        "work_start": "01:00",
        "work_end": "05:00",
        "sleep_start": "20:00",
        "sleep_end": "21:00",
        "round_to_minutes": 15,
    })
    db.update_user_preferences(preferences)
    day = datetime(2027, 10, 31)
    _add_anchor(day, start_hour=4, duration_minutes=30, locked=True)
    task = db.create_event({
        "title": "Repeated-hour apply task",
        "type": "floating",
        "category": "Work",
        "priority": "high",
        "start": day.replace(hour=5).isoformat(),
        "end": day.replace(hour=5, minute=30).isoformat(),
        "duration": 30,
        "earliest_start": day.replace(hour=1).isoformat(),
        "deadline": day.replace(hour=4, minute=30).isoformat(),
        "preferred_time": {"enabled": False},
    })
    actual_now = resolve_local_datetime(
        "2027-10-31T02:30:00+01:00", "Europe/Berlin"
    )
    monkeypatch.setattr(planning_engine, "schedule_now", lambda **kwargs: actual_now)
    client = app.test_client()

    preview = _preview(client)

    assert len(preview["moves"]) == 1
    assert preview["moves"][0]["new_start"] == "2027-10-31T03:00:00"
    applied = client.post(
        "/planning/apply",
        json={"plan_id": preview["plan_id"], "moves": preview["moves"]},
    )

    assert applied.status_code == 200, applied.get_json()
    updated = db.get_event_by_id(task["id"])
    assert updated["start"] == "2027-10-31T03:00:00"


def test_conflict_and_deadline_comparisons_preserve_offset_aware_instants():
    from scheduling.core import find_candidate_slots, overlaps_events
    from utils.datetime_utils import resolve_local_datetime

    repeated_hour_event = [{
        "start": "2027-10-31T02:00:00+01:00",
        "end": "2027-10-31T02:30:00+01:00",
    }]
    assert not overlaps_events(
        "2027-10-31T02:15:00+02:00",
        "2027-10-31T02:20:00+02:00",
        repeated_hour_event,
    )

    preferences = {
        "work_start": "01:00",
        "work_end": "04:00",
        "sleep_start": "20:00",
        "sleep_end": "21:00",
        "round_to_minutes": 15,
    }
    task = {"duration": 30, "priority": "medium", "category": "Work"}
    candidates = find_candidate_slots(
        task,
        [],
        preferences,
        "2027-10-31T01:00:00+02:00",
        "2027-10-31T02:30:00+02:00",
        "2027-10-31T00:30:00+02:00",
    )

    assert candidates
    deadline_utc = resolve_local_datetime(
        "2027-10-31T02:30:00+02:00", "Europe/Berlin"
    ).astimezone(timezone.utc)
    assert all(
        resolve_local_datetime(candidate[2], "Europe/Berlin").astimezone(timezone.utc)
        <= deadline_utc
        for candidate in candidates
    )


def test_preview_and_apply_agree_across_spring_transition(monkeypatch):
    import planning_engine
    from utils.datetime_utils import resolve_local_datetime

    preferences = db.get_user_preferences()
    preferences.update({
        "work_start": "01:00",
        "work_end": "05:00",
        "sleep_start": "20:00",
        "sleep_end": "21:00",
        "round_to_minutes": 15,
    })
    db.update_user_preferences(preferences)
    day = datetime(2027, 3, 28)
    task = db.create_event({
        "title": "DST transition task",
        "type": "floating",
        "category": "Work",
        "priority": "high",
        "start": day.replace(hour=4).isoformat(),
        "end": day.replace(hour=5).isoformat(),
        "duration": 60,
        "earliest_start": day.replace(hour=1, minute=30).isoformat(),
        "deadline": day.replace(hour=4, minute=30).isoformat(),
        "preferred_time": {"enabled": False},
    })
    monkeypatch.setattr(
        planning_engine, "schedule_now",
        lambda **kwargs: day.replace(hour=0, minute=30),
    )
    client = app.test_client()

    preview = _preview(client)

    assert len(preview["moves"]) == 1
    move = preview["moves"][0]
    assert move["new_start"] == "2027-03-28T01:30:00"
    assert move["new_end"] == "2027-03-28T03:30:00"
    applied = client.post(
        "/planning/apply",
        json={"plan_id": preview["plan_id"], "moves": preview["moves"]},
    )

    assert applied.status_code == 200, applied.get_json()
    updated = db.get_event_by_id(task["id"])
    assert updated["start"] == move["new_start"]
    assert updated["end"] == move["new_end"]
    assert (
        resolve_local_datetime(updated["end"], "Europe/Berlin").astimezone(timezone.utc)
        - resolve_local_datetime(updated["start"], "Europe/Berlin").astimezone(timezone.utc)
    ) == timedelta(minutes=60)


def test_preview_is_not_persisted_if_schedule_changes_during_planning(monkeypatch):
    import planning_engine

    day = _next_workday()
    _move_work_hours_to_noon()
    task = _add_task(day)
    entered_build = Event()
    continue_build = Event()
    result = {}
    original_preview_id = planning_engine._preview_id

    def pause_after_snapshot(*args):
        plan_id = original_preview_id(*args)
        entered_build.set()
        assert continue_build.wait(timeout=5)
        return plan_id

    monkeypatch.setattr(planning_engine, "_preview_id", pause_after_snapshot)

    def create_preview():
        result["plan"] = planning_engine.plan_tasks(
            horizon_days=3, now=day.replace(hour=8)
        )

    worker = Thread(target=copy_context().run, args=(create_preview,))
    worker.start()
    assert entered_build.wait(timeout=5)
    db.update_event(task["id"], {"title": "Changed during preview"})
    continue_build.set()
    worker.join(timeout=5)

    assert not worker.is_alive()
    assert result["plan"]["moves"]
    with db.get_connection() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM planning_previews WHERE plan_id = ?",
            (result["plan"]["plan_id"],),
        ).fetchone()[0] == 0


def test_ordinary_timestamp_is_unambiguous_with_strict_policy():
    from utils.datetime_utils import resolve_local_datetime

    resolved = resolve_local_datetime(
        "2027-03-28T03:30:00", "Europe/Berlin", ambiguous="reject"
    )
    assert resolved.isoformat() == "2027-03-28T03:30:00+02:00"


def test_offset_aware_repeated_hour_preserves_original_instant():
    from utils.datetime_utils import resolve_local_datetime

    first = resolve_local_datetime(
        "2027-10-31T02:30:00+02:00", "Europe/Berlin", ambiguous="reject"
    )
    second = resolve_local_datetime(
        "2027-10-31T02:30:00+01:00", "Europe/Berlin", ambiguous="reject"
    )
    assert first.isoformat() == "2027-10-31T02:30:00+02:00"
    assert second.isoformat() == "2027-10-31T02:30:00+01:00"


def test_initial_placement_has_no_stability_bonus_but_replanning_does():
    from scheduling.core import score_candidate

    preferences = {
        "work_start": "09:00",
        "work_end": "18:00",
        "sleep_start": "23:00",
        "sleep_end": "07:00",
        "round_to_minutes": 15,
    }
    deadline = datetime(2027, 3, 29, 18)
    start = datetime(2027, 3, 29, 9)
    end = datetime(2027, 3, 29, 10)
    new_task = {
        "duration": 60,
        "priority": "medium",
        "category": "Work",
        "preferred_time": {"enabled": False},
    }
    existing_task = {**new_task, "_existing_start": start.isoformat()}

    new_score = score_candidate(new_task, start, end, [], preferences, deadline)
    existing_score = score_candidate(existing_task, start, end, [], preferences, deadline)
    assert existing_score > new_score
    assert existing_score - new_score >= 500


def test_daily_load_counts_midnight_overlap_only_on_its_day():
    from scheduling.core import daily_load

    day = datetime(2027, 3, 28).date()
    events = [{
        "start": "2027-03-28T23:30:00",
        "end": "2027-03-29T01:30:00",
    }]
    assert daily_load(events, day) == 30
    assert daily_load(events, day + timedelta(days=1)) == 90


def test_daily_load_uses_actual_duration_on_dst_transition_days():
    from scheduling.core import daily_load

    spring_events = [{
        "start": "2027-03-28T00:30:00",
        "end": "2027-03-28T04:30:00",
    }]
    autumn_events = [{
        "start": "2027-10-31T00:30:00",
        "end": "2027-10-31T04:30:00",
    }]

    assert daily_load(spring_events, datetime(2027, 3, 28).date()) == 180
    assert daily_load(autumn_events, datetime(2027, 10, 31).date()) == 300
