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

from flask import request, jsonify
from datetime import timedelta
from database import EventConflictError, LockedEventError, db
from event_validator import EventValidator
from utils.datetime_utils import parse_datetime, resolve_local_datetime
from scheduling.recurring_handler import handle_recurring_event
from task_service import (
    create_task, mutate_task_and_allocation, unschedule_task,
)
from score_predictor import predict_score_impact


def register_event_routes(app):
    """Register all event-related routes with the Flask app."""
    
    @app.route("/events", methods=["GET"])
    def get_events():
        """Fetch all events (breaks are not events - just empty time)."""
        # Get real events from database, filter out any legacy Break events
        events = [e for e in db.get_all_events() if e.get('title') != 'Break']
        return jsonify(events)

    @app.route("/validate-event", methods=["POST"])
    def validate_event():
        """
        Validate an event without saving it to the database.
        Returns validation warnings, errors, and score impact prediction.
        
        Request body:
            {
                "event": {
                    "title": "Team Meeting",
                    "category": "Meeting",
                    "start": "2025-10-17T14:00:00",
                    "end": "2025-10-17T15:00:00",
                    "priority": "medium"
                },
                "event_id": 123  // Optional - ID of event being edited
            }
        
        Response:
            {
                "valid": true,
                "errors": [...],
                "warnings": [...],
                "suggestions": [...],
                "score_impact": {
                    "health_delta": 5,
                    "productivity_delta": -2
                }
            }
        """
        data = request.json
        event = data.get('event')
        event_id = data.get('event_id')  # None for new events, ID for edits
        
        if not event:
            return jsonify({"error": "Missing 'event' in request body"}), 400
        
        # Get current schedule and preferences
        existing_events = db.get_all_events()
        preferences = db.get_user_preferences()
        
        # Run validation
        validator = EventValidator(existing_events, preferences)
        result = validator.validate_event(event, event_id)
        
        # Add score impact prediction
        try:
            # Filter out the event being edited
            events_for_prediction = [e for e in existing_events if e.get('id') != event_id]
            impact = predict_score_impact(event, events_for_prediction, preferences)
            result['score_impact'] = {
                'health_delta': impact['health_delta'],
                'productivity_delta': impact['productivity_delta']
            }
        except Exception as e:
            print(f"Warning: Failed to predict score impact: {e}")
            # Don't fail validation if score prediction fails
            result['score_impact'] = None
        
        return jsonify(result), 200

    @app.route("/events/<int:event_id>", methods=["DELETE"])
    def delete_event(event_id):
        """
        Delete an event with optional modes for recurring instances.
        Query params:
          - mode: 'this_instance' (delete only this), 'all_future' (delete this and future), or default (delete all)
          
        Note: Breaks are now virtual (calculated from gaps), so no break deletion needed.
        """
        mode = request.args.get('mode', 'default')
        
        print(f"\n=== DELETE EVENT ===")
        print(f"Event ID: {event_id}, Mode: {mode}")
        
        # Get the event to check its type
        event = db.get_event_by_id(event_id)
        if not event:
            print(f"ERROR: Event {event_id} not found in database")
            return jsonify({"error": "Event not found"}), 404

        if event.get("task_id"):
            try:
                task = unschedule_task(event["task_id"], allocation_id=event_id)
            except (ValueError, EventConflictError) as error:
                return jsonify({"error": str(error)}), 409
            return jsonify({
                "message": "Task time block removed; task kept",
                "deleted_events": 1,
                "task": task,
            }), 200
        
        print(f"Event found: {event.get('title')} (type: {event.get('type')}, parent_id: {event.get('parent_id')})")
        
        deleted_count = 0
        
        if mode == 'this_instance' and event['type'] == 'recurring_instance':
            # Delete only this specific instance
            success = db.delete_recurring_instance(
                event_id, history_operation="delete"
            )
            if success:
                deleted_count = 1
        
        elif mode == 'all_future' and event['type'] == 'recurring_instance':
            # Delete this and all future instances
            deleted_count = db.delete_future_recurring_instances(
                event_id, history_operation="delete"
            )
        
        else:
            # Default mode: delete the event (and all its instances if it's a parent)
            try:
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
        data = request.json
        scope = data.get('scope', 'this')  # Default to updating only this event
        
        # Get the existing event
        event = db.get_event_by_id(event_id)
        if not event:
            return jsonify({"error": "Event not found"}), 404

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
        
        # Check if this is a recurring event
        is_recurring = event.get('type') in ['recurring', 'recurring_instance']
        if is_recurring and scope not in {'this', 'future', 'all'}:
            return jsonify({"error": "Invalid recurring event scope"}), 400
        
        # If recurring and scope is not 'this', use the recurring series update
        if is_recurring and scope in ['future', 'all']:
            from scheduling.recurring_handler import update_recurring_series
            
            # Build updates dictionary
            updates = {}
            if "title" in data:
                updates["title"] = data["title"]
            if "priority" in data:
                if data["priority"] not in ["high", "medium", "low"]:
                    return jsonify({"error": "Invalid priority value"}), 400
                updates["priority"] = data["priority"]
            if "category" in data:
                if data["category"] not in ["Work", "Meeting", "Personal", "Recreational", "Meal"]:
                    return jsonify({"error": "Invalid category value"}), 400
                updates["category"] = data["category"]
            if "notes" in data:
                if len(data["notes"]) > 200:
                    return jsonify({"error": "Notes must be 200 characters or less"}), 400
                updates["notes"] = data["notes"]
            if "duration" in data:
                updates["duration"] = data["duration"]
            
            # Record history before bulk update
            # Perform series update
            try:
                result = update_recurring_series(event_id, updates, scope)
            except EventConflictError as error:
                return jsonify({"error": str(error)}), 409
            except LockedEventError as error:
                return jsonify({"error": str(error)}), 409
            except ValueError as error:
                return jsonify({"error": str(error)}), 400
            
            if not result['success']:
                return jsonify({"error": result.get('error', 'Failed to update series')}), 500
            
            return jsonify({
                "message": f"Updated {result['updated_count']} event(s) successfully",
                "scope": result['scope'],
                "updated_count": result['updated_count']
            }), 200
        
        # Single event update (original logic)
        # Build update dictionary with allowed fields
        updates = {}
        
        # Basic fields that can always be updated
        if "title" in data:
            updates["title"] = data["title"]
        if "priority" in data:
            if data["priority"] not in ["high", "medium", "low"]:
                return jsonify({"error": "Invalid priority value"}), 400
            updates["priority"] = data["priority"]
        if "category" in data:
            if data["category"] not in ["Work", "Meeting", "Personal", "Recreational", "Meal"]:
                return jsonify({"error": "Invalid category value"}), 400
            updates["category"] = data["category"]
        if "locked" in data:
            updates["locked"] = 1 if data["locked"] else 0
        if "notes" in data:
            # Enforce 200 character limit
            notes = data["notes"]
            if len(notes) > 200:
                return jsonify({"error": "Notes must be 200 characters or less"}), 400
            updates["notes"] = notes
        if "duration" in data:
            try:
                duration = int(data["duration"])
                if duration <= 0:
                    return jsonify({"error": "Duration must be positive"}), 400
            except (TypeError, ValueError):
                return jsonify({"error": "Invalid duration"}), 400
            updates["duration"] = duration
        if "earliest_start" in data:
            try:
                value = data["earliest_start"]
                if value in (None, ""):
                    updates["earliest_start"] = None
                else:
                    earliest = parse_datetime(value)
                    if earliest is None:
                        raise ValueError("missing earliest start")
                    resolve_local_datetime(earliest, ambiguous="reject")
                    updates["earliest_start"] = earliest.isoformat()
            except (TypeError, ValueError):
                return jsonify({"error": "Invalid earliest start"}), 400
        if "deadline" in data:
            try:
                if data["deadline"]:
                    deadline = parse_datetime(data["deadline"])
                    if deadline is None:
                        raise ValueError("missing deadline")
                    updates["deadline"] = deadline.isoformat()
            except (TypeError, ValueError):
                return jsonify({"error": "Invalid deadline"}), 400

        if "duration" in data and "start" not in data:
            start = parse_datetime(event.get("start"))
            if start:
                new_end = start + timedelta(minutes=int(updates["duration"]))
                updates["end_time"] = new_end.isoformat()
                if db.check_conflicts(start.isoformat(), new_end.isoformat(), exclude_id=event_id):
                    return jsonify({"error": "Updated duration conflicts with another event"}), 409
        
        # Time fields - check for conflicts if changing times
        if "start" in data or "end" in data:
            # Use the API payload value if provided, otherwise fall back to the stored event fields
            new_start = data.get("start", event.get("start"))
            new_end = data.get("end", event.get("end"))

            # Validate datetime format
            try:
                start_dt = parse_datetime(new_start)
                end_dt = parse_datetime(new_end)
            except ValueError as e:
                return jsonify({"error": f"Invalid datetime format: {str(e)}"}), 400
            if start_dt is None or end_dt is None or end_dt <= start_dt:
                return jsonify({"error": "Event end time must be after its start time"}), 400

            # Check for conflicts with other events (excluding this event)
            conflicts = db.check_conflicts(new_start, new_end, exclude_id=event_id)
            if conflicts:
                return jsonify({"error": "Time slot is occupied by another event"}), 409

            # Map to database column names
            updates["start_time"] = new_start
            updates["end_time"] = new_end
        
        # Update the event in database
        try:
            success = db.update_event(
                event_id, updates, history_operation="update" if updates else None
            )
        except EventConflictError as error:
            return jsonify({"error": str(error)}), 409
        except LockedEventError as error:
            return jsonify({"error": str(error)}), 409
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        
        if not success:
            return jsonify({"error": "Failed to update event"}), 500
        
        # Get updated event
        updated_event = db.get_event_by_id(event_id)
        
        return jsonify({
            "message": "Event updated successfully",
            "event": updated_event
        }), 200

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
        data = request.json
        event_type = data.get("type", "event")  # Default to 'event'
        
        # Validate required fields based on event type
        if not _validate_event_data(data, event_type):
            return jsonify({"error": "Missing required fields"}), 400

        new_event = {
            "title": data["title"],
            "priority": data["priority"],
            "type": event_type,
            "category": data.get("category", "Personal"),
            "locked": data.get("locked", False),
            "notes": data.get("notes", "")
        }

        if event_type == "event":
            # Validate start and end times
            try:
                start_dt = parse_datetime(data["start"])
                end_dt = parse_datetime(data["end"])
            except (ValueError, KeyError) as e:
                return jsonify({"error": f"Invalid datetime format: {str(e)}"}), 400
            
            # Validation: End must be after start
            if end_dt <= start_dt:
                return jsonify({"error": "Event end time must be after start time"}), 400
            
            # Validation: Cannot create events in the past
            from datetime import datetime
            now = datetime.now()
            if end_dt < now:
                return jsonify({"error": "Cannot create events in the past"}), 400
            
            new_event.update({
                "start": data["start"],
                "end": data["end"]
            })
            if _check_conflicts(new_event):
                return jsonify({"error": "Time slot is occupied"}), 409
            try:
                created_event = db.create_event(
                    new_event, history_operation="create"
                )
            except EventConflictError as error:
                return jsonify({"error": str(error)}), 409
            
            return jsonify(created_event), 201
            
        elif event_type == "recurring":
            try:
                success = handle_recurring_event(data, new_event)
            except EventConflictError as error:
                return jsonify({"error": str(error)}), 409
            except ValueError as error:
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
            
        return jsonify(new_event), 201


def _validate_event_data(data, event_type):
    """Validate required fields based on event type."""
    base_fields = ["title", "priority"]
    
    # Simplified type fields - only 3 event types now
    type_fields = {
        "event": ["start", "end"],
        "recurring": ["duration", "frequency", "start_date"],
        "floating": ["duration", "earliest_start", "deadline"]
    }
    
    required_fields = base_fields + type_fields.get(event_type, [])
    return all(field in data and data[field] for field in required_fields)


def _check_conflicts(new_event):
    """Check if the new event conflicts with existing events."""
    new_start = parse_datetime(new_event["start"])
    new_end = parse_datetime(new_event["end"])
    
    if not new_start or not new_end:
        return True  # Signal conflict if there's no start or end

    # Use database conflict check (much faster with indexes)
    return db.check_conflicts(new_event["start"], new_event["end"])
