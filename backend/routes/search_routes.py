"""
Event search routes for filtering and querying events
"""
from flask import Blueprint, request, jsonify
from database import db
from task_service import list_tasks

search_bp = Blueprint('search', __name__)

@search_bp.route('/events/search', methods=['GET'])
def search_events():
    """
    Search and filter events by query, category, and priority
    
    Query Parameters:
        q (str): Text search in title and notes
        category (str): Filter by category (Work, Meeting, Personal, Recreational, Meal)
        priority (str): Filter by priority (high, medium, low)
        start_date (str): Filter events after this date (ISO format)
        end_date (str): Filter events before this date (ISO format)
        
    Returns:
        JSON with filtered events list
    """
    try:
        # Build query dynamically based on parameters
        query = (
            "SELECT e.* FROM events e LEFT JOIN tasks t ON e.task_id = t.id "
            "WHERE 1=1"
        )
        params = []
        
        # Text search in title and notes
        search_query = request.args.get('q', '').strip()
        if len(search_query) > 200:
            return jsonify({"error": "Search text must be 200 characters or less"}), 400
        if search_query:
            query += " AND (instr(lower(COALESCE(t.title, e.title)), ?) OR instr(lower(COALESCE(t.notes, e.notes)), ?))"
            params.extend([search_query.lower(), search_query.lower()])
        
        # Category filter
        categories = request.args.getlist('category')[:5]
        if categories:
            query += f" AND COALESCE(t.category, e.category) IN ({', '.join('?' for _ in categories)})"
            params.extend(categories)
        
        # Priority filter
        priorities = request.args.getlist('priority')[:3]
        if priorities:
            query += f" AND COALESCE(t.priority, e.priority) IN ({', '.join('?' for _ in priorities)})"
            params.extend(priorities)
        
        # Date range filters
        start_date = request.args.get('start_date', '').strip()
        if start_date:
            query += " AND start_time >= ?"
            params.append(start_date)
        
        end_date = request.args.get('end_date', '').strip()
        if end_date:
            query += " AND end_time <= ?"
            params.append(end_date)
        
        # Locked status filter
        locked = request.args.get('locked', '').strip()
        if locked in ['true', '1']:
            query += " AND locked = 1"
        elif locked in ['false', '0']:
            query += " AND locked = 0"
        
        # Order by start time
        query += " ORDER BY start_time ASC LIMIT 201"
        
        # Execute query
        events = db.execute_query(query, params)
        if request.args.get("summary") == "1":
            task_results = db.execute_query(
                "SELECT id, title, notes, category, priority, status FROM tasks "
                "ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END, deadline IS NULL, deadline, id"
            )
        else:
            task_results = list_tasks()
        by_id = {task["id"]: task for task in task_results}
        for event in events:
            task = by_id.get(event.get("task_id"))
            if task:
                for field in ("title", "notes", "priority", "category", "earliest_start", "deadline", "preferred_time"):
                    if field in task:
                        event[field] = task[field]
        if search_query:
            needle = search_query.lower()
            task_results = [
                task for task in task_results
                if needle in task["title"].lower()
                or needle in (task["notes"] or "").lower()
            ]
        if categories:
            task_results = [task for task in task_results if task["category"] in categories]
        if priorities:
            task_results = [task for task in task_results if task["priority"] in priorities]
        
        return jsonify({
            'success': True,
            'events': events[:200],
            'tasks': task_results[:200],
            'count': min(200, len(events)),
            'more_results': len(events) > 200 or len(task_results) > 200,
            'filters_applied': {
                'search': search_query or None,
                'category': categories[0] if categories else None,
                'priority': priorities[0] if priorities else None,
                'start_date': start_date or None,
                'end_date': end_date or None,
                'locked': locked or None
            }
        })
        
    except ValueError:
        return jsonify({"success": False, "error": "Search could not read calendar data."}), 500
