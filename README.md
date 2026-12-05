# Tempora

Tempora is a local-first personal calendar that helps you fit flexible work around fixed commitments. Its planner proposes when to work, shows what can fit and helps you recover when plans change. You review each proposal before applying it.

A task is the authoritative record for its estimate, remaining effort and progress. Its calendar blocks reserve time and record individual outcomes, so moving a block does not change the estimate. Optional local personalization uses eligible effort reports and scheduling choices to suggest estimates and refine future placements.

`v4.0-alpha.7` is the final planned Alpha milestone and the baseline for real-world Beta evaluation. Tempora runs for one user. Your calendar, task history and learning data stay on your machine, and you control your backups.

## Run the portable Windows app

1. Check [GitHub Releases](https://github.com/extraction017/temporav4/releases) for `Tempora-4.0-alpha.7-windows-x64.zip`. The Alpha.7 tag currently provides source archives only. When the portable ZIP is available, download it and compare the result of `Get-FileHash -LiteralPath 'Tempora-4.0-alpha.7-windows-x64.zip' -Algorithm SHA256` with the published `.sha256` file.
2. Extract the entire ZIP into a folder you can keep. Open `Tempora.exe` from the extracted folder. The bundle includes its runtime and opens `http://127.0.0.1:47821/app` in your default browser. Windows may show a publisher warning because the executable is unsigned.
3. To stop Tempora, choose **More actions → Application and exit → Exit Tempora**. Closing the tab leaves the local server running. Open `Tempora.exe` again to reopen the workspace. If another program is using the port, Tempora displays a startup error.
4. To update, back up your calendar, exit Tempora and extract the newer ZIP into a separate folder. Open the newer executable and check your calendar before removing the old folder. To uninstall, exit and delete the extracted folder. Your calendar stays in the user-data folder.

Tempora packages Windows x64 only and uses Europe/Berlin time. Reminders appear inside a visible workspace tab. Account-based services, synchronization, native notifications and PWA installation are deferred. Real-world scheduling and personalization, independent clean-machine verification and physical suspend/resume testing remain part of Beta evaluation. See [Product and Beta direction](PRODUCT.md).

## Backups and recovery

The portable app keeps `calendar.sqlite3` and recovery copies in `%LOCALAPPDATA%\Tempora`, with rotating logs in `logs\tempora.log`. **Application and exit** shows the data and database locations. This folder is separate from the extracted application.

- Use **More actions → Backup and restore → Download backup** and keep a copy in a separate location. To restore, validate the JSON file and review the confirmation before replacing the current calendar. Alpha.7 writes archive version 4 and reads versions 2–4. The archive includes calendar history, planning preferences and learning data. Restore clears any active focus session and reminder delivery history. Onboarding, reminder settings and browser preferences stay with the destination.
- JSON uploads and downloads are limited to 16 MiB. For a full SQLite backup or a larger calendar, exit Tempora and copy the database after SQLite sidecars have cleared, or use the [SQLite Online Backup API](https://sqlite.org/backup.html).
- Tempora saves verified `tempora-before-migration-*.sqlite3` and `tempora-before-restore-*.sqlite3` recovery copies beside the active database before changing an existing schema or applying a JSON restore. If startup fails, keep the original database and any sidecars together. Copy the appropriate recovery snapshot to a new filename and open the copy with the matching Tempora version by setting `TEMPORA_DB_PATH` to its absolute path. Close other Tempora runtimes before opening the copy.
- To move a development calendar into the portable app, export a JSON backup in development and validate it in the packaged workspace before confirming restore.

## Develop and verify

Use Python 3.11 or newer and Node.js 22.12 or newer with npm. From the repository root in PowerShell, start Flask.

```powershell
python -m venv backend/venv
backend/venv/Scripts/python.exe -m pip install -r backend/requirements.txt
backend/venv/Scripts/python.exe backend/app.py
```

In a second terminal, start Vite from `frontend` and open `http://localhost:5173`.

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Flask uses `127.0.0.1:5000` and `backend/events.db` by default. Set `TEMPORA_DB_PATH` to an absolute path for a separate local calendar. Vite also supports `npm.cmd run dev -- --port 5174`. After building the frontend, Flask can serve the workspace directly at `http://127.0.0.1:5000/app`. On macOS or Linux, use `python3`, `backend/venv/bin/python` and `npm`.

From the repository root, run the Python suite and planning benchmark, then build and test the frontend. The automated suites and benchmark use disposable databases.

```powershell
backend/venv/Scripts/python.exe -m pytest
backend/venv/Scripts/python.exe scripts/benchmark_planning.py
cd frontend
npm.cmd run lint
npm.cmd run build
npx.cmd playwright install chromium
$env:TEMPORA_TEST_BUILT_UI = '1'
npm.cmd run test:experience
```

Run `npm.cmd audit` in `frontend`. If `pip-audit` is installed in the backend environment, run `backend/venv/Scripts/python.exe -m pip_audit` from the root.

### Build the Windows ZIP

On Windows x64, use CPython 3.15.2 and install the frontend dependencies and Playwright Chromium as above. From the repository root, use the locked packaging dependencies.

```powershell
python -m venv .temp/release-venv
.temp/release-venv/Scripts/python.exe -m pip install -r scripts/requirements-release.txt
.temp/release-venv/Scripts/python.exe scripts/build_release.py
.temp/release-venv/Scripts/python.exe scripts/smoke_release.py --browser
```

The build writes `dist/Tempora-4.0-alpha.7-windows-x64.zip` and its `.sha256` file. The smoke check verifies the checksum and exercises the extracted build using disposable profiles under `dist`. For manual verification, `TEMPORA_DATA_DIR` and `TEMPORA_DB_PATH` accept absolute overrides. See [Architecture](ARCHITECTURE.md) and [Repository instructions](AGENTS.md).

## Ownership and contributions

© 2026 TEMPORA Project. All Rights Reserved. The project is public for portfolio purposes. Educational viewing and linking are permitted. Copying, forking, redistribution, commercial use, modification, and derivative works are prohibited without permission from the project owner.

Feedback and review suggestions are welcome through GitHub Issues. External pull requests are closed because this is an academic assignment. Cite referenced concepts and submit your own work.
