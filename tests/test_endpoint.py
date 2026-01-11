"""
Comprehensive test of the generate-test-data endpoint
"""
import sys
import os

# Get project root directory
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(project_root)
sys.path.insert(0, 'backend')

from flask import Flask
from flask_cors import CORS
from routes.dev_routes import dev_bp
import json

# Create test app
app = Flask(__name__)
CORS(app)
app.register_blueprint(dev_bp)

# Test the endpoint
with app.test_client() as client:
    print("Testing /dev/generate-test-data endpoint...")
    print("=" * 60)
    
    # Test with 3 days
    response = client.post('/dev/generate-test-data', 
                          json={'days': 3},
                          content_type='application/json')
    
    print(f"Status Code: {response.status_code}")
    
    if response.status_code == 200:
        data = response.get_json()
        print(f"✓ Success!")
        print(f"\nSummary:")
        print(f"  Total events: {data['summary']['total_events']}")
        print(f"  Days covered: {data['summary']['days_covered']}")
        print(f"  Events by type:")
        for event_type, count in data['summary']['events_by_type'].items():
            print(f"    {event_type}: {count}")
    else:
        data = response.get_json()
        print(f"✗ Failed!")
        print(f"Error: {data.get('error', 'Unknown error')}")
        if 'traceback' in data:
            print(f"\nTraceback:")
            print(data['traceback'])

print("\n" + "=" * 60)
print("Test complete!")
