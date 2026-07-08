# AI Factory Changelog

## 15.0.17

Final Phase 1 patch before 15.1.0. No Phase 2 work, no Agent Architecture —
existing Phase 1 pipeline/architecture kept exactly as-is except where noted.

### Changed
- **Full Pipeline is now the Command Center's default Execution Mode**
  (Planning Only / Development / Review Only / Full Pipeline all remain
  available). Full Pipeline itself is no longer a "Phase 2 preview" stub —
  its mode flags now request build + migrate like the rest of the real
  pipeline, so selecting it actually runs Deployment Agent instead of
  silently behaving like "Development". Removed the now-inaccurate
  "Full Pipeline (Phase 2 Preview)" badge from the Command Center.
- **Dashboard Progress Summary** now counts the 5 simplified pipeline stages
  (AI CTO Agent, Claude Code Agent, Review & Test Agent, Deployment Agent,
  Final Result) instead of the 8 raw backend steps — computed client-side
  with the same representative-step grouping the Execution Pipeline card
  already uses, so the two always agree. CEO is the command's source, not a
  counted step, per spec.
- **Runtime Audit Report is now generated automatically** at every execution
  finish line — success, failure, or cancellation — not only on an explicit
  "Generate Audit Report" click (still available for an on-demand refresh).
  Report content extended with Execution ID, Target App, Started At,
  Completed At, and Final Status sections; the former "Migration Result"
  line is now labeled "Deployment / Install Result" since it also carries
  the new app-install outcome (see below). The Runtime Audit Report card now
  shows a small "Generated"/"Not generated yet" badge as a friendly
  indicator — same card, same content structure, nothing removed.

### Fixed (New App Onboarding / Deployment Agent)
- **Explicit already-installed check before installing.** Deployment Agent
  now checks `frappe.get_installed_apps()` first and only runs `bench --site
  <site> install-app <app>` when the app is genuinely missing — an
  already-installed app (the common case, e.g. the default `ai_assistant`)
  is never reinstalled. Friendly timeline entries either way: "Deployment
  Agent: Installing new app on localhost" → "Deployment Agent: New app
  installed successfully", or a friendly failure message — logged to both
  the Migration Runner step log and the AI Runtime Audit Log, and the
  install outcome is saved into `migrate_result` so it shows up in the audit
  report.
- **New app gets a public Workspace.** After a successful (or already-done)
  install, a public Workspace named after the app is created if one doesn't
  already exist (listing the app's own DocTypes) — many freshly generated
  apps don't ship their own workspace fixture, so without this an installed
  app's doctypes were live but invisible in the desk sidebar. Idempotent;
  never overwrites an existing workspace. A workspace-creation problem is
  logged but never fails an otherwise-successful app install.
- Applied live to this instance: `event_registration` (installed in the
  15.0.16 follow-up) now has a public "Event Registration" workspace.

## 15.0.16

Dashboard simplification + execution pipeline cleanup — display-layer only.
No Phase 1 redesign, no Phase 2 work. Every backend AI Execution Step
(AI CTO Agent, Preflight Check, Claude Code Agent, File Change Capture, Test
Runner, Build Runner, Migration Runner, Final Result) still runs exactly as
before; only how the dashboard *labels and groups* them changed.

### Fixed (New App Onboarding follow-up)
- **Deployment Agent now actually installs a newly created project app.**
  `bench new-app` (see `ensure_project_app`) only ever scaffolded an app
  under bench/apps — it was never installed on the site, so a "+ Create New
  App" command could finish "Completed" with real code written by Claude
  Code, built, and even "migrated", while the app's doctypes/hooks/pages
  never actually took effect. `run_migrate` now runs a single controlled
  `bench --site <site> install-app <project_app>` right before the regular
  migrate command whenever the command's project app isn't a core app —
  idempotent (bench itself no-ops with "already installed" if there's
  nothing to do), so this is safe on every Migration Runner run, for any
  execution mode that reaches it (Full Pipeline in particular). Failure to
  install is a real Migration Runner failure, same as any other subprocess
  step. Logged as an `App Created` audit event either way.
- **Command Center Project App selector** (`get_available_apps`) now also
  lists apps registered in `AI Factory Project App` that aren't installed on
  the site yet, not just `frappe.get_installed_apps()` — so a just-created
  app is selectable for the next command immediately, rather than only
  appearing after its first Full Pipeline run installs it.
- Applied live to this instance: `event_registration` (created by an earlier
  Full Pipeline run, AI-CMD-00960) was installed on `mysite3.localhost` via
  this fix, migrated, and rebuilt — its DocTypes (`Event`, `Event
  Registration`) are live and it now appears in `bench list-apps` and the
  Command Center's Project App dropdown.

### Changed
- **Recent Executions**: dashboard and Command Center now show at most the 5
  most recent executions (latest first). Full execution history is untouched
  in the database and still browsable via List/AI Command.
- **Frontend Validation Checklist**: new commands get a fixed 5-item
  checklist (Page loads correctly / Layout is responsive / No browser console
  errors / Main button/action works / Final frontend confirmation) instead of
  the previous 10 fixed + plan-derived extras. Existing commands keep
  whatever checklist they already had.
- Checklist completion no longer auto-marks the command's overall frontend
  validation status as Passed — finishing every item now settles on "In
  Progress"; only clicking **Mark Frontend Passed** or **Mark Frontend
  Failed** changes the final status. Removed the third "Mark Frontend
  Blocked" button so those two are the only overall confirmation actions.
- **Execution Pipeline** card now displays exactly: AI CTO Agent → Claude
  Code Agent → Review & Test Agent → Deployment Agent → Final Result. (A
  "CEO" card was briefly added ahead of AI CTO Agent in this same release and
  then removed — the CEO is who issues the command, not a pipeline stage, so
  the pipeline starts at AI CTO Agent.) "Claude Code Agent" reflects
  Preflight Check + Claude Code Agent together;
  "Review & Test Agent" reflects File Change Capture + Test Runner; "Deployment
  Agent" reflects Build Runner + Migration Runner (whichever sub-step is
  failed/running/last-completed is shown) — this is purely a display grouping
  computed client-side; no backend step was renamed, merged, or removed. The
  "Current Agent" label on the Current Command card now shows the same
  simplified stage name instead of the raw step name.

### Removed (dashboard UI only)
- "Test Command Templates" and "MVP Readiness Checklist" cards, and their
  "Check Readiness"/"Mark MVP Passed"/"Mark MVP Failed" controls, are no
  longer shown on the dashboard. The backing functions
  (`get_test_command_templates`, `check_mvp_readiness`,
  `mark_mvp_test_status`, `accept_mvp_result`, `calculate_readiness_score`)
  are untouched and still callable — `refresh_dashboard`'s payload still
  includes `test_command_templates` for any other consumer.

### Version
- AI Factory bumped 15.0.5 -> 15.0.16 (`ai_factory/__init__.py`). Note: the
  request that specified this bump said the current version was 15.0.15; the
  codebase was actually still at 15.0.5 (the version this changelog jumps
  from) going into this change — see the delivery notes for this release.

## 15.0.5

Runtime stabilization pass, plus one new Command Center feature (New App
Onboarding). No Phase 1 redesign, no Phase 2 work — existing architecture,
UI, DocTypes, dashboard layout, and runtime flow are unchanged except where
noted below.

### Added
- Command Center "+ Create New App" option on the Project App selector: shows
  a "New App Name" field (validated as lowercase snake_case, client- and
  server-side) and, on Execute Command, checks whether the app already exists
  under bench/apps — reusing it if so, or creating it with a single
  controlled `bench new-app <app_name>` call if not. Never overwrites, never
  runs a destructive command.
- `AI Factory Project App` registry DocType (`app_name`, `app_path`,
  `runtime_enabled`, `created_by_ai_factory`, `last_checked_at`), upserted
  every time a command's project app is checked/created.
- Two new AI Runtime Audit Log timeline events, `App Verified` / `App
  Created` (plus `App Provisioning Failed` for a failed creation attempt),
  recorded on every AI Command right after `Command Created`.
- Scheduled hourly safety net (`clear_stale_execution_locks`) that releases
  an AI Command's execution lock if it's been stuck "running" far longer than
  any configured timeout could explain (the background worker that owned it
  almost certainly crashed) — never touches a still-legitimately-running
  execution.

### Changed
- Runtime execution / file capture / Claude Code now resolve their target
  app path from the executing AI Command's own `project_app` (via the new
  `get_target_paths_for_app`), instead of always the global AI Factory
  Settings.target_app_name — so picking a different (or newly created)
  Project App per command actually changes where Claude Code and file-change
  capture run. Commands that use the existing default app behave exactly as
  before. `frappe`, `erpnext`, and `ai_factory` itself can never be selected
  as a target app.
- Every remaining direct AI Command / AI Execution Step write that wasn't
  already covered by the 15.0.2 deadlock-retry helper (pipeline stage status
  transitions, cancellation, unexpected-error handling, runtime health
  snapshots, frontend-validation recalculation, readiness score, audit report
  generation) now goes through it too.
- `AI Runtime Audit Log` duplicate detection now refreshes the existing row's
  `event_details` in place instead of silently no-op'ing on a duplicate hit,
  while leaving its original `timestamp` untouched so the timeline's
  chronological order doesn't change.
- Dashboard polling now guards against overlapping requests with an
  `isPolling` flag (a poll already in flight is skipped, not queued), skips
  entirely while the browser tab is hidden, and ticks slightly less
  frequently (6s, was 5s).
- Runtime-busy/execution-conflict messages reworded to match the intended
  friendly copy ("Another AI Factory execution is currently running...",
  "Runtime is busy updating status. Please retry in a moment.", "Execution
  could not start because the runtime lock is active.") — the underlying
  conditions are unchanged, only what the user sees is friendlier; full
  technical detail still goes to the server logs/audit trail, not the UI.
- `start_development_execution` / `retry_failed_step` re-check the execution
  lock a second time immediately before acquiring it (not just once, earlier
  in the request), narrowing the window for two near-simultaneous starts to
  both slip past the first check.
- Every background pipeline entry point (`_run_pipeline`,
  `_run_pipeline_from_stage`, `_run_development_pipeline`, `rerun_step`) now
  has a last-resort safety net that releases the execution lock and marks the
  command Failed if a genuinely unexpected exception escapes every existing
  per-stage handler — every normal success/failure/cancel path already
  released the lock itself; this only catches the case where none of them
  got to run at all.

### Version
- AI Factory bumped 15.0.4 -> 15.0.5 (`ai_factory/__init__.py`). Dashboard
  version card and `get_release_info` pick this up automatically — no
  template changes needed.

## 15.0.4

Dashboard UI verification and targeted polish (see
`docs/Reports/AI-FACTORY-15.0.4-DASHBOARD-UI-VERIFICATION.md`). The shared
shell, spacing/alignment, uniform card classes, and version card were all
already correct; only the KPI metric set, one mobile breakpoint, and one
quick action needed adding.

### Added
- Dashboard KPI cards now show Runtime Status, Active Execution, Recent
  Commands, Runtime Health, Pending Frontend Validation, and AI Factory
  Version (previously showed pipeline execution counts/readiness score,
  which remain visible in their own dedicated cards further down the page).
- "View AI Commands" quick action on the Dashboard, routing to the existing
  `List/AI Command` view.
- Mobile breakpoint (≤480px) collapsing the KPI grid to a single column.

### Changed
- Dashboard KPI computation reuses data the page already fetches
  (`refresh_dashboard` + `get_release_info`) — no backend changes.

### Notes
- Runtime execution logic, Claude Code execution, safety rules, and backend
  APIs unchanged.

## 15.0.3

UI verification pass — confirmed Execution Mode selector, shared reusable
sidebar, version display, and cross-page navigation are all implemented and
working (see `docs/Reports/AI-FACTORY-15.0.3-UI-VERIFICATION.md`). The only
gap found was the version string itself still reading 15.0.2; no other code
changed.

### Fixed
- App version bumped to match the expected 15.0.3 baseline.

## 15.0.2

Reliability patch: reduce and safely recover from intermittent Frappe/MariaDB
deadlocks during runtime processing. No runtime business logic changed.

### Added
- Database deadlock retry helper (`ai_factory.utils.db_retry`) — detects
  MariaDB deadlock/lock-wait errors, retries the write up to 3 times with a
  short delay, rolling back before each retry.
- Duplicate-event guard on the AI Runtime Audit Log timeline — the same
  event for the same command/step/status within a few seconds is skipped
  instead of writing a second identical row.
- Friendly runtime-busy message on the Command Center/Dashboard when a
  write hits a deadlock/conflict after retries are exhausted, instead of a
  raw technical error.

### Changed
- `check_execution_lock` now also blocks starting/retrying an execution on
  a command that is already running (previously only checked *other*
  commands), preventing two runtime executions from writing the same
  AI Command row concurrently.
- `get_runtime_health` no longer writes the runtime health snapshot to the
  AI Command record on every dashboard poll — only when the snapshot has
  actually changed.
- High-write runtime operations (step/log updates, command field updates,
  audit log inserts, frontend validation updates, file capture, retry
  execution) now go through the deadlock retry helper.

## 15.0.1

Baseline version for AI Factory Runtime on Frappe v15.

### Added
- Version control baseline.
- AI Factory major version aligned with Frappe Bench major version.
- Release info utility.
- Release info API.
- Dashboard version information.
