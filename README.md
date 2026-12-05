# Tempora

Tempora is an adaptive personal calendar that organizes tasks, commitments and available time into practical schedules. This local, single-user Alpha.7 release is an academic portfolio project for initial evaluation.

- Schedule fixed and recurring commitments and plan flexible tasks around them.
- Split work into blocks, group tasks into projects, and track dependencies, remaining effort and reported progress.
- Set availability by weekday, protect sleep and limit the amount of work planned each day.
- Preview new placements and changes to existing work before applying them. Lock blocks to keep their times and undo supported changes.
- Review weekly planned and reported time. Optional personalization uses eligible local reports and scheduling choices.

## Run the Windows release

Extract the entire Windows x64 ZIP into a folder you can keep. Double-click `Tempora.exe` to open the calendar in your default browser. A browser is the only separate runtime requirement. Scheduling, focus, reminders, statistics and optional learning work on the local machine. Times use Europe/Berlin.

Tempora listens at `127.0.0.1:47821`. Closing the browser tab leaves it running. Launch the same executable again to open the workspace, or choose **More actions → Application and exit → Exit Tempora** to stop it. If the port is occupied by a different program, Tempora displays a startup error. The application details show data and log locations.

Focus keeps timing while the local process runs, even with the workspace closed. Windows sleep is excluded. A normal exit pauses and saves the timer. After an unexpected exit, Focus shows the last saved measurement and the gap for review before you confirm actual effort.

The default user-data location is `%LOCALAPPDATA%\Tempora`. It holds `calendar.sqlite3`, recovery copies, local workspace settings in SQLite, and bounded logs in `logs\tempora.log`. Installation files and data are separate. To upgrade, exit Tempora and extract the newer ZIP into a new folder. Open the newer executable and check your calendar before removing the old folder. To uninstall, exit and delete the extracted folder. Personal data remains unless you explicitly remove the data folder.

The ZIP is unsigned. Windows may show a publisher warning. The accompanying SHA-256 file lets you check ZIP integrity with `Get-FileHash <zip-filename> -Algorithm SHA256`. Obtain releases and checksums from a trusted source. Only Windows x64 is packaged. The local server is reachable exclusively from its own machine.

## Develop locally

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

### Build a portable release

On Windows x64, use Python 3.15.2 and Node.js 22.12 or newer. From the repository root, install the locked packaging dependencies in a dedicated environment and the npm lockfile in the frontend.

```powershell
python -m venv .temp/release-venv
.temp/release-venv/Scripts/python.exe -m pip install -r scripts/requirements-release.txt
Push-Location frontend
npm.cmd ci
Pop-Location
.temp/release-venv/Scripts/python.exe scripts/build_release.py
.temp/release-venv/Scripts/python.exe scripts/smoke_release.py --browser
```

The build produces `dist/Tempora-4.0-alpha.7-windows-x64.zip` and its `.sha256` file. The archive includes Python, backend dependencies, schema, timezone data, frontend, release metadata and third-party notices. Local verification uses a disposable profile under `dist`. The `--browser` check requires Playwright Chromium, which can be installed from the frontend with `npx.cmd playwright install chromium`. `TEMPORA_DATA_DIR` and `TEMPORA_DB_PATH` accept absolute overrides for isolated development and verification.

## Backups and recovery

- **Download backup** produces a JSON archive with the calendar, tasks, preferences, templates and learning history. Upload and download each have a 16 MiB limit. A larger calendar needs a SQLite backup. Stop Tempora and copy the database when no journal, WAL or SHM sidecar remains, or use SQLite's backup API to capture a consistent copy. [SQLite backup API](https://sqlite.org/backup.html)
- Before changing an existing database's schema, Tempora saves a verified `tempora-before-migration-*.sqlite3` file alongside it. Before applying a JSON restore, it saves a separate `tempora-before-restore-*.sqlite3` file there. These SQLite copies include the full calendar and have no JSON size limit. They require free disk space.
- Alpha.7 exports archive version 4, including confirmed effort outside planned blocks. Versions 2 and 3 can still be restored. Version 2 restore skips retired score and goal entries. Workspace setup and reminder preferences stay in the local database, and restoring a calendar clears active focus and reminder delivery history.
- To transfer a development calendar, download a backup from the development workspace and validate it in the packaged workspace. Check the destination calendar before confirming replacement. The development database stays in its original location.

To recover when Tempora cannot start, stop the application and keep the original database and any sidecars together. Copy the appropriate SQLite snapshot to a new filename and start Tempora against that copy using `TEMPORA_DB_PATH`. Close the release and any development server before pointing another runtime at a database. Schema 5 migrates Alpha.6 and earlier Alpha.7 databases. Use the matching Tempora version to open a recovery snapshot with its original schema. The commands below assume you have already copied the snapshot to `backend/events-recovered.sqlite3`.

```powershell
$env:TEMPORA_DB_PATH = (Resolve-Path backend/events-recovered.sqlite3).Path
backend/venv/Scripts/python.exe backend/app.py
```

## Verify

```powershell
# Repository root
backend/venv/Scripts/python.exe -m pytest
backend/venv/Scripts/python.exe scripts/benchmark_planning.py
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
