# Tempora V4 — architecture

## Baseline and decisions
V3 has separate frontend and backend directories. Its public README references React and Python; actual versions, frameworks, data persistence, runtime behavior and existing architecture must be verified from the checkout. The previous architecture document should be read from Git history before discarding useful information. Do not treat legacy documentation as proof of implementation.

## Modernization
Inspect manifests, lockfiles, build scripts, deprecated APIs, unsupported packages, security issues, state duplication, styling and component architecture. Consult current official documentation and migration guides. Keep sound dependencies; replace unsuitable ones based on evidence. Favor incremental replacement or targeted rewrites over indiscriminate rewrites. Record only durable architecture decisions here, updating affected sections in place.

## Calendar UI decision
Evaluate retaining FullCalendar, a hybrid, another maintained library and a custom UI. Verify installed version and actual use. Compare real interaction requirements, drag/drop, resizing, overlaps, timezone/DST, recurrence, keyboard accessibility, responsiveness, performance, licensing, migration and maintenance. If uncertain, build a small runnable proof of concept in the application/test environment, then choose and remove discarded prototypes. Do not reinvent proven date primitives merely to own rendering. Decision pending actual inspection.

Decision as of 2026-11-29: replace FullCalendar v6 with the official FullCalendar v7 React package. FullCalendar remains justified for proven date primitives and interactions, but the v7 migration removes plugin fragmentation and uses Temporal-compatible rendering. Scheduling policy remains outside the UI and domain invariants remain in Python. Reassess alternatives only if custom recurrence/timezone workflows outgrow FullCalendar.

The React workspace uses shared theme tokens and native dialogs. The task lane and calendar use the same task editor. A plan preview belongs to the event snapshot that produced it and is visible only during plan review. FullCalendar renders proposals as non-interactive overlays beside persisted events.

## Domain invariants
Separate scheduling logic from rendering and persistence where justified. Define hard constraints versus soft preferences; distinguish fixed commitments from flexible work and recurrence. Preserve task identity and duration, respect locked events and availability, and expose infeasible outcomes rather than silently violating hard constraints. Define interval boundaries, timezone/DST semantics and conflict rules consistently. Favor deterministic, reproducible scheduling and a coherent constraint model over ad hoc repair chains. Handle external failures, concurrency and untrusted inputs explicitly. Avoid gratuitous abstractions and duplicate business logic.

Recurring occurrences share an explicit series identity. Multi-occurrence creation, updates, deletion and their undo history are committed atomically; legacy occurrences without an identity are never grouped by matching descriptive fields.

Tasks are durable records in `tasks`, independent of calendar allocations. An open task may have no allocation; a scheduled task has at most one floating event allocation linked by `events.task_id`. Completion and cancellation preserve task identity, record durable task history, and remove future allocations. Reopening never recreates an allocation implicitly.

`DatabaseManager.init_db()` applies schema changes and links legacy floating events in one write transaction. Existing event identities and historical facts survive migration. Task facts remain separate from the bounded undo history. Undo uses database operation order, and the calendar submits the ID it saw so a stale request cannot undo a newer action.

The planner generates feasible placements against fixed, recurring, locked and in-progress anchors once per preview. It seeds a feasible schedule using scarcity, priority and existing allocations, then searches alternate placements within a deterministic evaluation budget. Interval masks include the exact endpoints of previously accepted off-grid allocations. Leaving an existing allocation unresolved reserves its original time. The objective compares high-, medium- and low-priority coverage in that order, then deadline rank within each priority, days moved, number of changes, elapsed movement and preferred start windows.

Preview computation runs against a schedule snapshot outside the read transaction. A second search pins valid allocations when the primary result reuses an existing time. The review offers that result only when it moves fewer allocations and fits different work. Both proposals bind their exact timings and horizon to the same snapshot. Apply revalidates the selected changes, planning horizon, snapshot, task identity, lock state, temporal validity and conflicts before an atomic update, then invalidates proposals from that snapshot.

Shared floating-task feasibility is authoritative in `backend/scheduling/core.py`. Initial placement, replanning and recurring slot discovery intersect weekday availability, sleep, task bounds and the union of occupied intervals. Automatic starts follow the scheduling grid. Manual task times may be off-grid and still require a valid uninterrupted interval. Fixed commitments can be placed outside availability.

The singleton `scheduling_preferences` row owns the Monday-to-Sunday list of daily windows, sleep and scheduling interval. Initialization adds this row with weekday defaults alongside existing calendar and task data. An older development database starts with the new defaults and can be configured in Preferences, without a database reset.

Capacity projects local windows onto elapsed time, subtracts the union of commitments and protected work, and reports daily, weekly and horizon totals. A deadline shortfall compares demand contained in a time window with its free minutes. The deficit is a lower bound that allows flexible work to move. A complete assignment demonstrates that the full workload fits. The preview also tracks uninterrupted gaps, valid grid starts and work left out by the bounded search.

Scheduling timestamps use Europe/Berlin local wall time for persistence and display. Candidate generation skips nonexistent local starts and rejects allocations whose start or end is ambiguous, because persisted wall timestamps do not retain the repeated-hour fold; offset-aware inputs retain their represented instant for bounds and conflict comparisons. Task durations and interval overlap use elapsed UTC time, while recurring occurrences retain their local wall-clock semantics.

## Data and verification
For local development, create a Python virtual environment, install `backend/requirements.txt`, and run `python backend/app.py` from the repository root. Start the frontend with `npm ci` and `npm run dev` in `frontend/`. Flask initializes the schema on startup and binds to `127.0.0.1:5000`. Set `TEMPORA_DB_PATH` before startup to use a disposable SQLite database, and set `VITE_API_URL` when the frontend needs a different API URL.

Run `python -m pytest` from the repository root with the backend environment. The fixtures refuse to open the application database. Run `python scripts/benchmark_planning.py` to measure the preview API against disposable calendars using the Alpha.3.2 hours for comparison. Add `--weekday-defaults` to measure the current defaults.

Run `npm run test:experience` in `frontend/` with Playwright Chromium installed and the backend virtual environment available. The test starts both services on loopback and uses a fresh SQLite file for each run.
