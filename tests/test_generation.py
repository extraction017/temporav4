"""
Quick test script to verify test data generation logic
"""
import sys
import os

# Get project root directory
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(project_root)
sys.path.insert(0, 'backend')

from datetime import datetime, timedelta
import random
from database import db
from routes.dev_routes import generate_fixed_event, generate_floating_event, generate_recurring_event
from scheduling.floating_handler import handle_floating_event
from scheduling.recurring_handler import handle_recurring_event

print("Testing event generation logic...")
print("=" * 60)

# Test 1: Fixed event
print("\n1. Testing Fixed Event Generation:")
try:
    base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    event_data = generate_fixed_event(base_date, (7, 22))
    print(f"   Generated event data: {event_data}")
    
    created_event = db.create_event(event_data)
    if created_event:
        print(f"   ✓ Successfully created fixed event with ID: {created_event['id']}")
    else:
        print(f"   ✗ Failed to create fixed event")
except Exception as e:
    print(f"   ✗ Error: {e}")
    import traceback
    traceback.print_exc()

# Test 2: Floating event
print("\n2. Testing Floating Event Generation:")
try:
    event_data = generate_floating_event(base_date)
    print(f"   Generated event data: {event_data}")
    
    new_event = {
        'title': event_data['title'],
        'priority': event_data['priority'],
        'type': 'floating',
        'category': event_data['category'],
        'locked': False,
        'notes': event_data.get('notes', '')
    }
    
    success = handle_floating_event(event_data, new_event)
    if success:
        print(f"   ✓ Successfully scheduled floating event")
        print(f"   Scheduled time: {new_event.get('start')} to {new_event.get('end')}")
    else:
        print(f"   ✗ Failed to schedule floating event")
except Exception as e:
    print(f"   ✗ Error: {e}")
    import traceback
    traceback.print_exc()

# Test 3: Recurring event
print("\n3. Testing Recurring Event Generation:")
try:
    event_data = generate_recurring_event(base_date)
    print(f"   Generated event data: {event_data}")
    
    new_event = {
        'title': event_data['title'],
        'priority': event_data['priority'],
        'type': 'recurring',
        'category': event_data['category'],
        'locked': False,
        'notes': event_data.get('notes', '')
    }
    
    success = handle_recurring_event(event_data, new_event)
    if success:
        print(f"   ✓ Successfully scheduled recurring event")
        print(f"   Parent ID: {new_event.get('id')}")
    else:
        print(f"   ✗ Failed to schedule recurring event")
except Exception as e:
    print(f"   ✗ Error: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 60)
print("Test complete!")
