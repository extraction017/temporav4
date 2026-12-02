import hashlib
import json
from collections import defaultdict
from datetime import datetime
from math import exp, log

from utils.datetime_utils import get_schedule_timezone, local_datetime_to_utc


DAY = 86400
MIN_EVIDENCE = 2.0
PRIOR_SUPPORT = 4
PERIODS = {
    "morning": ("00:00", "12:00"),
    "afternoon": ("12:00", "17:00"),
    "evening": ("17:00", "00:00"),
}


def period_of(local):
    return "morning" if local.hour < 12 else ("afternoon" if local.hour < 17 else "evening")


def read_observations(conn):
    settings = dict(conn.execute("SELECT enabled, reset_at FROM personalization WHERE id = 1").fetchone())
    settings["enabled"] = bool(settings["enabled"])
    duration, choices = [], []
    if settings["enabled"]:
        boundary = settings["reset_at"] or ""
        duration = [tuple(row) for row in conn.execute(
            """SELECT id, category, original_duration, actual_duration, completed_at FROM tasks
               WHERE status = 'completed' AND actual_duration IS NOT NULL AND original_duration IS NOT NULL
               AND completed_at LIKE '%+00:00' AND completed_at > ? ORDER BY completed_at, id""",
            (boundary,),
        )]
        choices = [tuple(row) for row in conn.execute(
            """WITH latest AS (
                   SELECT task_id, json_extract(snapshot, '$.time_choice') AS choice,
                          ROW_NUMBER() OVER (PARTITION BY task_id ORDER BY task_history.id DESC) AS position
                   FROM task_history JOIN tasks ON tasks.id = task_history.task_id
                   WHERE undone_at IS NULL AND json_extract(snapshot, '$.time_choice.at') > ?
               )
               SELECT task_id, choice FROM latest WHERE position = 1 ORDER BY task_id""",
            (boundary,),
        )]
    revision = hashlib.sha256(json.dumps([settings, duration, choices], sort_keys=True).encode()).hexdigest()
    return settings, duration, choices, revision


def _weighted(samples, half_life):
    weight = value = 0.0
    for age, observation in samples:
        influence = 2 ** (-age / half_life)
        weight += influence
        value += influence * observation
    return value / weight if weight else 0.0, weight


def temporal_estimate(samples, fast, slow, prior=0.0):
    recent, recent_mass = _weighted(samples, fast)
    stable, stable_mass = _weighted(samples, slow)
    baseline = (stable * stable_mass + prior * PRIOR_SUPPORT) / (stable_mass + PRIOR_SUPPORT)
    estimate = baseline + recent_mass / (recent_mass + PRIOR_SUPPORT) * (recent - baseline)
    return estimate, stable_mass


def duration_factor(samples, prior=0.0):
    values = [(age, max(-log(2), min(log(2), log(actual / estimate))))
              for age, estimate, actual in samples]
    return temporal_estimate(values, 7, 60, prior)


def derive_profile(observations, now):
    settings, duration, choices, _ = observations
    profile = {"enabled": settings["enabled"], "duration": {}, "preferred_periods": {},
               "duration_reports": 0, "time_choices": 0}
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
                context = [(days, estimate, actual) for kind, days, estimate, actual, _ in valid_duration
                           if kind == category]
                result, support = duration_factor(context, global_factor)
                if len(context) >= 3 and support >= MIN_EVIDENCE:
                    profile["duration"][category] = exp(result)

    contests = defaultdict(list)
    for _, payload in choices:
        choice = json.loads(payload)
        when = datetime.fromisoformat(choice["at"])
        days = (now - when).total_seconds() / DAY
        if days < 0:
            continue
        date = when.astimezone(zone).date()
        for value, signal in ((choice["chosen"], 1), (choice["other"], -1)):
            contests[choice["category"], value].append((days, signal, date))
        profile["time_choices"] += 1
    candidates = defaultdict(list)
    for (category, period), samples in contests.items():
        if len(samples) < 3 or len({day for _, _, day in samples}) < 2:
            continue
        score, support = temporal_estimate([(days, signal) for days, signal, _ in samples], 14, 90)
        if support >= MIN_EVIDENCE and score >= 0.25:
            candidates[category].append((score, period, len(samples)))
    for category, entries in candidates.items():
        score, period, count = max(entries)
        if len(entries) > 1 and score == sorted(entries)[-2][0]:
            continue
        start, end = PERIODS[period]
        profile["preferred_periods"][category] = {
            "period": period, "count": count, "window": {"enabled": True, "start": start, "end": end},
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
