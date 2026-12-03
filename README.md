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
npm ci
npm run dev -- --strictPort
```

On macOS or Linux, use `python3` and `backend/venv/bin/python`. The backend listens on `127.0.0.1:5000` and initializes `backend/events.db` on first launch. Set `TEMPORA_DB_PATH` before startup to use a different local database. If a port is busy, stop the conflicting service or use frontend port 5174. Set `VITE_API_URL` to override the frontend API address during local development.

After `npm run build`, you can open http://127.0.0.1:5000/app with only Flask running. Use **More actions → Backup and restore** to download a full backup or validate and restore one. Tempora saves a recovery copy alongside the database before restoring.

## Verify

```powershell
# Repository root
backend/venv/Scripts/python.exe -m pytest
backend/venv/Scripts/python.exe scripts/benchmark_planning.py --advanced-only

# Frontend
cd frontend
npm run lint
npm run build
npm audit
npx playwright install chromium
npm run test:experience
```

The Python and browser suites use disposable databases. See [Product](PRODUCT.md), [Architecture](ARCHITECTURE.md), and [Repository instructions](AGENTS.md).

## Ownership and contributions

© 2026 TEMPORA Project. All Rights Reserved. The project is public for portfolio purposes. Educational viewing and linking are permitted. Copying, forking, redistribution, commercial use, modification, and derivative works are prohibited without permission from the project owner.

Feedback and review suggestions are welcome through GitHub Issues. External pull requests are closed because this is an academic assignment. Cite referenced concepts and submit your own work.
