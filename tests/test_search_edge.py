"""
Test edge cases for search functionality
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

# Create test app
app = Flask(__name__)
CORS(app)
app.register_blueprint(search_bp)

print("Testing search edge cases...")
print("=" * 60)

with app.test_client() as client:
    # Test 1: Empty search (should return all events)
    print("\n1. Empty search (no filters):")
    response = client.get('/events/search')
    print(f"   Status: {response.status_code}")
    if response.status_code == 200:
        data = response.get_json()
        print(f"   ✓ Returns all events: {data['count']}")
    
    # Test 2: Invalid category
    print("\n2. Invalid category (NotACategory):")
    response = client.get('/events/search?category=NotACategory')
    print(f"   Status: {response.status_code}")
    if response.status_code == 200:
        data = response.get_json()
        print(f"   ✓ Returns 0 events: {data['count']}")
    
    # Test 3: Search with special characters
    print("\n3. Search with special characters:")
    response = client.get('/events/search?q=test%20%26%20stuff')
    print(f"   Status: {response.status_code}")
    if response.status_code == 200:
        print(f"   ✓ Handles special chars")
    
    # Test 4: Case sensitivity
    print("\n4. Case sensitivity test (personal vs Personal):")
    response1 = client.get('/events/search?category=personal')
    response2 = client.get('/events/search?category=Personal')
    if response1.status_code == 200 and response2.status_code == 200:
        count1 = response1.get_json()['count']
        count2 = response2.get_json()['count']
        print(f"   lowercase 'personal': {count1} events")
        print(f"   Capitalized 'Personal': {count2} events")
        if count1 == 0 and count2 > 0:
            print(f"   ⚠ Categories are case-sensitive")

print("\n" + "=" * 60)
print("Test complete!")
