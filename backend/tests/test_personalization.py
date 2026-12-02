from datetime import datetime, timedelta
from math import exp, log
from random import Random
from statistics import mean

import pytest

from app import app
from personalization import derive_profile, duration_factor, temporal_estimate, utc_stamp


@pytest.fixture
def learning_calendar(monkeypatch):
    clock = [datetime(2027, 1, 11, 8)]
    for module in ("task_service", "planning_engine", "routes.personalization_routes"):
        monkeypatch.setattr(f"{module}.schedule_now", lambda **_: clock[0])
    client = app.test_client()
    assert client.put("/preferences", json={"availability": [[["09:00", "17:00"]]] * 7}).status_code == 200
    return client, clock


def create_task(client, **fields):
    response = client.post("/tasks", json={"title": "Work item", "duration": 60, "category": "Work", **fields})
    assert response.status_code == 201
    return f"/tasks/{response.get_json()['id']}"


def test_duration_uses_only_explicit_completion_and_undo_restores_the_original_evidence(learning_calendar):
    client, clock = learning_calendar
    target = create_task(client)
    assert "recommended_duration" not in client.get(target).get_json()
    assert client.put("/personalization", json={"enabled": True}).status_code == 200

    def complete(actual):
        clock[0] += timedelta(days=1)
        url = create_task(client)
        assert client.post(f"{url}/complete", json={"actual_duration": actual}).status_code == 200
        return url

    complete(None)
    complete(96)
    complete(102)
    assert "recommended_duration" not in client.get(target).get_json()
    last = complete(99)
    suggested = client.get(target).get_json()["recommended_duration"]
    assert 60 < suggested < 99
    assert client.get("/personalization").get_json()["duration_reports"] == 3
    assert client.put(f"{last}/actual-effort", json={"actual_duration": 60}).status_code == 200
    assert client.get(target).get_json()["recommended_duration"] < suggested
    assert client.post("/undo").status_code == 200
    assert client.get(target).get_json()["recommended_duration"] == suggested
    assert client.put(target, json={"duration": suggested}).status_code == 200
    adopted = client.get(target).get_json()
    assert adopted["duration"] == suggested and adopted["original_duration"] == 60
    assert "recommended_duration" not in adopted
    assert client.post(f"{last}/reopen").status_code == 200
    assert client.get("/personalization").get_json()["duration_reports"] == 2
    assert client.post("/undo").status_code == 200
    assert client.get("/personalization").get_json()["duration_reports"] == 3
    assert client.put("/personalization", json={"reset": True}).get_json()["duration_reports"] == 0
    assert client.get(last).get_json()["actual_duration"] == 99
    complete(120)
    assert client.get("/personalization").get_json()["duration_reports"] == 1


def test_only_real_manual_choices_learn_and_personalization_cannot_override_constraints(learning_calendar):
    client, clock = learning_calendar
    client.put("/personalization", json={"enabled": True})

    def move_work(*, unavailable=False):
        clock[0] += timedelta(days=1)
        day = clock[0].date().isoformat()
        url = create_task(client)
        block = client.post(f"{url}/schedule", json={"start": f"{day}T10:00"}).get_json()["allocations"][0]
        if unavailable:
            availability = [[["12:00", "17:00"]]] * 7
            assert client.put("/preferences", json={"availability": availability}).status_code == 200
        response = client.put(f"/events/{block['id']}", json={"start": f"{day}T14:00", "end": f"{day}T15:00"})
        assert response.status_code == 200
        return url

    move_work(unavailable=True)
    assert client.get("/personalization").get_json()["time_choices"] == 0
    assert client.put("/preferences", json={"availability": [[["09:00", "17:00"]]] * 7}).status_code == 200
    for _ in range(2):
        move_work()
    assert client.get("/personalization").get_json()["preferred_periods"] == {}
    last = move_work()
    assert client.get("/personalization").get_json()["preferred_periods"]["Work"]["period"] == "afternoon"
    assert client.post("/undo").status_code == 200
    assert client.get("/personalization").get_json()["time_choices"] == 2
    day = clock[0].date().isoformat()
    block = client.get(last).get_json()["allocations"][0]
    assert client.put(f"/events/{block['id']}", json={"start": f"{day}T14:00", "end": f"{day}T15:00"}).status_code == 200

    tomorrow = (clock[0] + timedelta(days=1)).date().isoformat()
    target = create_task(client, earliest_start=f"{tomorrow}T09:00", deadline=f"{tomorrow}T17:00")
    explicit = create_task(client, earliest_start=f"{tomorrow}T09:00", deadline=f"{tomorrow}T17:00",
                           preferred_time={"enabled": True, "start": "09:00", "end": "10:00"})
    limited = create_task(client, earliest_start=f"{tomorrow}T09:00", deadline=f"{tomorrow}T12:00")

    def placement(preview, path):
        return next(block for block in preview["new_allocations"] if str(block["task_id"]) == path.split("/")[-1])

    preview = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    assert placement(preview, target)["code"] == "learned_time"
    assert placement(preview, target)["new_start"][11:16] == "12:00"
    assert placement(preview, explicit)["new_start"][11:16] == "09:00"
    assert placement(preview, limited)["new_start"][11:16] < "12:00"
    assert client.put("/personalization", json={"enabled": False}).get_json()["preferred_periods"] == {}
    payload = {field: preview[field] for field in ("plan_id", "moves", "new_allocations")}
    assert client.post("/planning/apply", json=payload).status_code == 409
    baseline = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    assert placement(baseline, target)["new_start"][11:16] < "12:00"
    assert client.put("/personalization", json={"enabled": True}).get_json()["time_choices"] == 3
    preview = client.post("/planning/preview", json={"horizon_days": 2}).get_json()
    payload = {field: preview[field] for field in ("plan_id", "moves", "new_allocations")}
    assert client.post("/planning/apply", json=payload).status_code == 200
    assert client.get("/personalization").get_json()["time_choices"] == 3
    assert client.post("/undo").status_code == 200
    assert client.get("/personalization").get_json()["time_choices"] == 3


def test_multi_month_duration_predictions_use_only_prior_observations():
    scenarios = {
        "stable": lambda day: 95,
        "sustained shift": lambda day: 95 if day < 90 else 72,
        "temporary shift": lambda day: 125 if 90 <= day < 97 else 90,
        "drift": lambda day: 70 + day / 4,
    }
    for name, actual_for_day in scenarios.items():
        absolute_errors = [[], [], [], []]
        for seed in range(5):
            random = Random(seed)
            history = []
            single = 60.0
            for day in range(0, 180, 2):
                typical = actual_for_day(day)
                actual = max(1, round(typical + random.gauss(0, 7)))
                recent = [(day - experienced, 60, minutes) for experienced, minutes in history]
                factor, support = duration_factor(recent)
                adaptive = 60 * exp(factor) if len(history) >= 3 and support >= 2 else 60
                previous, _ = temporal_estimate([(age, max(-log(2), min(log(2), log(minutes / estimate))))
                                                 for age, estimate, minutes in recent], (7, 60))
                previous = 60 * exp(previous) if len(history) >= 3 and support >= 2 else 60
                for errors, prediction in zip(absolute_errors, (60, single, previous, adaptive)):
                    errors.append(abs(prediction - typical))
                if day in {64, 130}:
                    actual *= 5
                history.append((day, actual))
                single = 0.15 * actual + 0.85 * single
        baseline_mae, single_mae, previous_mae, adaptive_mae = map(mean, absolute_errors)
        print(f"{name}: static {baseline_mae:.1f}, single EWMA {single_mae:.1f}, "
              f"two scales {previous_mae:.1f}, adaptive {adaptive_mae:.1f} minutes MAE against scenario centers")
        assert adaptive_mae < baseline_mae
        assert adaptive_mae < single_mae
        assert adaptive_mae < previous_mae


@pytest.mark.parametrize("preferred_day", [2, 4])
def test_distinct_manual_weekday_choices_produce_different_valid_plans(learning_calendar, preferred_day):
    client, clock = learning_calendar
    client.put("/personalization", json={"enabled": True})
    anchor = clock[0]
    for weeks in (3, 2, 1):
        clock[0] = anchor - timedelta(weeks=weeks)
        url = create_task(client)
        start = clock[0].replace(hour=10)
        block = client.post(f"{url}/schedule", json={"start": start.isoformat()}).get_json()["allocations"][0]
        selected = start + timedelta(days=preferred_day)
        result = client.put(f"/events/{block['id']}", json={"start": selected.isoformat(),
                                                           "end": (selected + timedelta(hours=1)).isoformat()})
        assert result.status_code == 200
        assert client.post(f"{url}/complete").status_code == 200
    clock[0] = anchor
    profile = client.get("/personalization").get_json()
    assert profile["preferred_weekdays"]["Work"] == {"weekday": preferred_day, "count": 3}
    assert profile["preferred_periods"] == {}
    url = create_task(client, deadline=(anchor + timedelta(days=4, hours=9)).isoformat())
    preview = client.post("/planning/preview", json={"horizon_days": 5}).get_json()
    block, = preview["new_allocations"]
    assert block["task_id"] == int(url.rsplit("/", 1)[1])
    assert datetime.fromisoformat(block["new_start"]).weekday() == preferred_day
    assert block["code"] == "learned_time"
    payload = {field: preview[field] for field in ("plan_id", "moves", "new_allocations")}
    assert client.post("/planning/apply", json=payload).status_code == 200
    assert client.get("/personalization").get_json()["time_choices"] == 3


def test_empty_sparse_conflicting_and_inactive_histories_use_defaults():
    now = datetime(2027, 1, 11, 12)
    settings = {"enabled": True}
    facts = [(index, "Work", 60, 110, utc_stamp(now - timedelta(days=index))) for index in range(1, 5)]
    empty = derive_profile((settings, [], [], [], ""), now)
    assert empty["duration"] == {} and empty["preferred_weekdays"] == {}
    assert derive_profile((settings, facts[:2], [], [], ""), now)["duration"] == {}
    choices = [(index, '{"dimension":"weekday","chosen":%d,"other":%d,"category":"Work","at":"%s"}' %
                (index % 2, 1 - index % 2, utc_stamp(now - timedelta(days=index)))) for index in range(6)]
    assert derive_profile((settings, facts, choices, [], ""), now)["preferred_weekdays"] == {}
    assert derive_profile((settings, facts, choices, [], ""), now + timedelta(days=400))["duration"] == {}


def test_typical_block_suggestion_requires_manual_sizing_and_explicit_report(learning_calendar):
    client, clock = learning_calendar
    client.put("/personalization", json={"enabled": True})
    automatic = create_task(client, max_blocks=2)
    preview = client.post("/planning/preview").get_json()
    assert client.post("/planning/apply", json={field: preview[field] for field in
                                              ("plan_id", "moves", "new_allocations")}).status_code == 200
    automatic_block, = client.get(automatic).get_json()["allocations"]
    clock[0] = clock[0].replace(hour=11)
    assert client.put(f"{automatic}/allocations/{automatic_block['id']}/report", json={"outcome": "completed", "actual_minutes": 60}).status_code == 200
    assert client.get("/personalization").get_json()["block_reports"] == 0
    target = create_task(client, max_blocks=3)
    for _ in range(3):
        clock[0] = (clock[0] + timedelta(days=1)).replace(hour=8)
        task = create_task(client, max_blocks=3, duration=120)
        result = client.post(f"{task}/schedule", json={"start": clock[0].replace(hour=9).isoformat(), "planned_minutes": 60})
        block = result.get_json()["allocations"][0]
        clock[0] = clock[0].replace(hour=10)
        report = f"{task}/allocations/{block['id']}/report"
        assert client.put(report, json={"outcome": "completed", "actual_minutes": 70}).status_code == 200
    typical = client.get(target).get_json()["recommended_block"]
    assert typical["count"] == 3 and 45 < typical["minutes"] <= 70
    assert client.put(report, json={"actual_minutes": 10}).status_code == 200
    assert client.get(target).get_json()["recommended_block"]["minutes"] < typical["minutes"]
    assert client.post("/undo").status_code == 200
    assert client.get(target).get_json()["recommended_block"] == typical
