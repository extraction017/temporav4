"""
Event Routes

HTTP endpoints for event CRUD operations:
- GET /events - Fetch all events
- POST /events - Create new event
- PUT /events/<id> - Update event
- DELETE /events/<id> - Delete event
- POST /events/<id>/lock - Toggle lock status
- POST /validate-event - Validate event without saving
"""

from routes.request_data import json_object
from flask import request, jsonify
from datetime import timezone
from database import EventConflictError, LockedEventError, db
from event_validator import EventValidator
from utils.datetime_utils import allocation_endpoint, schedule_now
from utils.scheduling_validation import (
    positive_integer, validate_metadata, validate_optional_timestamp, validate_preferred_time,
)
from scheduling.recurring_handler import handle_recurring_event
from task_service import (
    create_task, mutate_task_and_allocation, unschedule_task,
)


def register_event_routes(app):
    """Register all event-related routes with the Flask app."""
    
    @app.route("/events", methods=["GET"])
    def get_events():
        return jsonify(db.get_all_events())

    @app.route("/validate-event", methods=["POST"])
    def validate_event():
        data = json_object()
        event = data.get("event")
        event_id = data.get("event_id")
        if not isinstance(event, dict):
            return jsonify({"error": "event must be an object"}), 400
        if event_id is not None and type(event_id) is not int:
            return jsonify({"error": "event_id must be an integer"}), 400
        try:
            validate_metadata(event)
            for field in ("start", "end"):
                validate_optional_timestamp(event.get(field))
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        validator = EventValidator(db.get_all_events(), db.get_user_preferences())
        return jsonify(validator.validate_event(event, event_id))

    @app.route("/events/<int:event_id>", methods=["DELETE"])
    def delete_event(event_id):
        """
        Delete an event with optional modes for recurring instances.
        Query params:
          - mode: 'this_instance' (delete only this), 'all_future' (delete this and future), or default (delete all)
          
        Note: Breaks are now virtual (calculated from gaps), so no break deletion needed.
        """
        mode = request.args.get("mode", "default")
        if mode not in ("this_instance", "all_future", "default"):
            return jsonify({"error": "Invalid event deletion mode"}), 400
        event = db.get_event_by_id(event_id)
        if not event:
            return jsonify({"error": "Event not found"}), 404
        if mode != "default" and event["type"] != "recurring_instance":
            return jsonify({"error": "This event has no occurrence to delete"}), 400

        if event.get("task_id"):
            try:
                task = unschedule_task(event["task_id"], allocation_id=event_id)
            except (ValueError, EventConflictError, LockedEventError) as error:
                return jsonify({"error": str(error)}), 409
            return jsonify({
                "message": "Task time block removed; task kept",
                "deleted_events": 1,
                "task": task,
            }), 200
        
        try:
            if mode == "this_instance" and event["type"] == "recurring_instance":
                deleted_count = db.delete_recurring_instance(event_id, history_operation="delete")
            elif mode == "all_future" and event["type"] == "recurring_instance":
                deleted_count = db.delete_future_recurring_instances(
                    event_id, history_operation="delete"
                )
            else:
                deleted_count = db.delete_event(event_id, history_operation="delete")
        except LockedEventError as error:
            return jsonify({"error": str(error)}), 409

        if deleted_count == 0:
            return jsonify({"error": "Event not found or could not be deleted"}), 404
        
        return jsonify({
            "message": f"Deleted {deleted_count} event(s)",
            "deleted_events": deleted_count
        }), 200

    @app.route("/events/<int:event_id>", methods=["PUT"])
    def update_event(event_id):
        """
        Update an existing event.
        Supports updating: title, priority, category, start, end, locked, notes
        For recurring events, supports scope parameter: 'this', 'future', or 'all'
        """
        data = json_object()
        scope = data.get("scope", "this")
        if scope not in ("this", "future", "all"):
            return jsonify({"error": "Invalid recurring event scope"}), 400
        try:
            validate_metadata(data)
            if "duration" in data:
                data["duration"] = positive_integer(data["duration"], "duration")
            for field in ("start", "end"):
                if field in data:
                    allocation_endpoint(data[field])
            expected_interval = None
            if "expected_start" in data or "expected_end" in data:
                expected_interval = tuple(
                    allocation_endpoint(data.get(field))[1]
                    for field in ("expected_start", "expected_end")
                )
        except ValueError as error:
            return jsonify({"error": str(error)}), 400

        # Get the existing event
        event = db.get_event_by_id(event_id)
        if not event:
            return jsonify({"error": "Event not found"}), 404
        if scope != "this" and event["type"] not in ("recurring", "recurring_instance"):
            return jsonify({"error": "This event is not part of a series"}), 400

        task_id = event.get("task_id")
        if task_id:
            task_updates = {
                key: data[key] for key in (
                    "title", "priority", "category", "notes", "duration",
                    "earliest_start", "deadline", "preferred_time",
                ) if key in data
            }
            allocation_fields = {"start", "end", "locked"}
            if task_updates or any(key in data for key in allocation_fields):
                try:
                    task = mutate_task_and_allocation(
                        task_id,
                        task_updates,
                        start=data.get("start"),
                        end=data.get("end"),
                        locked=data.get("locked"),
                        allocation_id=event_id,
                        expected_interval=expected_interval,
                    )
                except (EventConflictError, LockedEventError) as error:
                    return jsonify({"error": str(error)}), 409
                except ValueError as error:
                    return jsonify({"error": str(error)}), 400
                if task and task.get("allocation_removed"):
                    return jsonify({
                        "message": "Task updated; its invalid time block was removed",
                        "task": task,
                    }), 200
                return jsonify({"success": True, "message": "Task updated", "task": task}), 200
        
        updates = {key: data[key] for key in ("title", "priority", "category", "notes", "duration")
                   if key in data}
        try:
            if event["type"] == "floating":
                for field in ("earliest_start", "deadline"):
                    if field in data:
                        try:
                            validate_optional_timestamp(data[field])
                        except ValueError:
                            raise ValueError(f"Invalid {field.replace('_', ' ')}") from None
                        updates[field] = data[field] or None
            if event["type"] in ("recurring", "recurring_instance") and scope != "this":
                if any(key in data for key in ("start", "end", "locked")):
                    return jsonify({"error": "Series edits support metadata and duration only"}), 400
                result = db.update_recurring_series(event_id, updates, scope)
                if not result["success"]:
                    return jsonify({"error": result["error"]}), 404
                return jsonify(result)
            for key in ("start", "end"):
                if key in data:
                    updates[f"{key}_time"] = data[key]
            if "locked" in data:
                updates["locked"] = int(data["locked"])
            if not db.update_event(
                event_id, updates, history_operation="update", expected_interval=expected_interval
            ):
                return jsonify({"error": "Event not found"}), 404
        except (EventConflictError, LockedEventError) as error:
            return jsonify({"error": str(error)}), 409
        except (ValueError, OverflowError) as error:
            return jsonify({"error": str(error)}), 400

        return jsonify({"message": "Event updated successfully", "event": db.get_event_by_id(event_id)})

    @app.route("/events/<int:event_id>/lock", methods=["POST"])
    def toggle_lock_event(event_id):
        """Toggle the locked status of an event."""
        event = db.get_event_by_id(event_id)
        if event and event.get("task_id"):
            try:
                task = mutate_task_and_allocation(
                    event["task_id"], {}, allocation_id=event_id, toggle_lock=True,
                )
            except EventConflictError as error:
                return jsonify({"error": str(error)}), 409
            updated_event = db.get_event_by_id(event_id) if task else None
        else:
            updated_event = db.toggle_lock(event_id)
        
        if not updated_event:
            return jsonify({"error": "Event not found"}), 404
        
        return jsonify({
            "message": f"Event {'locked' if updated_event['locked'] else 'unlocked'} successfully",
            "event": updated_event
        }), 200

    @app.route("/events", methods=["POST"])
    def create_event():
        """Create a new event with conflict checking."""
        data = json_object()
        event_type = data.get("type", "event")  # Default to 'event'
        
        type_fields = {
            "event": ("start", "end"),
            "recurring": ("duration", "frequency", "start_date"),
            "floating": ("duration", "earliest_start", "deadline"),
        }
        if not isinstance(event_type, str) or event_type not in type_fields:
            return jsonify({"error": "Invalid event type"}), 400
        if any(field not in data for field in ("title", "priority", *type_fields[event_type])):
            return jsonify({"error": "Missing required fields"}), 400
        try:
            validate_metadata(data)
            if event_type != "event":
                validate_preferred_time(data.get("preferred_time"))
        except ValueError as error:
            return jsonify({"error": str(error)}), 400

        new_event = {
            "title": data["title"],
            "priority": data["priority"],
            "type": event_type,
            "category": data.get("category", "Personal"),
            "locked": data.get("locked", False),
            "notes": data.get("notes", "")
        }

        if event_type == "event":
            try:
                end, _ = allocation_endpoint(data["end"])
                if end.astimezone(timezone.utc) < schedule_now(preserve_instant=True).astimezone(timezone.utc):
                    raise ValueError("Cannot create events in the past")
                new_event.update(start=data["start"], end=data["end"])
                return jsonify(db.create_event(new_event, history_operation="create")), 201
            except EventConflictError as error:
                return jsonify({"error": str(error)}), 409
            except ValueError as error:
                return jsonify({"error": str(error)}), 400

        elif event_type == "recurring":
            try:
                success = handle_recurring_event(data, new_event)
            except EventConflictError as error:
                return jsonify({"error": str(error)}), 409
            except (ValueError, OverflowError) as error:
                return jsonify({"error": str(error)}), 400
            if not success:
                return jsonify({
                    "error": "Could not schedule every occurrence in the recurring series"
                }), 409
            return jsonify(new_event), 201
            
        elif event_type == "floating":
            try:
                task = create_task({
                    "title": data["title"],
                    "priority": data["priority"],
                    "category": data.get("category", "Personal"),
                    "notes": data.get("notes", ""),
                    "duration": data["duration"],
                    "earliest_start": data["earliest_start"],
                    "deadline": data["deadline"],
                    "preferred_time": data.get("preferred_time"),
                }, auto_allocate=True)
                return jsonify(task), 201
            except EventConflictError:
                return jsonify({"error": "Time slot is occupied"}), 409
            except ValueError as error:
                return jsonify({"error": str(error)}), 400
