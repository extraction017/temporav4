# Tempora V4 product

Tempora helps one person fit flexible work around real commitments. The calendar is the primary workspace for planning, doing and reviewing work. `v4.0-alpha.7` completes the planned Alpha phase. Beta starts with evaluating these workflows on real calendars.

## Implemented in Alpha.7

### Capture and organize

The calendar offers day, week, month and agenda views, with the agenda opening by default on narrow screens. Optional first-run setup covers availability, sleep, planning settings, workload limits and personalization. It can be reopened from Preferences.

Capture a task by title and add an estimate, deadline, priority and project as needed. Quick capture can suggest fields from phrases such as `30m`, `90m tomorrow` and `by Friday`. A task owns its lifecycle, prerequisites and remaining effort. Calendar blocks represent scheduled work and its reported outcomes. The task lane supports search, filters, selected-task planning and undoable bulk priority changes.

Projects group tasks and can set an upper deadline, track milestones and pause new placements. Dependencies let one task wait for another. Fixed commitments can repeat, and flexible recurrence defines daily, weekly or monthly windows for work the planner can place.

### Plan and recover

Set weekday availability, sleep hours, transition buffers and daily workload limits. Fixed commitments can fall outside available work hours. Tempora proposes complete placements for outstanding work within the selected planning window, using a single block or several if a task allows splitting. Deadline and priority coverage guide the search, with a preference for keeping existing times where possible.

Preview placements, moves, alternatives and unresolved work before applying a plan. Lock blocks to protect their time. When missed work, a changed commitment or another constraint disrupts the calendar, review what needs attention and plan the work again, either across the calendar or around selected tasks. The search is bounded and may leave tasks unresolved.

### Work and review

Run one focus session for an open task or a started block. The backend tracks the timer while the local process runs. Review any interruption and confirm or correct actual effort before it affects the task. Unreported elapsed blocks remain unconfirmed. Daily and weekly reviews show planned and reported work, capacity with buffers and workload limits, deadlines and disruptions.

Optional personalization learns from eligible effort reports and scheduling choices on the device. It can suggest an estimate or a typical block length and use learned timing preferences to refine equally scored placements. Users control whether learning is enabled and can reset its evidence without deleting their calendar history. Alpha evaluation used synthetic scenarios. Beta will assess how suggestions and placements perform with real use.

Optional in-app reminders cover upcoming commitments and work blocks, deadlines, unconfirmed work and disruptions. The visible workspace shows reminders during permitted hours and hides event titles by default.

### Keep and exchange data

The portable Windows x64 app runs in a browser against a local SQLite database. It works offline and stores personal data separately from the extracted files. JSON backups can be validated before restore, and Tempora saves a SQLite recovery copy before replacing the calendar. iCalendar export shares commitments and work blocks over a date range. Import previews fixed events, all-day entries and supported recurrence and reports conflicts before apply. See [Backups and recovery](README.md#backups-and-recovery).

## Beta and release direction

| Milestone | Focus |
| --- | --- |
| Beta.1 | Real-world usability and reliability |
| Beta.2 | Empirical adaptive learning calibration |
| Beta.3 | Stabilization and release preparation |
| V4.0 | Stable local-first release |
| Future versions | Optional connected experience |

Alpha.7 uses Europe/Berlin time and remains a single-user workspace. Beta evaluation focuses on how people capture work, manage overload, recover after disruptions and judge suggestions in daily use. Local data ownership and offline operation remain the foundation. Future online functionality, such as synchronization, is an option to evaluate once the local experience is stable.
