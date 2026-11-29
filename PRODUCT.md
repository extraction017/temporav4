# Tempora V4 — product

## Intent
A coherent intelligent calendar and automated planning product that helps people fit meaningful work and personal commitments into realistic schedules. Optimize for trustworthy automation, low cognitive load, excellent interaction quality and sustainable planning rather than feature count.

## Existing product hypotheses
The V3 public README describes fixed appointments, recurring habits, flexible deadline-based tasks, conflict prevention, preferred time windows, breaks, sleep/work preferences, health and productivity scores, recommendations and weekly analytics. These are hypotheses to verify in code and runtime, not requirements to preserve. Evidence-based schedule sustainability may be a differentiator; validate the research and avoid unsupported health claims or false precision.

## Market research and decisions
At the start of the overhaul, investigate current smart scheduling products (Motion, Reclaim, Sunsama, Akiflow, Structured and emerging alternatives), official product materials and recent user feedback. Examine actual workflows, unmet needs, pain points, pricing/positioning where relevant and high-quality interface patterns. Separate verified findings from marketing and assumptions. Record only concise actionable conclusions with source links and dates in this section; no separate report. Do not blindly copy competitors.
Verified on 2026-11-29: leading smart calendars converge on a primary weekly timeline with task capture and explicit confirmation of consequential rescheduling. Motion emphasizes autopilot and a work-suite model; Reclaim emphasizes calendar-first optimization with preview/approval; Sunsama/Akiflow emphasize a calmer daily planning ritual and user-controlled placement. The actionable conclusion is to reduce Tempora's feature sprawl and make fixed commitments, flexible tasks and an explainable reschedule preview the main workflow, with no unapproved bulk moves.

Temporary scoring surfaces, development tools and ornamental header integrations are not core planning invariants. V4 keeps scheduling control, conflict safety and undo; it presents recommendations only when they change an actionable user decision.

## Product principles
- Evaluate meaningful features as keep, improve, merge, redesign, replace, remove or add. Prefer fewer cohesive workflows and intelligent defaults. Feature removals in the local experimental branch are allowed when evidence supports them and user data is preserved.
- Make scheduling understandable: show why tasks were placed, what cannot fit, and let users lock, override or undo consequential changes. Avoid unnecessary rescheduling and confusing hidden automation.
- Reimagine daily/weekly planning, task capture, recurring commitments, preferences and analytics as connected workflows. Keep analytics only where actionable and credible.
- Design for a modern, distinctive calendar-first experience: clear typography, restrained color, sensible density, keyboard accessibility, responsive layouts, meaningful states and direct manipulation. Avoid generic AI dashboards, excessive cards, badges, gradients and explanatory text.

## Current target decisions
Not yet established. Update this section in place after research and repository inspection with only the consequential product choices. Then implement; do not create a persistent backlog.
