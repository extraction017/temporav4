from collections import Counter
from datetime import datetime, time, timedelta, timezone

from flask import jsonify, request

from database import db
from project_service import read_projects, summarize_projects
from task_service import list_tasks
from utils.datetime_utils import resolve_local_datetime, schedule_now


def _week_work(tasks, start, end, planned):
    completed_tasks = completed_blocks = missed_blocks = task_reports = block_reports = actual = 0
    unattributed = inconsistent = 0
    errors = []
    for task in tasks:
        total = task["actual_duration"] if task["status"] == "completed" else None
        completion = task["completed_at"] if task["status"] == "completed" else None
        if completion and start <= resolve_local_datetime(completion, ambiguous="earlier") < end:
            completed_tasks += 1
            if total is not None:
                task_reports += 1
                dated = sum(block["actual_minutes"] or 0 for block in task["allocations"])
                if total < dated:
                    inconsistent += 1
                else:
                    unattributed += total - dated
                    errors.append(total - task["original_duration"])
        for block in task["allocations"]:
            if start <= resolve_local_datetime(block["start"], ambiguous="earlier") < end:
                completed_blocks += block["outcome"] == "completed"
                missed_blocks += block["outcome"] == "missed"
                if block["actual_minutes"] is not None:
                    actual += block["actual_minutes"]
                    block_reports += 1
    return {
        "planned_minutes": planned, "actual_minutes": actual if block_reports else None,
        "unattributed_minutes": unattributed, "inconsistent_task_reports": inconsistent,
        "completed_tasks": completed_tasks, "completed_blocks": completed_blocks, "missed_blocks": missed_blocks,
        "actual_task_reports": task_reports, "actual_block_reports": block_reports,
        "estimate_comparisons": len(errors),
        "mean_estimate_difference_minutes": round(sum(errors) / len(errors), 1) if errors else None,
        "mean_absolute_error_minutes": round(sum(map(abs, errors)) / len(errors), 1) if errors else None,
    }


def register_statistics_routes(app):
    @app.route("/statistics")
    def get_statistics():
        raw_offset = request.args.get("week_offset", "0")
        try:
            offset = int(raw_offset)
            now = schedule_now(preserve_instant=True)
            today = now.date()
            monday = today - timedelta(days=today.weekday()) + timedelta(weeks=offset)
            next_monday = monday + timedelta(days=7)
            week_start = datetime.combine(monday, time.min)
            week_end = datetime.combine(next_monday, time.min)
            days = [
                resolve_local_datetime(week_start + timedelta(days=index)).astimezone(timezone.utc)
                for index in range(8)
            ]
        except (ValueError, OverflowError):
            return jsonify({"error": "Invalid week offset"}), 400

        daily = {}
        category_time = Counter()
        priority_time = Counter()
        type_time = Counter()
        event_time = Counter()
        total_events = 0
        planned = 0

        with db.get_connection() as conn:
            conn.execute("BEGIN")
            events = db.get_events_in_range(week_start.isoformat(), week_end.isoformat(), conn=conn)
            projects = read_projects(conn)
            tasks = list_tasks(conn=conn, now=now, projects=projects)

        for event in events:
            start = resolve_local_datetime(event["start"], ambiguous="earlier").astimezone(timezone.utc)
            end = resolve_local_datetime(event["end"], ambiguous="later").astimezone(timezone.utc)
            minutes = (min(end, days[-1]) - max(start, days[0])).total_seconds() / 60
            if minutes <= 0:
                continue
            total_events += 1
            if event["type"] == "floating":
                planned += minutes
            category = event["category"]
            label = {
                "event": "Fixed", "recurring": "Recurring",
                "recurring_instance": "Recurring", "floating": "Floating",
            }.get(event["type"], "Other")
            category_time[category] += minutes
            priority_time[event["priority"]] += minutes
            type_time[label] += minutes
            event_time[event["title"]] += minutes
            for index, (day_start, day_end) in enumerate(zip(days, days[1:])):
                overlap = (min(end, day_end) - max(start, day_start)).total_seconds() / 60
                if overlap > 0:
                    day = (monday + timedelta(days=index)).strftime("%A")
                    detail = daily.setdefault(day, {"count": 0, "duration": 0, "categories": Counter()})
                    detail["count"] += 1
                    detail["duration"] += overlap
                    detail["categories"][category] += overlap

        def day_summary(entry):
            day, values = entry
            return {"day": day, "event_count": values["count"],
                    "total_hours": round(values["duration"] / 60, 2)}

        total_minutes = sum(event_time.values())
        pending = [task for task in tasks if task["status"] == "open" and not task.get("expired")]
        return jsonify({
            "week_start": week_start.isoformat(),
            "week_end": week_end.isoformat(),
            "work": _week_work(tasks, days[0], days[-1], planned),
            "open_work": {
                "remaining_minutes": sum(task["remaining_minutes"] for task in pending),
                "allocated_minutes": sum(task["future_allocated_minutes"] for task in pending),
                "unallocated_minutes": sum(task["unallocated_minutes"] for task in pending),
                "unresolved_tasks": sum(bool(task["unallocated_minutes"] or task.get("dependency_issue")
                                             or task.get("allocation_issue")) for task in pending),
            },
            "projects": summarize_projects(projects, tasks, now),
            "summary": {
                "total_events": total_events,
                "total_hours": round(total_minutes / 60, 2),
                "avg_event_duration": round(total_minutes / max(total_events, 1), 1),
                "avg_events_per_day": round(sum(day["count"] for day in daily.values()) / max(len(daily), 1), 1),
                "work_and_meeting_hours": round((category_time["Work"] + category_time["Meeting"]) / 60, 2),
                "meal_hours": round(category_time["Meal"] / 60, 2),
                "busiest_day": day_summary(max(daily.items(), key=lambda entry: entry[1]["count"])) if daily else None,
                "slowest_day": day_summary(min(daily.items(), key=lambda entry: entry[1]["count"])) if daily else None,
            },
            "event_durations": dict(event_time.most_common()),
            "category_durations": category_time,
            "priority_durations": priority_time,
            "type_durations": type_time,
            "daily_breakdown": daily,
        })
