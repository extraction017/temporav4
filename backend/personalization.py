import hashlib
import json
from collections import defaultdict
from datetime import datetime
from math import exp, log

from utils.datetime_utils import get_schedule_timezone, local_datetime_to_utc


DAY = 86400
MIN_EVIDENCE = 2.0
PRIOR_SUPPORT = 4
EFFORT_HALF_LIVES = (3, 7, 30, 60)
CHOICE_HALF_LIVES = (14, 30, 90)
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
PERIODS = {
    "morning": ("00:00", "12:00"),
    "afternoon": ("12:00", "17:00"),
    "evening": ("17:00", "00:00"),
}


def period_of(local):
    return "morning" if local.hour < 12 else ("afternoon" if local.hour < 17 else "evening")


def time_comparison(previous, selected):
    old_period, new_period = period_of(previous), period_of(selected)
    if previous.date() == selected.date() and old_period != new_period:
        return {"dimension": "period", "chosen": new_period, "other": old_period}
    if previous.isocalendar()[:2] == selected.isocalendar()[:2] and previous.weekday() != selected.weekday() and old_period == new_period:
        return {"dimension": "weekday", "chosen": selected.weekday(), "other": previous.weekday()}
    return None


def read_observations(conn):
    settings = dict(conn.execute("SELECT enabled, reset_at FROM personalization WHERE id = 1").fetchone())
    settings["enabled"] = bool(settings["enabled"])
    duration, choices, blocks = [], [], []
    if settings["enabled"]:
        boundary = settings["reset_at"] or ""
        duration = [tuple(row) for row in conn.execute(
            """SELECT t.id, json_extract(h.snapshot, '$.category'), t.original_duration, t.actual_duration, t.completed_at
               FROM tasks t JOIN task_history h ON h.id = (
                   SELECT id FROM task_history WHERE task_id = t.id AND operation = 'complete' AND undone_at IS NULL
                     AND json_extract(snapshot, '$.effort_learning_at') = t.completed_at ORDER BY id DESC LIMIT 1
               )
               WHERE t.status = 'completed' AND t.actual_duration IS NOT NULL AND t.original_duration IS NOT NULL
                 AND t.completed_at > ? AND t.actual_duration >= COALESCE((
                     SELECT SUM(e.work_actual_minutes) FROM events e WHERE e.task_id = t.id
                 ), 0) + COALESCE((
                     SELECT SUM(json_extract(snapshot, '$.unplanned_effort.minutes'))
                     FROM task_history WHERE task_id = t.id AND undone_at IS NULL
                       AND json_extract(snapshot, '$.unplanned_effort') IS NOT NULL
                 ), 0)
               ORDER BY t.completed_at, t.id""",
            (boundary,),
        )]
        choices = [tuple(row) for row in conn.execute(
            """WITH latest AS (
                   SELECT task_id, json_extract(snapshot, '$.time_choice') AS choice,
                          ROW_NUMBER() OVER (
                              PARTITION BY task_id, COALESCE(json_extract(snapshot, '$.time_choice.dimension'), 'period')
                              ORDER BY task_history.id DESC
                          ) AS position
                   FROM task_history JOIN tasks ON tasks.id = task_history.task_id
                   WHERE undone_at IS NULL AND json_extract(snapshot, '$.time_choice.at') > ?
               )
               SELECT task_id, choice FROM latest WHERE position = 1 ORDER BY task_id, choice""",
            (boundary,),
        )]
        blocks = [tuple(row) for row in conn.execute(
            """WITH reports AS (
                   SELECT tasks.id, json_extract(report.snapshot, '$.category') AS category, events.work_actual_minutes,
                          json_extract(report.snapshot, '$.block_learning_at') AS observed,
                          ROW_NUMBER() OVER (PARTITION BY tasks.id ORDER BY report.id DESC) AS position
                   FROM task_history AS report
                   JOIN events ON events.id = json_extract(report.snapshot, '$.event_id') AND events.task_id = report.task_id
                   JOIN tasks ON tasks.id = report.task_id
                   WHERE report.undone_at IS NULL AND json_extract(report.snapshot, '$.block_learning_at') > ?
                     AND events.work_outcome = 'completed' AND events.work_actual_minutes IS NOT NULL
                     AND EXISTS (
                         SELECT 1 FROM task_history AS allocation WHERE allocation.task_id = tasks.id
                           AND allocation.operation = 'schedule' AND allocation.undone_at IS NULL
                           AND json_extract(allocation.snapshot, '$.manual_split') = 1
                           AND json_extract(allocation.snapshot, '$.event_id') = events.id
                     )
               )
               SELECT id, category, work_actual_minutes, observed FROM reports WHERE position = 1 ORDER BY id""",
            (boundary,),
        )]
    facts = (settings, duration, choices, blocks)
    revision = hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()
    return (*facts, revision)


def _weighted(samples, half_life):
    weight = value = 0.0
    for age, observation in samples:
        influence = 2 ** (-age / half_life)
        weight += influence
        value += influence * observation
    return value / weight if weight else 0.0, weight


def temporal_estimate(samples, half_lives, prior=0.0):
    stable, stable_mass = _weighted(samples, half_lives[-1])
    estimate = (stable * stable_mass + prior * PRIOR_SUPPORT) / (stable_mass + PRIOR_SUPPORT)
    for half_life in reversed(half_lives[:-1]):
        recent, mass = _weighted(samples, half_life)
        estimate += mass / (mass + PRIOR_SUPPORT) * (recent - estimate)
    return estimate, stable_mass


def duration_factor(samples, prior=0.0):
    values = [(age, max(-log(2), min(log(2), log(actual / estimate))))
              for age, estimate, actual in samples]
    return temporal_estimate(values, EFFORT_HALF_LIVES, prior)


def derive_profile(observations, now):
    settings, duration, choices, blocks, _ = observations
    profile = {"enabled": settings["enabled"], "duration": {}, "preferred_periods": {}, "preferred_weekdays": {},
               "typical_blocks": {}, "duration_reports": 0, "time_choices": 0, "block_reports": 0}
    if not settings["enabled"]:
        return profile

    now = local_datetime_to_utc(now)
    zone = get_schedule_timezone()

    valid_duration = []
    for _, category, estimate, actual, stamp in duration:
        when = datetime.fromisoformat(stamp)
        age = (now - when).total_seconds() / DAY
        if age >= 0:
            valid_duration.append((category, age, estimate, actual, when.astimezone(zone).date()))
    profile["duration_reports"] = len(valid_duration)
    if len({day for *_, day in valid_duration}) >= 2:
        global_factor, mass = duration_factor([(days, estimate, actual)
                                               for _, days, estimate, actual, _ in valid_duration])
        if mass >= MIN_EVIDENCE and len(valid_duration) >= 3:
            profile["duration"]["all"] = exp(global_factor)
            for category in {row[0] for row in valid_duration}:
                context = [(days, estimate, actual, date) for kind, days, estimate, actual, date in valid_duration
                           if kind == category]
                result, support = duration_factor([(days, estimate, actual) for days, estimate, actual, _ in context], global_factor)
                if len(context) >= 3 and len({date for *_, date in context}) >= 2 and support >= MIN_EVIDENCE:
                    profile["duration"][category] = exp(result)

    block_samples = defaultdict(list)
    for _, category, minutes, stamp in blocks:
        when = datetime.fromisoformat(stamp)
        age = (now - when).total_seconds() / DAY
        if age >= 0:
            block_samples[category].append((age, log(max(5, min(240, minutes))), when.astimezone(zone).date()))
            profile["block_reports"] += 1
    for category, samples in block_samples.items():
        if len(samples) >= 3 and len({date for _, _, date in samples}) >= 2:
            estimate, mass = temporal_estimate([(age, value) for age, value, _ in samples], EFFORT_HALF_LIVES, log(45))
            if mass >= MIN_EVIDENCE:
                profile["typical_blocks"][category] = {"minutes": 5 * round(exp(estimate) / 5), "count": len(samples)}

    contests = defaultdict(list)
    for _, payload in choices:
        choice = json.loads(payload)
        when = datetime.fromisoformat(choice["at"])
        days = (now - when).total_seconds() / DAY
        if days < 0:
            continue
        date = when.astimezone(zone).date()
        for value, signal in ((choice["chosen"], 1), (choice["other"], -1)):
            contests[choice.get("dimension", "period"), choice["category"], value].append((days, signal, date))
        profile["time_choices"] += 1
    candidates = defaultdict(list)
    for (dimension, category, value), samples in contests.items():
        if len(samples) < 3 or len({day for _, _, day in samples}) < 2:
            continue
        score, support = temporal_estimate([(days, signal) for days, signal, _ in samples], CHOICE_HALF_LIVES)
        if support >= MIN_EVIDENCE and score >= 0.25:
            candidates[dimension, category].append((score, value, len(samples)))
    for (dimension, category), entries in candidates.items():
        score, value, count = max(entries)
        if len(entries) > 1 and score == sorted(entries)[-2][0]:
            continue
        if dimension == "weekday":
            profile["preferred_weekdays"][category] = {"weekday": value, "count": count}
        else:
            start, end = PERIODS[value]
            profile["preferred_periods"][category] = {
                "period": value, "count": count, "window": {"enabled": True, "start": start, "end": end},
            }
    return profile


def duration_recommendation(profile, task):
    if task["status"] != "open":
        return None
    factors = profile["duration"]
    factor = factors.get(task["category"], factors.get("all"))
    if factor is None:
        return None
    suggested = max(1, round((task["original_duration"] or task["duration"]) * factor))
    return suggested if suggested != task["duration"] else None


def utc_stamp(now):
    return local_datetime_to_utc(now).isoformat(timespec="microseconds")
