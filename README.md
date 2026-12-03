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

After building the frontend, open http://127.0.0.1:5000/app with only Flask running. **More actions** contains the backup and restore workflow and the iCalendar importer and exporter. Tempora saves a recovery copy alongside the database before restoring.

## Verify

```powershell
# Repository root
backend/venv/Scripts/python.exe -m pytest
backend/venv/Scripts/python.exe scripts/benchmark_planning.py --advanced-only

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
