from datetime import datetime, timedelta

import planning_engine
from scheduling.floating_handler import handle_floating_event


class MockDatabase:
    def __init__(self, events):
        self.events = events

    def get_all_events(self):
        return self.events

    def get_user_preferences(self):
        return {
            "sleep_start": "23:00",
            "sleep_end": "07:00",
            "work_start": "09:00",
            "work_end": "18:00",
            "round_to_minutes": 15,
        }


def test_planning_prefers_free_work_time(monkeypatch):
    now = datetime.now().replace(second=0, microsecond=0)
    anchor_start = now.replace(hour=10, minute=0)
    deadline = (now + timedelta(days=2)).replace(hour=17, minute=0)
    task = {
        "id": 2,
        "title": "Write proposal",
        "type": "floating",
        "category": "Work",
        "priority": "high",
        "start": (now + timedelta(hours=1)).isoformat(),
        "end": (now + timedelta(hours=2)).isoformat(),
        "earliest_start": now.isoformat(),
        "deadline": deadline.isoformat(),
        "duration": 60,
        "preferred_time": {"enabled": False},
    }
    anchor = {
        "id": 1,
        "title": "Meeting",
        "type": "event",
        "category": "Meeting",
        "priority": "high",
        "start": anchor_start.isoformat(),
        "end": (anchor_start + timedelta(hours=1)).isoformat(),
    }

    monkeypatch.setattr(planning_engine, "db", MockDatabase([anchor, task]))
    result = planning_engine.plan_tasks(7)

    assert result["task_count"] == 1
    assert result["infeasible"] == []
    if result["moves"]:
        move = result["moves"][0]
        move_start = datetime.fromisoformat(move["new_start"])
        move_end = datetime.fromisoformat(move["new_end"])
        assert move_end - move_start == timedelta(hours=1)
        assert not (move_start < anchor_start + timedelta(hours=1) and move_end > anchor_start)


def test_planning_reports_infeasible_when_deadline_is_full(monkeypatch):
    now = datetime.now().replace(second=0, microsecond=0)
    workday_start = (now + timedelta(days=1)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    deadline = workday_start.replace(hour=18)

    anchors = []
    current = workday_start
    while current + timedelta(minutes=30) <= deadline:
        anchors.append({
            "id": len(anchors) + 1,
            "title": "Blocked",
            "type": "event",
            "category": "Meeting",
            "priority": "high",
            "start": current.isoformat(),
            "end": (current + timedelta(minutes=30)).isoformat(),
        })
        current += timedelta(minutes=30)

    task = {
        "id": 100,
        "title": "Impossible task",
        "type": "floating",
        "category": "Work",
        "priority": "high",
        "start": workday_start.isoformat(),
        "end": (workday_start + timedelta(hours=2)).isoformat(),
        "earliest_start": workday_start.isoformat(),
        "deadline": deadline.isoformat(),
        "duration": 120,
        "preferred_time": {"enabled": False},
    }

    monkeypatch.setattr(planning_engine, "db", MockDatabase(anchors + [task]))
    result = planning_engine.plan_tasks(7)

    assert result["task_count"] == 1
    assert result["infeasible"]


def test_floating_task_never_moves_outside_work_hours(monkeypatch):
    now = datetime.now().replace(second=0, microsecond=0)
    earliest = now.replace(hour=19, minute=0)
    if earliest <= now:
        earliest += timedelta(days=1)
    deadline = earliest.replace(hour=18, minute=0) + timedelta(days=2)

    class FloatingDatabase:
        def get_user_preferences(self):
            return {
                "sleep_start": "23:00",
                "sleep_end": "07:00",
                "work_start": "09:00",
                "work_end": "18:00",
                "round_to_minutes": 15,
            }

        def check_conflicts(self, start, end):
            return False

        def get_all_events(self):
            return []

        def create_event(self, event):
            self.created = event
            return event

    mock_db = FloatingDatabase()
    monkeypatch.setattr("scheduling.floating_handler.db", mock_db)

    data = {
        "title": "Evening-safe task",
        "priority": "medium",
        "duration": "60",
        "earliest_start": earliest.isoformat(),
        "deadline": deadline.isoformat(),
        "preferred_time": {"enabled": False},
    }
    new_event = {"title": "Evening-safe task", "category": "Work", "type": "floating"}

    assert handle_floating_event(data, new_event)
    start = datetime.fromisoformat(new_event["start"])
    end = datetime.fromisoformat(new_event["end"])
    assert start.time() >= datetime.strptime("09:00", "%H:%M").time()
    assert end.time() <= datetime.strptime("18:00", "%H:%M").time()


def test_locked_anchor_blocks_candidate_slot(monkeypatch):
    now = datetime.now().replace(second=0, microsecond=0)
    if now.hour >= 17:
        now += timedelta(days=1)
    locked_start = now.replace(hour=10, minute=0)
    deadline = (now + timedelta(days=1)).replace(hour=17, minute=0)
    anchor = {
        "id": 1,
        "title": "Locked meeting",
        "type": "event",
        "category": "Meeting",
        "priority": "high",
        "locked": True,
        "start": locked_start.isoformat(),
        "end": (locked_start + timedelta(hours=2)).isoformat(),
    }
    task = {
        "id": 2,
        "title": "Competing task",
        "type": "floating",
        "category": "Work",
        "priority": "high",
        "locked": False,
        "start": (now + timedelta(hours=1)).isoformat(),
        "end": (now + timedelta(hours=2)).isoformat(),
        "earliest_start": now.isoformat(),
        "deadline": deadline.isoformat(),
        "duration": 90,
        "preferred_time": {"enabled": False},
    }

    monkeypatch.setattr(planning_engine, "db", MockDatabase([anchor, task]))
    result = planning_engine.plan_tasks(2)

    if result["moves"]:
        move = result["moves"][0]
        move_start = datetime.fromisoformat(move["new_start"])
        move_end = datetime.fromisoformat(move["new_end"])
        assert move_end <= locked_start or move_start >= locked_start + timedelta(hours=2)


def test_existing_slot_is_stable(monkeypatch):
    now = datetime.now().replace(second=0, microsecond=0)
    start_day = now
    if now.hour >= 10:
        start_day = now + timedelta(days=1)
    start = start_day.replace(hour=10, minute=0)
    deadline = (now + timedelta(days=1)).replace(hour=18, minute=0)
    task = {
        "id": 3,
        "title": "Stable task",
        "type": "floating",
        "category": "Work",
        "priority": "medium",
        "locked": False,
        "start": start.isoformat(),
        "end": (start + timedelta(hours=1)).isoformat(),
        "earliest_start": now.isoformat(),
        "deadline": deadline.isoformat(),
        "duration": 60,
        "preferred_time": {"enabled": False},
    }

    monkeypatch.setattr(planning_engine, "db", MockDatabase([task]))
    result = planning_engine.plan_tasks(2)

    assert result["moves"] == []


def test_priority_changes_task_order(monkeypatch):
    now = datetime.now().replace(second=0, microsecond=0)
    if now.hour >= 15:
        now += timedelta(days=1)
    low = {
        "id": 4,
        "title": "Low task",
        "type": "floating",
        "category": "Work",
        "priority": "low",
        "start": now.isoformat(),
        "end": (now + timedelta(hours=1)).isoformat(),
        "earliest_start": now.isoformat(),
        "deadline": (now + timedelta(hours=20)).isoformat(),
        "duration": 60,
        "preferred_time": {"enabled": False},
    }
    high = {
        "id": 5,
        "title": "High task",
        "type": "floating",
        "category": "Work",
        "priority": "high",
        "start": now.isoformat(),
        "end": (now + timedelta(hours=1)).isoformat(),
        "earliest_start": now.isoformat(),
        "deadline": (now + timedelta(hours=30)).isoformat(),
        "duration": 60,
        "preferred_time": {"enabled": False},
    }

    monkeypatch.setattr(planning_engine, "db", MockDatabase([low, high]))
    seen = []
    original = planning_engine._candidate_slots

    def capture(task, anchor_events, preferences, horizon_end):
        seen.append(task["id"])
        return original(task, anchor_events, preferences, horizon_end)

    monkeypatch.setattr(planning_engine, "_candidate_slots", capture)
    planning_engine.plan_tasks(2)

    assert seen == [5, 4]
