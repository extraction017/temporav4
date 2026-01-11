"""
Test the search functionality
"""
import sys
import os

# Get project root directory
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(project_root)
sys.path.insert(0, 'backend')

from flask import Flask
from flask_cors import CORS
from routes.search_routes import search_bp
import json

# Create test app
app = Flask(__name__)
CORS(app)
app.register_blueprint(search_bp)

print("Testing /events/search endpoint...")
print("=" * 60)

with app.test_client() as client:
    # Test 1: Search by category
    print("\n1. Testing category filter (Personal):")
    response = client.get('/events/search?category=Personal')
    print(f"   Status Code: {response.status_code}")
    
    if response.status_code == 200:
        data = response.get_json()
        print(f"   ✓ Success! Found {data['count']} events")
        if data['events']:
            print(f"   Sample: {data['events'][0]['title']} - {data['events'][0]['category']}")
    else:
        data = response.get_json()
        print(f"   ✗ Failed: {data.get('message', 'Unknown error')}")
    
    # Test 2: Search by priority
    print("\n2. Testing priority filter (high):")
    response = client.get('/events/search?priority=high')
    print(f"   Status Code: {response.status_code}")
    
    if response.status_code == 200:
        data = response.get_json()
        print(f"   ✓ Success! Found {data['count']} events")
        if data['events']:
            print(f"   Sample: {data['events'][0]['title']} - {data['events'][0]['priority']}")
    else:
        data = response.get_json()
        print(f"   ✗ Failed: {data.get('message', 'Unknown error')}")
    
    # Test 3: Text search
    print("\n3. Testing text search (q=break):")
    response = client.get('/events/search?q=break')
    print(f"   Status Code: {response.status_code}")
    
    if response.status_code == 200:
        data = response.get_json()
        print(f"   ✓ Success! Found {data['count']} events")
        if data['events']:
            for event in data['events'][:3]:
                print(f"   - {event['title']}")
    else:
        data = response.get_json()
        print(f"   ✗ Failed: {data.get('message', 'Unknown error')}")
    
    # Test 4: Combined filters
    print("\n4. Testing combined filters (category=Work, priority=high):")
    response = client.get('/events/search?category=Work&priority=high')
    print(f"   Status Code: {response.status_code}")
    
    if response.status_code == 200:
        data = response.get_json()
        print(f"   ✓ Success! Found {data['count']} events")
        if data['events']:
            print(f"   Sample: {data['events'][0]['title']} - {data['events'][0]['category']}/{data['events'][0]['priority']}")
    else:
        data = response.get_json()
        print(f"   ✗ Failed: {data.get('message', 'Unknown error')}")

print("\n" + "=" * 60)
print("Test complete!")
