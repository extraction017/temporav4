# Tempora V4 — product

## Intent
A coherent intelligent calendar and automated planning product that helps people fit meaningful work and personal commitments into realistic schedules. Optimize for trustworthy automation, low cognitive load, excellent interaction quality and sustainable planning rather than feature count.

## Existing product hypotheses
The V3 public README describes fixed appointments, recurring habits, flexible deadline-based tasks, conflict prevention, preferred time windows, breaks, sleep/work preferences, health and productivity scores, recommendations and weekly analytics. These are hypotheses to verify in code and runtime, not requirements to preserve. Evidence-based schedule sustainability may be a differentiator; validate the research and avoid unsupported health claims or false precision.

## Market research and decisions
At the start of the overhaul, investigate current smart scheduling products (Motion, Reclaim, Sunsama, Akiflow, Structured and emerging alternatives), official product materials and recent user feedback. Examine actual workflows, unmet needs, pain points, pricing/positioning where relevant and high-quality interface patterns. Separate verified findings from marketing and assumptions. Record only concise actionable conclusions with source links and dates in this section; no separate report. Do not blindly copy competitors.
Verified on 2026-11-29: leading smart calendars converge on a primary weekly timeline with task capture and explicit confirmation of consequential rescheduling. Motion emphasizes autopilot and a work-suite model; Reclaim emphasizes calendar-first optimization with preview/approval; Sunsama/Akiflow emphasize a calmer daily planning ritual and user-controlled placement. The actionable conclusion is to reduce Tempora's feature sprawl and make fixed commitments, flexible tasks and an explainable reschedule preview the main workflow, with no unapproved bulk moves.
Fresh primary checks completed on 2026-11-29: Reclaim 2.0 documents preview-and-apply replanning and cascade preview (Reclaim Help, 2026-10-07); Sunsama documents agentic planning with fixed commitments, protected tasks and visible adjustments (Sunsama Daily Planning, accessed 2026-11-29); Akiflow documents Time Slots and explicit replan-confirm workflows (Akiflow Time Slots and Task Planning, 2026-11-13/14). These validate the task-to-calendar and approval model, not a need for scores or dashboards.

Temporary scoring surfaces, development tools and ornamental header integrations are not core planning invariants. V4 keeps scheduling control, conflict safety and undo; it presents recommendations only when they change an actionable user decision.

The workspace combines a compact week view, title-first capture, and a separate review for proposed placements and moves. These choices draw on date navigation in [Notion Calendar](https://www.notion.com/help/notion-calendar-settings), [Things Quick Entry](https://culturedcode.com/things/support/articles/2803569/), and [Sunsama’s plan review](https://help.sunsama.com/docs/usage-guides/daily-planning/).

On 2026-12-02, Reclaim documented split weekday windows and copying hours, and Motion documented duration and deadline constraints. Tempora uses one weekly profile as a hard planning limit and reports deadline shortfalls when demand exceeds it. [Reclaim scheduling hours](https://help.reclaim.ai/en/articles/3600766-set-your-working-meeting-personal-custom-hours) · [Motion scheduling inputs](https://www.usemotion.com/help/time-management/auto-scheduling/reference-auto-scheduling/what-auto-scheduling-considers)

## Product principles
- Evaluate meaningful features as keep, improve, merge, redesign, replace, remove or add. Prefer fewer cohesive workflows and intelligent defaults. Feature removals in the local experimental branch are allowed when evidence supports them and user data is preserved.
- Make scheduling understandable: show why tasks were placed, what cannot fit, and let users lock, override or undo consequential changes. Avoid unnecessary rescheduling and confusing hidden automation.
- Reimagine daily/weekly planning, task capture, recurring commitments, preferences and analytics as connected workflows. Keep analytics only where actionable and credible.
- Design for a modern, distinctive calendar-first experience: clear typography, restrained color, sensible density, keyboard accessibility, responsive layouts, meaningful states and direct manipulation. Avoid generic AI dashboards, excessive cards, badges, gradients and explanatory text.

## Current target decisions
V4 is a calendar-first planning workspace with a persistent task lane. Fixed commitments and locked time are hard anchors. A task may reserve multiple work blocks when splitting is enabled. Task details show how much work remains and let the user report, correct, or plan that work. The planning review shows proposed blocks and unresolved work before the user applies anything. Optional personalization suggests estimates from reported effort and uses recurring time choices to rank equally suitable placements. Scheduling feedback focuses on capacity, deadlines and available time.

Weekly statistics show planned time, confirmed completion and actual effort dated by its work block. When a completion report includes additional effort, the completion week lists it separately as undated. A task total below its block reports is flagged for correction. Current-work and project summaries include blocked and invalidated allocations alongside unallocated effort.

The task lane owns task capture, requirements, progress and completion. A task can reserve one uninterrupted block or several independently lockable blocks. Task details show remaining effort, allocated time and work reports. The user can mark a missed block or record work with duration left unknown. Automatic changes remain proposals until applied.

The task lane has an inbox for quick capture and opens task details on demand. The planning review replaces the task list while active, and only a requested preview draws proposals on the calendar. Preview can propose new allocations alongside movements of existing unlocked work, including split blocks and dependency chains. Recovery includes affected successors and unfinished prerequisites. Apply remains an explicit approval boundary. Completing, cancelling and removing an allocation are distinct actions.

Weekly availability defines when flexible work can fit. Each weekday supports multiple windows or none. The review shows open time, demand and deadline pressure using the same intervals the planner evaluates. It distinguishes shortfall, fragmentation and bounded search, and offers a second plan when keeping existing times changes which work fits.
