"""
Development Tools Routes
Test data generation and other dev utilities
"""

from flask import Blueprint, request, jsonify
from datetime import datetime, timedelta
import random
from database import db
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
EVENT_TYPES = ['fixed', 'floating', 'recurring']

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

def generate_fixed_event(base_date, hour_range):
    """Generate a random fixed event"""
    category = random.choice(CATEGORIES)
    title = get_title_for_category(category)
    priority = random.choice(PRIORITIES)
    
    # Random start time within hour range
    start_hour = random.randint(hour_range[0], hour_range[1] - 1)
    start_minute = random.choice([0, 15, 30, 45])
    # More realistic durations: 30, 45, 60, 90, 120 minutes (removed 15 min)
    duration_minutes = random.choice([30, 45, 60, 90, 120])
    
    start_time = base_date.replace(hour=start_hour, minute=start_minute, second=0, microsecond=0)
    end_time = start_time + timedelta(minutes=duration_minutes)
    
    return {
        'title': title,
        'type': 'event',  # Use 'event' not 'fixed' - database constraint
        'start': start_time.isoformat(),  # Use 'start' - db.create_event maps this to start_time
        'end': end_time.isoformat(),      # Use 'end' - db.create_event maps this to end_time
        'category': category,
        'priority': priority,
        'notes': f'Auto-generated test event'
    }

def generate_floating_event(base_date):
    """Generate a random floating event"""
    category = random.choice(['Work', 'Personal', 'Recreational'])
    title = get_title_for_category(category)
    priority = random.choice(PRIORITIES)
    
    # Duration in minutes (30-120 minutes for more realistic tasks)
    duration = random.choice([30, 45, 60, 90, 120])
    
    # Earliest start: current time or base_date morning, whichever is later
    now = datetime.now()
    earliest_start = max(now, base_date.replace(hour=8, minute=0, second=0, microsecond=0))
    
    # Deadline: 2-3 days from base_date to ensure enough scheduling flexibility
    deadline_days = random.randint(2, 3)
    deadline = (base_date + timedelta(days=deadline_days)).replace(hour=20, minute=0, second=0, microsecond=0)
    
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

def generate_recurring_event(base_date):
    """Generate a random recurring event"""
    category = random.choice(['Work', 'Personal', 'Recreational', 'Meal'])
    title = get_title_for_category(category)
    priority = random.choice(PRIORITIES)
    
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

def check_event_conflict(start_time, end_time):
    """Check if a time slot conflicts with existing events"""
    return db.check_conflicts(start_time.isoformat(), end_time.isoformat())

@dev_bp.route('/generate-test-data', methods=['POST'])
def generate_test_data():
    """
    Generate test events for development/testing
    
    Request body:
        days: Number of days to generate events for (default: 7)
    
    Returns:
        Summary of generated events
    """
    try:
        data = request.get_json() or {}
        num_days = data.get('days', 7)
        
        if num_days < 1 or num_days > 30:
            return jsonify({'error': 'Days must be between 1 and 30'}), 400
        
        generated_events = []
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        print(f"[TEST DATA] Generating events for {num_days} days starting {base_date.date()}")
        
        # Generate events for each day
        for day_offset in range(num_days):
            current_date = base_date + timedelta(days=day_offset)
            
            # Generate 2-4 fixed events per day (reduced from 3-8 for less clutter)
            num_fixed = random.randint(2, 4)
            for _ in range(num_fixed):
                # Try up to 3 times to find a non-conflicting slot
                created = False
                for attempt in range(3):
                    try:
                        event_data = generate_fixed_event(current_date, (7, 22))
                        
                        # Check for conflicts before creating
                        start_time = datetime.fromisoformat(event_data['start'])
                        end_time = datetime.fromisoformat(event_data['end'])
                        
                        if not check_event_conflict(start_time, end_time):
                            # No conflict, create the event
                            created_event = db.create_event(event_data)
                            if created_event:
                                generated_events.append({
                                    'type': 'fixed',
                                    'title': event_data['title'],
                                    'date': current_date.date().isoformat()
                                })
                                created = True
                                break
                        # If conflict, loop will retry with new random time
                    except Exception as e:
                        print(f"[ERROR] Failed to create fixed event (attempt {attempt+1}): {e}")
                
                if not created:
                    print(f"[WARN] Could not find non-conflicting slot after 3 attempts")
            
            # Generate 1-2 floating events per day (50% chance, reduced from 1-3)
            if random.random() > 0.5:
                num_floating = random.randint(1, 2)
                for _ in range(num_floating):
                    try:
                        event_data = generate_floating_event(current_date)
                        
                        # Create base event dict for the handler
                        new_event = {
                            'title': event_data['title'],
                            'priority': event_data['priority'],
                            'type': 'floating',
                            'category': event_data['category'],
                            'locked': False,
                            'notes': event_data.get('notes', '')
                        }
                        
                        # Use the floating handler to properly schedule it
                        success = handle_floating_event(event_data, new_event)
                        
                        if success:
                            generated_events.append({
                                'type': 'floating',
                                'title': event_data['title'],
                                'date': current_date.date().isoformat()
                            })
                    except Exception as e:
                        print(f"[ERROR] Failed to create floating event: {e}")
        
        # Generate 1-3 recurring events across the period
        num_recurring = random.randint(1, 3)
        for _ in range(num_recurring):
            try:
                event_data = generate_recurring_event(base_date)
                
                # Create base event dict for the handler
                new_event = {
                    'title': event_data['title'],
                    'priority': event_data['priority'],
                    'type': 'recurring',
                    'category': event_data['category'],
                    'locked': False,
                    'notes': event_data.get('notes', '')
                }
                
                # Use the recurring handler to properly create instances
                success = handle_recurring_event(event_data, new_event)
                
                if success:
                    generated_events.append({
                        'type': 'recurring',
                        'title': event_data['title'],
                        'frequency': event_data['frequency']
                    })
            except Exception as e:
                print(f"[ERROR] Failed to create recurring event: {e}")
        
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
            if db.delete_event(event['id']):
                deleted_count += 1
        
        return jsonify({
            'success': True,
            'message': f'Deleted {deleted_count} events',
            'deleted_count': deleted_count
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500
