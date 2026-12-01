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
        if search_query:
            query += " AND (COALESCE(t.title, e.title) LIKE ? OR COALESCE(t.notes, e.notes) LIKE ?)"
            search_pattern = f"%{search_query}%"
            params.extend([search_pattern, search_pattern])
        
        # Category filter
        category = request.args.get('category', '').strip()
        if category:
            query += " AND COALESCE(t.category, e.category) = ?"
            params.append(category)
        
        # Priority filter
        priority = request.args.get('priority', '').strip()
        if priority:
            query += " AND COALESCE(t.priority, e.priority) = ?"
            params.append(priority)
        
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
        query += " ORDER BY start_time ASC"
        
        # Execute query
        events = db.execute_query(query, params)
        task_results = list_tasks()
        task_by_allocation = {
            task["allocation"]["id"]: task
            for task in task_results if task["allocation"]
        }
        for event in events:
            task = task_by_allocation.get(event["id"])
            if task:
                for field in ("title", "notes", "priority", "category", "duration",
                              "earliest_start", "deadline", "preferred_time"):
                    event[field] = task[field]
        if search_query:
            needle = search_query.lower()
            task_results = [
                task for task in task_results
                if needle in task["title"].lower()
                or needle in (task["notes"] or "").lower()
            ]
        if category:
            task_results = [task for task in task_results if task["category"] == category]
        if priority:
            task_results = [task for task in task_results if task["priority"] == priority]
        
        return jsonify({
            'success': True,
            'events': events,
            'tasks': task_results,
            'count': len(events),
            'filters_applied': {
                'search': search_query or None,
                'category': category or None,
                'priority': priority or None,
                'start_date': start_date or None,
                'end_date': end_date or None,
                'locked': locked or None
            }
        })
        
    except Exception as e:
        import traceback
        print(f"[ERROR] Search failed: {str(e)}")
        print(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': f'Search failed: {str(e)}'
        }), 500
