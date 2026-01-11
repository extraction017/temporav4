# Utility Scripts

Development and maintenance scripts for TEMPORA.

## Scripts

### Database Management

**`init_db.py`**
- Initializes or updates the database schema
- Checks for missing tables and adds them
- Useful for database migrations
```powershell
python scripts/init_db.py
```

**`add_templates_table.py`**
- Migration script to add event_templates table
- Run once when upgrading to v3.0
```powershell
python scripts/add_templates_table.py
```

### Event Verification

**`check_events.py`**
- Quick database inspection
- Shows total event count and sample events
```powershell
python scripts/check_events.py
```

**`verify_events.py`**
- Comprehensive event quality check
- Detects overlapping events
- Validates event structure
```powershell
python scripts/verify_events.py
```

## Usage

All scripts should be run from the project root:
```powershell
cd C:\Users\Maker\Documents\temporav3
python scripts/<script_name>.py
```

Most scripts use `sys.path.insert(0, 'backend')` to import backend modules.
