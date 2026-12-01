# Tempora V4 — architecture

## Baseline and decisions
V3 has separate frontend and backend directories. Its public README references React and Python; actual versions, frameworks, data persistence, runtime behavior and existing architecture must be verified from the checkout. The previous architecture document should be read from Git history before discarding useful information. Do not treat legacy documentation as proof of implementation.

## Modernization
Inspect manifests, lockfiles, build scripts, deprecated APIs, unsupported packages, security issues, state duplication, styling and component architecture. Consult current official documentation and migration guides. Keep sound dependencies; replace unsuitable ones based on evidence. Favor incremental replacement or targeted rewrites over indiscriminate rewrites. Record only durable architecture decisions here, updating affected sections in place.

## Calendar UI decision
Evaluate retaining FullCalendar, a hybrid, another maintained library and a custom UI. Verify installed version and actual use. Compare real interaction requirements, drag/drop, resizing, overlaps, timezone/DST, recurrence, keyboard accessibility, responsiveness, performance, licensing, migration and maintenance. If uncertain, build a small runnable proof of concept in the application/test environment, then choose and remove discarded prototypes. Do not reinvent proven date primitives merely to own rendering. Decision pending actual inspection.

Decision as of 2026-11-29: replace FullCalendar v6 with the official FullCalendar v7 React package. FullCalendar remains justified for proven date primitives and interactions, but the v7 migration removes plugin fragmentation and uses Temporal-compatible rendering. Scheduling policy remains outside the UI and domain invariants remain in Python. Reassess alternatives only if custom recurrence/timezone workflows outgrow FullCalendar.

## Domain invariants
Separate scheduling logic from rendering and persistence where justified. Define hard constraints versus soft preferences; distinguish fixed commitments from flexible work and recurrence. Preserve task identity and duration, respect locked events and availability, and expose infeasible outcomes rather than silently violating hard constraints. Define interval boundaries, timezone/DST semantics and conflict rules consistently. Favor deterministic, reproducible scheduling and a coherent constraint model over ad hoc repair chains. Handle external failures, concurrency and untrusted inputs explicitly. Avoid gratuitous abstractions and duplicate business logic.

Recurring occurrences share an explicit series identity. Multi-occurrence creation, updates, deletion and their undo history are committed atomically; legacy occurrences without an identity are never grouped by matching descriptive fields.

Tasks are durable records in `tasks`, independent of calendar allocations. An open task may have no allocation; a scheduled task has at most one floating event allocation linked by `events.task_id`. Completion and cancellation preserve task identity, record durable task history, and remove future allocations. Reopening never recreates an allocation implicitly.

`DatabaseManager.init_db()` adds the task tables and links legacy floating events transactionally and idempotently. Existing event rows, locks, fixed events, recurring events and event history remain intact; task history is separate from the bounded undo history.

Adaptive planning uses one simulation model: fixed, recurring and locked events are immutable anchors; floating tasks are ordered by priority-adjusted deadline pressure and placed into conflict-free work blocks. Candidate quality combines deadline slack, priority, daily load, protected buffers and stability of an existing slot. Preview and apply are separate operations. Apply revalidates task identity, lock state, interval validity and conflicts, including conflicts between proposed moves, before an atomic database update.

Shared floating-task feasibility is authoritative in `backend/scheduling/core.py`. Initial placement, replanning and recurring slot discovery use its work-hour, sleep, occupancy, deadline, earliest-start and grid-rounding semantics; recurring expansion retains its own occurrence-series lifecycle.

Scheduling timestamps use Europe/Berlin local wall time for persistence and display. Candidate generation skips nonexistent local starts and rejects allocations whose start or end is ambiguous, because persisted wall timestamps do not retain the repeated-hour fold; offset-aware inputs retain their represented instant for bounds and conflict comparisons. Task durations and interval overlap use elapsed UTC time, while recurring occurrences retain their local wall-clock semantics.

## Data and verification
Protect existing data with compatible or reversible migrations; use disposable local test data during overhaul. Establish a build/test baseline and verify representative scheduling invariants, boundary conditions and user workflows. For UI changes, inspect rendered results and test actual interactions when possible. Record only enduring system boundaries and invariants here, not progress or test logs.
