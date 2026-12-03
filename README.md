# Tempora

Tempora is an adaptive personal calendar that organizes tasks, commitments and available time into practical schedules. It is a local, single-user alpha and an academic portfolio project.

- Schedule fixed and recurring commitments and plan flexible tasks around them.
- Split work into blocks, group tasks into projects, and track dependencies, remaining effort and reported progress.
- Set availability by weekday, protect sleep and limit the amount of work planned each day.
- Preview new placements and changes to existing work before applying them. Lock blocks to keep their times and undo supported changes.
- Review weekly planned and reported time. Optional personalization uses eligible local reports and scheduling choices.

## Run locally

Use Python 3.11 or newer and Node.js 22.12 or newer with npm. From the repository root, create a backend environment and start Flask. These commands use PowerShell.

```powershell
python -m venv backend/venv
backend/venv/Scripts/python.exe -m pip install -r backend/requirements.txt
backend/venv/Scripts/python.exe backend/app.py
```

In a second terminal, start Vite and open http://localhost:5173.

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

On macOS or Linux, use `python3`, `backend/venv/bin/python` and `npm`. Flask listens on `127.0.0.1:5000` and initializes `backend/events.db` on first launch. Set `TEMPORA_DB_PATH` before startup to use a different local database. If Vite's port is busy, use `npm.cmd run dev -- --port 5174`.

After building the frontend, open http://127.0.0.1:5000/app with only Flask running. **More actions** contains backup, restore, and iCalendar exchange.

## Backups and recovery

- **Download backup** produces a JSON archive with the calendar, tasks, preferences, templates and learning history. Upload and download each have a 16 MiB limit. A larger calendar needs a SQLite backup. Stop Tempora and copy the database when no journal, WAL or SHM sidecar remains, or use SQLite's backup API to capture a consistent copy. [SQLite backup API](https://sqlite.org/backup.html)
- Before changing an existing database's schema, Tempora saves a verified `tempora-before-migration-*.sqlite3` file alongside it. Before applying a JSON restore, it saves a separate `tempora-before-restore-*.sqlite3` file there. These SQLite copies include the full calendar and have no JSON size limit. They require free disk space.
- Downloadable archives from Alpha.6 backup version 2 still restore calendar and learning data. Import skips the retired health scores, productivity scores and goals. The original JSON and any pre-migration SQLite copy retain those records. Keep either file if you want to inspect them later.

To recover when Tempora cannot start, stop its backend and keep the original database and any sidecars together. Copy the appropriate SQLite snapshot to a new filename and start Tempora against that copy. If the migration still fails, use the Tempora revision that could open the snapshot, such as `4b92b27` for a version 2 database. The commands below assume you have already copied the snapshot to `backend/events-recovered.sqlite3`.

```powershell
$env:TEMPORA_DB_PATH = (Resolve-Path backend/events-recovered.sqlite3).Path
backend/venv/Scripts/python.exe backend/app.py
```

## Verify

```powershell
# Repository root
backend/venv/Scripts/python.exe -m pytest
backend/venv/Scripts/python.exe scripts/benchmark_planning.py --advanced-only
# Run pip-audit from the backend environment if installed.
backend/venv/Scripts/python.exe -m pip_audit

# Frontend
cd frontend
npm.cmd run lint
npm.cmd run build
npm.cmd audit
npx.cmd playwright install chromium
$env:TEMPORA_TEST_BUILT_UI = '1'
npm.cmd run test:experience
```

The Python and browser suites use disposable databases. See [Product](PRODUCT.md), [Architecture](ARCHITECTURE.md), and [Repository instructions](AGENTS.md).

## Ownership and contributions

© 2026 TEMPORA Project. All Rights Reserved. The project is public for portfolio purposes. Educational viewing and linking are permitted. Copying, forking, redistribution, commercial use, modification, and derivative works are prohibited without permission from the project owner.

Feedback and review suggestions are welcome through GitHub Issues. External pull requests are closed because this is an academic assignment. Cite referenced concepts and submit your own work.
