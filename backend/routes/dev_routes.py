"""
Development Tools Routes
Test data generation and other dev utilities
"""

from flask import Blueprint, request, jsonify
from datetime import datetime, timedelta
import random
from database import LockedEventError, db
from scheduling.recurring_handler import handle_recurring_event
from scheduling.floating_handler import handle_floating_event

dev_bp = Blueprint('dev', __name__, url_prefix='/dev')

@dev_bp.route('/generate-test-data', methods=['OPTIONS'])
def generate_test_data_options():
    """Handle OPTIONS preflight request"""
    response = jsonify({'status': 'ok'})
    response.headers['Access-Control-Allow-Origin'] = request.headers.get('Origin', 'http://localhost:5173')
    response.headers['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    return response, 200

@dev_bp.route('/clear-all-events', methods=['OPTIONS'])
def clear_all_events_options():
    """Handle OPTIONS preflight request"""
    response = jsonify({'status': 'ok'})
    response.headers['Access-Control-Allow-Origin'] = request.headers.get('Origin', 'http://localhost:5173')
    response.headers['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    return response, 200

# Test data templates
CATEGORIES = ['Work', 'Meeting', 'Personal', 'Recreational', 'Meal']
PRIORITIES = ['high', 'medium', 'low']

WORK_TITLES = [
    'Deep Work Session', 'Code Review', 'Bug Fixing', 'Feature Development',
    'Documentation', 'Research', 'Testing', 'Refactoring'
]

MEETING_TITLES = [
    'Team Standup', 'Sprint Planning', 'Client Meeting', '1-on-1',
    'Design Review', 'Tech Discussion', 'All Hands', 'Retrospective'
]

PERSONAL_TITLES = [
    'Lunch Break', 'Coffee Break', 'Morning Routine', 'Evening Wind Down',
    'Reading', 'Learning', 'Journaling', 'Planning'
]

RECREATIONAL_TITLES = [
    'Gym Workout', 'Running', 'Yoga', 'Walk', 'Gaming',
    'Movie Time', 'Hobby Project', 'Social Time'
]

MEAL_TITLES = [
    'Breakfast', 'Lunch', 'Dinner', 'Snack Break', 'Team Lunch'
]

def get_title_for_category(category):
    """Get a random title for a given category"""
    titles = {
        'Work': WORK_TITLES,
        'Meeting': MEETING_TITLES,
        'Personal': PERSONAL_TITLES,
        'Recreational': RECREATIONAL_TITLES,
        'Meal': MEAL_TITLES
    }
    return random.choice(titles.get(category, ['Event']))

def generate_fixed_event(base_date, hour_range, categories, priorities):
    """Generate a random fixed event"""
    category = random.choice(categories)
    title = get_title_for_category(category)
    priority = random.choice(priorities)
    
    # Random start time within hour range
    start_hour = random.randint(hour_range[0], hour_range[1] - 1)
    start_minute = random.choice([0, 15, 30, 45])
    duration_minutes = random.choice([15, 30, 45, 60, 90, 120])
    
    start_time = base_date.replace(hour=start_hour, minute=start_minute, second=0, microsecond=0)
    end_time = start_time + timedelta(minutes=duration_minutes)
    
    return {
        'title': title,
        'type': 'fixed',
        'start': start_time.isoformat(),  # Use 'start' not 'start_time'
        'end': end_time.isoformat(),       # Use 'end' not 'end_time'
        'category': category,
        'priority': priority,
        'notes': f'Auto-generated test event'
    }

def generate_floating_event(base_date, categories, priorities):
    """Generate a random floating event"""
    category = random.choice(categories)
    title = get_title_for_category(category)
    priority = random.choice(priorities)
    
    # Duration in minutes
    duration = random.choice([30, 45, 60, 90, 120, 180])
    
    # Earliest start: morning of base_date
    earliest_start = base_date.replace(hour=8, minute=0, second=0, microsecond=0)
    
    # Deadline: evening of base_date
    deadline = base_date.replace(hour=20, minute=0, second=0, microsecond=0)
    
    return {
        'title': title,
        'type': 'floating',
        'duration': duration,
        'earliest_start': earliest_start.isoformat(),
        'deadline': deadline.isoformat(),
        'category': category,
        'priority': priority,
        'notes': f'Auto-generated floating event'
    }

def generate_recurring_event(base_date, categories, priorities):
    """Generate a random recurring event"""
    category = random.choice(categories)
    title = get_title_for_category(category)
    priority = random.choice(priorities)
    
    # Duration in minutes
    duration = random.choice([30, 45, 60])
    
    # Start date
    start_date = base_date.replace(hour=9, minute=0, second=0, microsecond=0)
    
    # Frequency (daily or every 2-3 days)
    frequency = random.choice([1, 2, 3])
    
    return {
        'title': title,
        'type': 'recurring',
        'duration': duration,
        'start_date': start_date.isoformat(),
        'frequency': frequency,
        'category': category,
        'priority': priority,
        'notes': f'Auto-generated recurring event (every {frequency} day{"s" if frequency > 1 else ""})'
    }

@dev_bp.route('/generate-test-data', methods=['POST'])
def generate_test_data():
    """
    Generate test events for development/testing
    
    Request body:
        days: Number of days to generate events for (default: 7)
        start_date: Start date (ISO format, default: today)
        event_types: Dict with fixed, floating, recurring bools
        priorities: List of priority strings to use
        categories: List of category strings to use
    
    Returns:
        Summary of generated events
    """
    try:
        data = request.get_json() or {}
        num_days = data.get('days', 7)
        start_date_str = data.get('start_date')
        event_types = data.get('event_types', {'fixed': True, 'floating': True, 'recurring': True})
        priorities = data.get('priorities', PRIORITIES)
        categories = data.get('categories', CATEGORIES)
        
        if num_days < 1 or num_days > 30:
            return jsonify({'error': 'Days must be between 1 and 30'}), 400
        
        # Parse start date
        if start_date_str:
            try:
                base_date = datetime.fromisoformat(start_date_str).replace(hour=0, minute=0, second=0, microsecond=0)
            except ValueError:
                return jsonify({'error': 'Invalid start_date format'}), 400
        else:
            base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        generated_events = []
        
        print(f"[TEST DATA] Generating events for {num_days} days starting {base_date.date()}")
        print(f"[TEST DATA] Event types: {event_types}")
        print(f"[TEST DATA] Priorities: {priorities}")
        print(f"[TEST DATA] Categories: {categories}")
        
        # Generate events for each day
        for day_offset in range(num_days):
            current_date = base_date + timedelta(days=day_offset)
            
            # Generate fixed events per day (if enabled)
            if event_types.get('fixed', True):
                num_fixed = random.randint(3, 8)
                for _ in range(num_fixed):
                    event_data = generate_fixed_event(current_date, (7, 22), categories, priorities)
                
                # Create the event
                result = db.create_event(event_data)
                if result['success']:
                    generated_events.append({
                        'type': 'fixed',
                        'title': event_data['title'],
                        'date': current_date.date().isoformat()
                    })
            
            # Generate floating events per day (if enabled, 50% chance)
            if event_types.get('floating', True) and random.random() > 0.5:
                num_floating = random.randint(1, 3)
                for _ in range(num_floating):
                    event_data = generate_floating_event(current_date, categories, priorities)
                    
                    # Use the floating handler to properly schedule it
                    preferences = db.get_user_preferences(1)
                    existing_events = db.get_all_events()
                    result = handle_floating_event(event_data, existing_events, preferences)
                    
                    if result['success']:
                        generated_events.append({
                            'type': 'floating',
                            'title': event_data['title'],
                            'date': current_date.date().isoformat()
                        })
        
        # Generate recurring events across the period (if enabled)
        if event_types.get('recurring', True):
            num_recurring = random.randint(1, 3)
            for _ in range(num_recurring):
                event_data = generate_recurring_event(base_date, categories, priorities)
                recurring_event = {
                    'title': event_data['title'],
                    'priority': event_data['priority'],
                    'category': event_data['category'],
                    'type': 'recurring',
                }
                if handle_recurring_event(event_data, recurring_event):
                    generated_events.append({
                        'type': 'recurring',
                        'title': event_data['title'],
                        'frequency': event_data['frequency']
                    })
        
        return jsonify({
            'success': True,
            'message': f'Generated test data for {num_days} days',
            'summary': {
                'total_events': len(generated_events),
                'days_covered': num_days,
                'events_by_type': {
                    'fixed': sum(1 for e in generated_events if e['type'] == 'fixed'),
                    'floating': sum(1 for e in generated_events if e['type'] == 'floating'),
                    'recurring': sum(1 for e in generated_events if e['type'] == 'recurring')
                }
            },
            'events': generated_events[:20]  # First 20 for preview
        }), 200
        
    except Exception as e:
        import traceback
        print(f"[ERROR] Test data generation failed: {str(e)}")
        print(traceback.format_exc())
        return jsonify({'error': str(e), 'traceback': traceback.format_exc()}), 500

@dev_bp.route('/clear-all-events', methods=['POST'])
def clear_all_events():
    """
    Clear all events from the database (dev utility)
    
    Returns:
        Success message
    """
    try:
        # Get all events
        events = db.get_all_events()
        deleted_count = 0
        
        # Delete each event
        for event in events:
            result = db.delete_event(event['id'])
            if result['success']:
                deleted_count += 1
        
        return jsonify({
            'success': True,
            'message': f'Deleted {deleted_count} events',
            'deleted_count': deleted_count
        }), 200
        
    except LockedEventError as error:
        return jsonify({"error": str(error)}), 409
    except Exception as e:
        return jsonify({'error': str(e)}), 500
