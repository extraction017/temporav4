# Test Scripts

Manual test scripts for TEMPORA functionality.

## Test Scripts

### API Endpoint Tests

**`test_endpoint.py`**
- Tests the `/dev/generate-test-data` endpoint
- Verifies test data generation via API
- Uses Flask test client
```powershell
python tests/test_endpoint.py
```

**`test_generation.py`**
- Tests event generation logic directly
- Validates fixed, floating, and recurring event creation
- Bypasses API layer for direct function testing
```powershell
python tests/test_generation.py
```

### Search Tests

**`test_search.py`**
- Tests event search functionality
- Validates full-text search across titles, categories, notes
```powershell
python tests/test_search.py
```

**`test_search_edge.py`**
- Edge case testing for search functionality
- Tests empty queries, special characters, etc.
```powershell
python tests/test_search_edge.py
```

## Running Tests

All tests should be run from the project root:
```powershell
cd C:\Users\Maker\Documents\temporav3
python tests/<test_name>.py
```

**Note:** These are manual integration tests. For unit tests, see `backend/tests/`.

## Backend Unit Tests

For automated unit tests with pytest:
```powershell
cd backend
python -m pytest tests/
```
