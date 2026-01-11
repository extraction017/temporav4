"""
Verify no overlapping events and check event quality
"""
import sys
import os

# Get project root directory
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(project_root)
sys.path.insert(0, 'backend')

from database import db
from datetime import datetime

print("Checking event quality and overlaps...")
print("=" * 60)

# Get all events
events = db.get_all_events()
print(f"Total events in database: {len(events)}")

# Check structure
if events:
    print(f"Sample event keys: {list(events[0].keys())}")

# Filter to non-recurring parent events (actual scheduled events)
scheduled_events = [e for e in events if e['type'] in ('event', 'recurring_instance', 'floating') and e.get('start')]
scheduled_events.sort(key=lambda e: e['start'])

print(f"Scheduled events (non-parents): {len(scheduled_events)}")
print()

# Check for overlaps
overlaps = []
for i, event1 in enumerate(scheduled_events):
    start1 = datetime.fromisoformat(event1['start'])
    end1 = datetime.fromisoformat(event1['end'])
    duration1 = (end1 - start1).total_seconds() / 60
    
    for event2 in scheduled_events[i+1:]:
        start2 = datetime.fromisoformat(event2['start'])
        end2 = datetime.fromisoformat(event2['end'])
        
        # Check if they overlap
        if start1 < end2 and start2 < end1:
            overlaps.append((event1, event2))

if overlaps:
    print(f"❌ Found {len(overlaps)} overlapping event pairs:")
    for e1, e2 in overlaps[:5]:  # Show first 5
        print(f"  - {e1['title']} ({e1['start']}) overlaps with {e2['title']} ({e2['start']})")
else:
    print("✅ No overlapping events found!")

# Check duration distribution
print("\nEvent duration distribution:")
durations = {}
for event in scheduled_events:
    start = datetime.fromisoformat(event['start'])
    end = datetime.fromisoformat(event['end'])
    duration = int((end - start).total_seconds() / 60)
    durations[duration] = durations.get(duration, 0) + 1

for duration in sorted(durations.keys()):
    count = durations[duration]
    print(f"  {duration} min: {count} events {'*' * count}")

# Check events per day
print("\nEvents per day:")
days = {}
for event in scheduled_events:
    start = datetime.fromisoformat(event['start'])
    day = start.date()
    days[day] = days.get(day, 0) + 1

for day in sorted(days.keys()):
    count = days[day]
    print(f"  {day}: {count} events")

print("\n" + "=" * 60)
