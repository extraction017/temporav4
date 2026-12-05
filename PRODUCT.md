# Tempora V4 product

Tempora helps one person fit flexible work around real commitments. The calendar remains the primary workspace. Planning turns estimates and availability into proposals the user can inspect, apply and undo.

## Current workflows

- Set weekly availability, sleep, transition time and daily workload limits. Fixed commitments can occur outside available work hours.
- Start with optional setup for weekly availability, sleep, planning settings, workload limits and local personalization. Reopen setup from Preferences.
- Capture tasks by title or add a duration, deadline, priority and project. Explicit suggestions cover `30m`, `90m tomorrow` and `by Friday` in the Europe/Berlin calendar. The task editor handles splitting, prerequisites and progress. Search, filter, plan selected tasks and change their priority in one undoable operation.
- Look through the daily agenda, the next week of work and tasks needing attention. The agenda is the default on narrow screens. Past work without a report stays unconfirmed.
- Plan remaining work as one block or allow splitting. Choose a planning window or select specific tasks. Inspect placements, moves, alternatives and unresolved work in the calendar and planning review. Apply a proposal explicitly. Locked and historical work keeps its time.
- Run one focus session for an open task or a started block. Timing continues while Tempora runs in the background. Review any interruption, confirm actual effort, then update remaining work or complete the task. Elapsed blocks stay unconfirmed until reported. Daily and weekly reviews show effort, buffer-aware capacity, deadlines and disruptions.
- Enable private in-app reminders for upcoming commitments and blocks, deadlines, unconfirmed work and disruptions. Reminders use the workspace tab and honor quiet hours. Personalization remains separately optional.
- Download and validate a JSON calendar backup up to 16 MiB. Restore saves the previous calendar as a SQLite copy alongside the active database. See [Backups and recovery](README.md#backups-and-recovery).
- Export commitments and work blocks to iCalendar by date range. Preview imported appointments, all-day events and supported recurrence before applying. An import with overlapping events or conflicting copies of the same event must be resolved first.

## Boundaries and next work

Tempora is a local, single-user alpha. It uses Europe/Berlin time and prioritizes feasible complete allocations and schedule stability. A bounded search can leave work unresolved. Learning evidence is evaluated synthetically and needs real-world validation.

The portable Windows x64 release uses the default browser. The workspace stays open locally until exited, and reminder delivery requires a visible tab. The next priority is evaluation with real schedules and explicit feedback on capture, planning, recovery and effort estimates. Native notifications, PWA installation, external accounts, synchronization and public deployment are outside this release.

Title-first capture makes deadline review practical across projects. Focus and review controls keep reporting close to the work and the calendar. [Todoist Quick Add](https://www.todoist.com/help/todoist/features/use-task-quick-add-in-todoist-va4Lhpzz) · [Sunsama Focus Mode](https://help.sunsama.com/docs/usage-guides/focus-mode/) · [Sunsama weekly review](https://help.sunsama.com/docs/usage-guides/weekly-objectives/weekly-planning/)
