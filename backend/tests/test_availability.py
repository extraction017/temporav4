from datetime import datetime, timedelta

from app import app
from database import db
from scheduling.capacity import PlanningCapacity


def test_fresh_profile_and_atomic_weekly_edits():
    client = app.test_client()
    initial = client.get("/preferences").get_json()
    assert initial == {
        "availability": [[["09:00", "17:00"]]] * 5 + [[], []],
        "sleep_start": "23:00", "sleep_end": "07:00", "round_to_minutes": 5,
        "daily_work_minutes": None, "transition_minutes": 0, "group_context": False, "balance_workload": False,
    }

    week = [[["14:00", "17:00"], ["09:00", "11:00"]], [], [["10:00", "16:00"]], [], [], [], []]
    saved = client.put("/preferences", json={"availability": week, "round_to_minutes": 15})
    assert saved.status_code == 200
    expected = client.get("/preferences").get_json()
    assert expected["availability"][0] == [["09:00", "11:00"], ["14:00", "17:00"]]
    assert expected["availability"][1:3] == [[], [["10:00", "16:00"]]]
    for invalid in (
        [[["09:00", "12:00"], ["11:30", "13:00"]]] + week[1:],
        [[["17:00", "09:00"]]] + week[1:],
        [[["25:00", "26:00"]]] + week[1:],
    ):
        assert client.put("/preferences", json={"availability": invalid, "sleep_start": "21:00"}).status_code == 400
    assert client.put("/preferences", json={"work_start": "08:00"}).status_code == 400
    assert client.get("/preferences").get_json() == expected


def test_capacity_and_task_placement_share_split_windows(monkeypatch):
    now = datetime(2027, 1, 11, 8)
    monkeypatch.setattr("planning_engine.schedule_now", lambda **_: now)
    monkeypatch.setattr("task_service.schedule_now", lambda **_: now)
    db.update_user_preferences({
        "availability": [[["09:00", "11:00"], ["14:00", "16:00"]], [], [["10:00", "11:00"]], [], [], [], []],
    })
    with db.get_connection() as conn:
        # Imported commitments may overlap one another and protected work.
        conn.executemany(
            "INSERT INTO events (title, type, priority, locked, start_time, end_time) "
            "VALUES ('Occupied', ?, 'medium', ?, ?, ?)",
            [
                ("event", 0, "2027-01-11T09:30", "2027-01-11T10:15"),
                ("recurring_instance", 0, "2027-01-11T10:00", "2027-01-11T10:30"),
                ("floating", 1, "2027-01-11T10:15", "2027-01-11T10:45"),
            ],
        )
    client = app.test_client()
    task = client.post("/tasks", json={
        "title": "Uninterrupted review", "duration": 120, "deadline": "2027-01-12T16:00",
    }).get_json()
    for start in ("2027-01-11T10:45", "2027-01-12T09:00"):
        assert client.post(f"/tasks/{task['id']}/schedule", json={"start": start}).status_code == 400
    preview = client.post("/planning/preview", json={"horizon_days": 7}).get_json()
    assert preview["new_allocations"][0]["new_start"] == "2027-01-11T14:00:00"
    capacity = preview["capacity"]
    assert capacity["configured_minutes"] == 300
    assert capacity["commitment_minutes"] == 60
    assert capacity["protected_minutes"] == 15
    assert capacity["free_minutes"] == 225
    assert capacity["fragmented_minutes"] == 105
    assert capacity["days"][1]["free_minutes"] == 0
    assert capacity["weeks"][0]["longest_free_minutes"] == 120


def test_capacity_counts_elapsed_minutes_in_split_windows_across_dst():
    preferences = {
        "availability": [[], [], [], [], [], [], [["01:30", "02:30"], ["02:45", "03:30"]]],
        "sleep_start": "20:00", "sleep_end": "21:00",
    }
    for date, expected in ((datetime(2027, 3, 28), 60), (datetime(2027, 10, 31), 150)):
        capacity = PlanningCapacity(preferences, [], date, date.replace(hour=6)).summarize([], timedelta())
        assert capacity["configured_minutes"] == expected


def test_initialization_adds_the_new_profile_alongside_existing_calendar_data():
    with db.get_connection() as conn:
        conn.execute("PRAGMA user_version = 0")
        conn.execute("DROP TABLE scheduling_preferences")
        conn.execute("CREATE TABLE user_preferences (work_start TEXT, work_end TEXT)")
        conn.execute("INSERT INTO user_preferences VALUES ('03:00', '04:00')")
        conn.execute("INSERT INTO tasks (title, duration) VALUES ('Existing task', 60)")
        conn.execute(
            "INSERT INTO events (title, type, priority, start_time, end_time) "
            "VALUES ('Existing event', 'event', 'medium', '2027-01-11T08:00', '2027-01-11T09:00')"
        )
    db.init_db()
    db.init_db()
    client = app.test_client()
    assert client.get("/preferences").get_json()["availability"][0] == [["09:00", "17:00"]]
    assert [task["title"] for task in client.get("/tasks").get_json()] == ["Existing task"]
    assert [event["title"] for event in client.get("/events").get_json()] == ["Existing event"]
    assert client.get("/backup").status_code == 200
