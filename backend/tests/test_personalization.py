from datetime import datetime, timedelta
from math import exp, log
from random import Random
from statistics import mean, median

import pytest

from app import app
from personalization import EFFORT_HALF_LIVES, derive_profile, duration_factor, temporal_estimate, utc_stamp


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
        "stable": (range(0, 180, 2), lambda day, category: 1.5),
        "sustained shift": (range(0, 180, 2), lambda day, category: 1.6 if day < 90 else 1.2),
        "temporary shift": (range(0, 180, 2), lambda day, category: 1.9 if 90 <= day < 98 else 1.5),
        "drift": (range(0, 180, 2), lambda day, category: 1.15 + day / 280),
        "sparse with a long break": ((*range(0, 40, 4), *range(400, 460, 7)), lambda day, category: 1.5),
        "uneven categories": (range(0, 180), lambda day, category: 0.9 if category == "Personal" else 1.5),
        "conflicting samples": (range(0, 180), lambda day, category: 1.1 if day % 2 else 1.65),
    }
    models = {
        "original": None, "historical mean": (float("inf"),), "one scale": (14,), "two scales": (7, 60),
        "current": EFFORT_HALF_LIVES,
    }

    def fitted(history, day, category, scales):
        if scales is None:
            return 0

        def summarize(rows, prior=0):
            recent = [(day - date, max(-log(2), min(log(2), log(actual / estimate))))
                      for date, _, estimate, actual in rows]
            _, support = temporal_estimate(recent, (60,))
            if len(rows) >= 3 and len({row[0] for row in rows}) >= 2 and support >= 2:
                if scales == EFFORT_HALF_LIVES:
                    return duration_factor([(day - date, estimate, actual) for date, _, estimate, actual in rows], prior)[0]
                return temporal_estimate(recent, scales, prior)[0]
            return prior

        global_factor = summarize(history)
        return summarize([item for item in history if item[1] == category], global_factor)

    for name, (days, actual_ratio) in scenarios.items():
        metrics = {model: {"center": [], "realized": [], "inliers": [], "change": [], "lag": []} for model in models}
        for seed in (2, 13, 17, 29, 43):
            random = Random(seed)
            history = []
            previous = {}
            consecutive = dict.fromkeys(models, 0)
            caught_up = set()
            for index, day in enumerate(days):
                category = "Personal" if name == "uneven categories" and index % 5 == 0 else "Work"
                estimate = (40, 60, 90)[index % 3] if name == "uneven categories" else 60
                center = estimate * actual_ratio(day, category)
                outlier = day in {64, 130}
                realized = max(1, round(center + random.gauss(0, 7))) * (5 if outlier else 1)
                for model, scales in models.items():
                    factor = fitted(history, day, category, scales)
                    ratio = exp(factor)
                    prediction = estimate * ratio
                    stats = metrics[model]
                    stats["center"].append(abs(prediction - center))
                    stats["realized"].append(abs(prediction - realized))
                    if not outlier:
                        stats["inliers"].append(abs(prediction - realized))
                    key = (model, category)
                    if key in previous:
                        stats["change"].append(abs(ratio - previous[key]) * 60)
                    previous[key] = ratio
                    if name == "sustained shift" and day >= 90 and model not in caught_up:
                        consecutive[model] = consecutive[model] + 1 if abs(ratio - 1.2) <= 0.08 else 0
                        if consecutive[model] == 3:
                            stats["lag"].append(day - 90 - 4)
                            caught_up.add(model)
                history.append((day, category, estimate, realized))
        for model, stats in metrics.items():
            lag = f", lag {median(stats['lag']):g} days ({len(stats['lag'])}/5)" if stats["lag"] else ""
            values = ", ".join(f"{key} {mean(stats[key]):.1f}" for key in ("center", "realized", "inliers", "change"))
            print(f"{name}, {model}: {values}{lag}")
        if name in {"stable", "drift"}:
            assert mean(metrics["current"]["realized"]) < mean(metrics["original"]["realized"])
        if name == "sustained shift":
            assert len(metrics["current"]["lag"]) == 5
            assert median(metrics["current"]["lag"]) < median(metrics["two scales"]["lag"])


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


def test_opt_in_retains_eligible_history_and_excludes_disabled_intervals_and_old_corrections(learning_calendar):
    client, clock = learning_calendar

    def report_session(day, *, edit_estimate=False):
        clock[0] = datetime(2027, 1, day, 8)
        task = create_task(client, max_blocks=2)
        if edit_estimate:
            assert client.put(task, json={"duration": 120}).status_code == 200
        response = client.post(f"{task}/schedule", json={
            "start": clock[0].replace(hour=9).isoformat(), "planned_minutes": 60,
        })
        block, = response.get_json()["allocations"]
        report = f"{task}/allocations/{block['id']}/report"
        clock[0] = clock[0].replace(hour=11)
        assert client.put(report, json={"outcome": "completed", "actual_minutes": 70}).status_code == 200
        assert client.post(f"{task}/complete", json={"actual_duration": 90}).status_code == 200
        return task, report

    disabled_before, old_report = report_session(11)
    assert client.put("/personalization", json={"enabled": True}).get_json()["duration_reports"] == 0
    active, report = report_session(12)
    report_session(13, edit_estimate=True)
    assert client.put("/personalization", json={"enabled": False}).get_json()["block_reports"] == 0
    report_session(14)
    assert client.put(f"{active}/actual-effort", json={"actual_duration": 95}).status_code == 200
    settings = client.put("/personalization", json={"enabled": True}).get_json()
    assert (settings["duration_reports"], settings["block_reports"]) == (1, 2)
    assert client.put(f"{disabled_before}/actual-effort", json={"actual_duration": 99}).status_code == 200
    assert client.put(old_report, json={"actual_minutes": 75}).status_code == 200
    settings = client.get("/personalization").get_json()
    assert (settings["duration_reports"], settings["block_reports"]) == (1, 2)
    assert client.put("/personalization", json={"reset": True}).status_code == 200
    assert client.put(report, json={"actual_minutes": 72}).status_code == 200
    settings = client.get("/personalization").get_json()
    assert (settings["duration_reports"], settings["block_reports"]) == (0, 0)
    assert client.get(active).get_json()["actual_duration"] == 95


def test_explanation_follows_final_placement_when_work_style_changes_learned_time(learning_calendar, monkeypatch):
    client, _ = learning_calendar
    held = create_task(client, title="Morning context")
    assert client.post(f"{held}/schedule", json={"start": "2027-01-11T10:00", "locked": True}).status_code == 200
    create_task(client, title="Follow-up", deadline="2027-01-11T17:00")
    monkeypatch.setattr("planning_engine.derive_profile", lambda *_: {
        "preferred_periods": {"Work": {"period": "afternoon", "count": 5,
                                       "window": {"enabled": True, "start": "12:00", "end": "17:00"}}},
        "preferred_weekdays": {},
    })
    learned, = client.post("/planning/preview", json={"horizon_days": 1}).get_json()["new_allocations"]
    assert learned["code"] == "learned_time" and learned["new_start"].endswith("T12:00:00")
    assert client.put("/preferences", json={"group_context": True}).status_code == 200
    plan = client.post("/planning/preview", json={"horizon_days": 1}).get_json()
    grouped, = plan["new_allocations"]
    assert grouped["new_end"].endswith("T10:00:00")
    assert grouped["code"] == "grouped_context" and "afternoon" not in grouped["reason"]
    assert client.post("/planning/apply", json={field: plan[field] for field in
                       ("plan_id", "moves", "new_allocations")}).status_code == 200
