# AI Factory Changelog

## 15.5.5 — Orchestrator Dashboard Summary

Roadmap build 15.5.5 (Phase 2.5 — Multi-Agent Orchestrator). Objective: "Show
orchestrated multi-agent runs on the dashboard." Makes multi-agent runs
observable without requiring a separate orchestrator UI — the final build in
Phase 2.5 (15.5.0-15.5.5), it adds no new orchestration behavior, only
visibility into what 15.5.0-15.5.4 already do.

### Added
- **`ai_factory.ai_factory.orchestrator.get_orchestrator_dashboard_summary()`**
  (whitelisted): rolled-up, system-wide count of orchestrated multi-agent
  runs — every AI Command with at least one active AI Factory Work Order —
  bucketed into `active_runs` (a Work Order currently In Progress),
  `completed_runs` (every Work Order Completed), and `queued_runs`
  (everything else: still waiting to start, or stalled behind a
  Failed/Cancelled predecessor). Deliberately permission-agnostic
  (`frappe.db.sql`, not `frappe.get_all`) and rolled-up counts only, same
  convention as `get_skills_tools_summary`/`get_project_health_summary` —
  never a raw Work Order or AI Command listing. Never raises — returns
  `EMPTY_ORCHESTRATOR_DASHBOARD_SUMMARY` (all zeros) on any failure.
- **`runtime.refresh_dashboard`** — attaches the above as
  `data["orchestrator_summary"]`, wrapped in the same defensive
  try/except-to-`None` pattern as `build_controller_summary`.
- **AI Factory Dashboard** — new "Orchestrated Runs" card, placed directly
  below the existing Work Order Progress card, showing Total/Active/
  Queued/Completed stat counts. Reuses the existing
  `af-progress-summary-grid` stat styling (no new CSS). Renders an empty
  state ("No orchestrated multi-agent runs yet") when
  `total_orchestrated_runs` is 0.

### Validation
- Card renders its empty state when no AI Command has any Work Order yet
  (`total_orchestrated_runs` is 0).
- Card renders Total/Active/Queued/Completed counts once at least one AI
  Command has Work Orders, without needing to open any of them.
- No existing dashboard card's markup, render call, or CSS class was
  changed — the new card and its render call are additive only.

### Version
- AI Factory bumped 15.5.4 -> 15.5.5 (`ai_factory/__init__.py`).

## 15.5.4 — Retry & Recovery

Roadmap build 15.5.4 (Phase 2.5 — Multi-Agent Orchestrator). Objective:
"Recover an orchestrated multi-Work-Order run from a partial failure without
restarting everything." Generalizes `runtime.retry_failed_step`'s "retry only
the failed step, then continue" contract to the orchestrator level: until
this build, a Failed Work Order was a permanent dead end (`Failed` mapped
only to itself in `WORK_ORDER_STATUS_TRANSITIONS`), so one failed step in a
multi-Work-Order chain meant abandoning the whole run.

### Added
- **`AI Factory Work Order`** — one new field, `retry_count` (Int, default 0,
  read-only), incremented each time a Work Order is retried after a Failed
  status.
- **`ai_factory_work_order.WORK_ORDER_STATUS_TRANSITIONS`** — `Failed` now
  maps to `{"Failed", "Ready"}` instead of only itself: the one deliberate
  exception to "terminal means terminal". `Completed`/`Cancelled` still
  allow no way out at all.
- **`ai_factory.ai_factory.work_order.retry_work_order(work_order_name)`**
  (whitelisted): moves a Failed Work Order back to Ready, clearing
  `failure_reason`/`completed_at` and incrementing `retry_count`. Gated by
  the same `allow_retry_failed_step` AI Factory Settings flag
  `runtime.retry_failed_step` already uses, checked here directly so the
  policy holds even against a direct/manual call. Throws for anything that
  isn't currently Failed — an already-Completed Work Order can never be
  retried.
- **`ai_factory.ai_factory.orchestrator`** —
  - `get_failed_work_orders(ai_command, work_orders=None)`: every Failed
    Work Order for one AI Command, in sequence order.
  - `resume_failed_execution(ai_command)` / whitelisted
    `resume_orchestrated_execution(ai_command)`: retries every currently-
    Failed Work Order for ai_command (`retry_work_order`), then advances the
    orchestration exactly as a normal completion would
    (`advance_work_order_orchestration` — sequential or parallel, whichever
    `allow_parallel_work_orders` currently selects). "Resume from the failed
    Work Order, not from the beginning" falls out of
    `decide_next_action`/`decide_parallel_work_order_actions`'s existing
    blocking rule by construction — both only ever consider the earliest
    non-terminal Work Order(s), so a Completed predecessor is never re-run.
    Throws if there is no Failed Work Order to resume. The whitelisted
    entry point additionally checks `allow_retry_failed_step` itself,
    writing a best-effort `Safety Blocked` audit log entry and re-raising
    when disabled, and writes one `Orchestrated Execution Resumed` audit
    log entry naming every Work Order it retried.
- **`AI Runtime Audit Log`** — two new `event_type` options: `Work Order
  Retried` and `Orchestrated Execution Resumed`. Appended to the end of the
  existing options list — no existing value removed or reordered.

### Validation
- Resuming a two-Work-Order chain where Work Order 1 is Completed and Work
  Order 2 is Failed: `resume_orchestrated_execution` retries only Work Order
  2 (Failed -> Ready -> In Progress); Work Order 1 is never re-read past its
  Completed status, let alone re-run.
- Calling `resume_orchestrated_execution` again immediately after a
  successful resume (nothing currently Failed) throws "No Failed Work Order
  found to resume" rather than retrying or advancing anything a second time
  — no duplicate side effects.
- With `allow_retry_failed_step` disabled, `resume_orchestrated_execution`
  refuses with a friendly error and a `Safety Blocked` audit log entry;
  `retry_work_order` refuses independently too, so the policy can't be
  bypassed by calling it directly.

### Version
- AI Factory bumped 15.5.3 -> 15.5.4 (`ai_factory/__init__.py`).

## 15.5.3 — Parallel Execution Foundation

Roadmap build 15.5.3 (Phase 2.5 — Multi-Agent Orchestrator). Objective:
"Allow independent Work Orders to run concurrently instead of strictly
one-at-a-time." 15.5.2 (Sequential Execution) only ever recommended and ran
one Work Order at a time; this build extends the existing
`allow_parallel_executions`/`max_parallel_executions` shape (used today for
concurrent AI Commands) down to Work Orders within a single AI Command, opt-in
and bounded by its own configurable max.

### Added
- **`AI Factory Settings`** — two new fields, mirroring
  `allow_parallel_executions`/`max_parallel_executions` exactly:
  `allow_parallel_work_orders` (Check, default off) and
  `max_parallel_work_orders` (Int, default 1, "Only used when
  allow_parallel_work_orders is enabled."). `runtime.get_settings()` fills in
  the same safe defaults on first run as the existing execution-level pair.
- **`ai_factory.ai_factory.orchestrator`** —
  - `get_parallel_work_order_settings()`: `(allow_parallel_work_orders,
    max_parallel_work_orders)`, same `cint`/"or 1" convention as
    `runtime.check_execution_lock`.
  - `check_work_order_concurrency_lock(ai_command, exclude_work_order=None)`:
    the actual enforcement primitive — a no-op (always allowed) when the
    setting is disabled, otherwise blocks starting a Work Order whenever its
    AI Command already has `max_parallel_work_orders` (or more) Work Orders
    In Progress.
  - `decide_parallel_work_order_actions(ai_command, work_orders=None)`: the
    parallel-aware generalization of `decide_next_action` — recommends up to
    the currently available concurrency slots at once instead of always
    exactly one. Two Work Orders that share a `sequence` number were already
    never blocking each other in `decide_next_action`'s own blocking rule
    (only a strictly-lower-sequence, non-Completed predecessor blocks); this
    is what lets that already-independent pair actually be recommended
    together. Promoting a Draft Work Order to Ready never consumes a slot
    (it doesn't start anything) — only the "run" actions are capped. When
    `allow_parallel_work_orders` is disabled, delegates to
    `decide_next_action` verbatim, so its output is provably identical to
    before this build.
  - `advance_parallel_work_orders(ai_command)` / whitelisted
    `advance_parallel_execution(ai_command)`: same "decide, act, log once"
    shape as `advance_work_order_chain`/`advance_sequential_execution`
    (15.5.2), generalized to start more than one eligible Work Order per
    call. Writes one best-effort `Parallel Execution Advanced` audit log
    entry whenever it actually advanced something.
  - `advance_work_order_orchestration(ai_command)`: the dispatcher
    `work_order.mark_work_order_completed`'s auto-advance now calls instead
    of `advance_work_order_chain` directly — routes to
    `advance_parallel_work_orders` when `allow_parallel_work_orders` is
    enabled, otherwise calls `advance_work_order_chain` exactly as 15.5.2
    left it.
- **`ai_factory.ai_factory.work_order`** —
  - `mark_work_order_running` now calls
    `check_work_order_concurrency_lock` (`_enforce_work_order_concurrency`)
    before transitioning status, and throws a friendly error if starting
    this Work Order would exceed `max_parallel_work_orders` — a real,
    enforced ceiling, not only a decision-layer recommendation a caller
    could bypass by calling `mark_work_order_running` directly. A no-op when
    `allow_parallel_work_orders` is disabled.
  - `_advance_sequential_chain` renamed to `_advance_work_order_orchestration`
    and now calls `orchestrator.advance_work_order_orchestration` instead of
    `advance_work_order_chain` directly — same best-effort, never-raises
    contract as before.
- **`AI Runtime Audit Log`** — one new `event_type` option: `Parallel
  Execution Advanced`. Appended to the end of the existing options list — no
  existing value removed or reordered.

### Validation
- With `allow_parallel_work_orders` disabled (the default), every existing
  15.5.2 behavior is unchanged: `decide_parallel_work_order_actions` and
  `advance_parallel_work_orders` both delegate straight through to
  `decide_next_action`/`advance_work_order_chain`, and
  `mark_work_order_running`'s new concurrency check is a no-op.
- With `allow_parallel_work_orders` enabled and `max_parallel_work_orders`
  set to 2: two Work Orders sharing the same `sequence` (both Draft) are
  both promoted to Ready and both started (In Progress) by a single
  `advance_parallel_execution` call; a third Work Order at a higher
  sequence stays blocked until both lower-sequence peers reach Completed.
  A third same-sequence peer beyond the configured max is promoted to Ready
  but held there (not started) until one of the two running Work Orders
  frees a slot. Directly requesting a third concurrent Work Order (a
  `mark_work_order_running` call) while two are already In Progress is
  refused with a friendly error instead of silently exceeding the cap.
- An AI Command with a single Work Order, or no Work Orders at all, is
  unaffected either way — resolves to `all_completed`/`not_applicable` with
  an empty `actions` list.

### Version
- AI Factory bumped 15.5.2 -> 15.5.3 (`ai_factory/__init__.py`).

## 15.5.2 — Sequential Execution

Roadmap build 15.5.2 (Phase 2.5 — Multi-Agent Orchestrator). Objective: "Run
a chain of dependent Work Orders in order, waiting for each to complete
before starting the next." 15.5.0/15.5.1 were deliberately read-only —
this is the first build in the module that actually acts on
`decide_next_action`'s recommendation instead of only reporting it.

### Added
- **`ai_factory.ai_factory.orchestrator`** —
  - `advance_work_order_chain(ai_command)`: acts on `decide_next_action`'s
    current recommendation for one AI Command. `promote_to_ready` ->
    `mark_work_order_ready`, then re-decides once more so a Work Order that
    is now immediately Ready-and-eligible also starts in the same call;
    `run` -> `mark_work_order_running`. `wait`/`blocked`/`all_completed`/
    `not_applicable` never mutate anything, same as before this build.
    Returns the decision dict plus `advanced` (the list of actions actually
    taken, empty when nothing was eligible).
  - `advance_sequential_execution(ai_command)` (whitelisted): the explicit
    entry point — starts the first eligible Work Order in a chain, or
    re-nudges a stalled one, and writes one best-effort `Sequential
    Execution Advanced` audit log entry whenever it actually advanced
    something (never spammed for a no-op call).
- **`ai_factory.ai_factory.work_order.mark_work_order_completed`** — now
  calls `advance_work_order_chain` on the completed Work Order's AI Command,
  best-effort (`_advance_sequential_chain`, never raises). This is what
  makes a chain of dependent Work Orders run to completion unattended:
  completing Work Order N automatically promotes/starts Work Order N+1,
  with no separate call needed. `mark_work_order_failed` is unchanged —
  `decide_next_action` already refuses to recommend running anything past
  a non-Completed predecessor, so a failure halts the chain simply by never
  being advanced past, matching how `retry_failed_step` already requires an
  explicit follow-up action rather than silently continuing. Resuming an
  orchestrated chain past its failed Work Order is deferred to 15.5.4
  (Retry & Recovery).
- **`AI Runtime Audit Log`** — one new `event_type` option: `Sequential
  Execution Advanced`. Appended to the end of the existing options list —
  no existing value removed or reordered.

### Validation
- A 3+ Work Order chain (sequence 1/2/3, all Draft) starting from
  `advance_sequential_execution` on the AI Command: Work Order 1 promotes
  to Ready then starts (In Progress) in that single call; calling
  `mark_work_order_completed` on it automatically promotes and starts Work
  Order 2, and completing that automatically starts Work Order 3 — no
  manual `mark_work_order_ready`/`mark_work_order_running` call needed
  after the first.
- Marking Work Order 2 Failed instead of Completed leaves Work Order 3 at
  its prior status forever — `advance_sequential_execution`/
  `advance_work_order_chain` both resolve to `blocked` (naming Work Order 2)
  for as long as it stays Failed, never promoting or starting Work Order 3.
- An AI Command with a single Work Order, or no Work Orders at all, is
  unaffected — completing that one Work Order resolves to `all_completed`/
  `not_applicable` and mutates nothing further, same as before this build.
- `get_orchestration_decision`, `get_routing_recommendation`, and every
  existing caller of `mark_work_order_completed`/`mark_work_order_failed`
  are otherwise unchanged — no regression to the existing read-only
  decision/routing layer or the single-agent Full Pipeline default.

### Version
- AI Factory bumped 15.5.1 -> 15.5.2 (`ai_factory/__init__.py`).

## 15.5.1 — Agent Routing

Roadmap build 15.5.1 (Phase 2.5 — Multi-Agent Orchestrator). Objective:
"Pick the right agent for a given Work Order automatically, generalizing
select_claude_code_agent_code." select_claude_code_agent_code only ever
resolves a whole execution's single Builder role by keyword text; this build
adds a routing function that considers an AI Factory Work Order's own
work_order_type, the candidate agents' agent_type/division/authority_level,
and each candidate's current load (open Assigned/Working assignment count),
for any role_in_execution — while falling back to the existing
select_claude_code_agent_code behavior whenever a Work Order/role is
ambiguous, so nothing routed before this build is worse off.

### Added
- **`ai_factory.ai_factory.orchestrator`** —
  - `route_agent_for_work_order(work_order_name, role_in_execution="Builder")`:
    returns the recommended agent_code. Priority order: (1) the
    "claude_code_agent" admin override, if active — same as
    `select_claude_code_agent_code`; (2) the existing frontend/report
    keyword specialization (`assignments.FRONTEND_UI_KEYWORDS`/
    `REPORT_DASHBOARD_KEYWORDS`) against the Work Order's own
    title/description, when routing targets Engineering; (3) the
    least-loaded active agent whose agent_type/division/authority_level
    match what the Work Order's `work_order_type` (Builder role) or
    `role_in_execution` (every other role) calls for; (4) falls back to
    `select_claude_code_agent_code(work_order_title, description)` when none
    of the above resolves an agent_code — an untyped Work Order, an
    unrecognized type, or no active agent of the matched agent_type.
  - `get_routing_recommendation(work_order_name, role_in_execution="Builder")`
    (whitelisted): the explicit entry point — same shape as
    `get_orchestration_decision` — returning `agent_code`,
    `matched_agent_type`, `used_fallback`, and `current_load`, and writing
    one best-effort `Agent Routing Computed` audit log entry.
  - `get_agent_current_load(agent_code)`: count of that agent's own
    non-terminal (Assigned/Working) AI Factory Agent Assignment records —
    the load-balancing signal. Terminal statuses and Post-Processing
    (background Knowledge-role bookkeeping) are excluded.
  - `WORK_ORDER_TYPE_AGENT_TYPE` / `ROLE_AGENT_TYPE` /
    `AGENT_TYPE_DEFAULT_DIVISION` / `AGENT_TYPE_MIN_AUTHORITY`: the routing
    tables, seeded to match `agents.DEFAULT_AGENTS`'s org chart exactly (e.g.
    every Engineering agent's minimum authority is "Level 3 - Code
    Changes", matching how the 15.1.0 default agents were themselves
    seeded).
- **`ai_factory.ai_factory.assignments`** — `_text_matches_keywords` renamed
  to `text_matches_keywords` (no behavior change) so `orchestrator.py` can
  reuse it instead of duplicating the same keyword-matching logic.
  `cto_planning.py`'s existing import and three call sites updated to match.
- **`AI Runtime Audit Log`** — one new `event_type` option: `Agent Routing
  Computed`. Appended to the end of the existing options list — no existing
  value removed or reordered.

### Validation
- `route_agent_for_work_order` resolves an active agent for a Work Order of
  each seeded `work_order_type` (feature/bugfix/refactor -> Engineering,
  review -> QA, deployment -> Operations, documentation -> Knowledge), and
  for each non-Builder `role_in_execution` (Planner/Reviewer/Tester/
  Deployer/Knowledge/Coordinator).
- An untyped Work Order (no `work_order_type`) or one whose active
  candidate pool is empty falls back to
  `select_claude_code_agent_code(work_order_title, description)` exactly —
  no Work Order is ever left without a recommendation that the pre-15.5.1
  code path wouldn't already have produced.
- `select_claude_code_agent_code` itself, `assign_default_agents_for_execution`,
  and every existing caller in `runtime.py` are unchanged — the single-agent
  Full Pipeline's existing selection path has no regression.

### Version
- AI Factory bumped 15.5.0 -> 15.5.1 (`ai_factory/__init__.py`).

## 15.5.0 — Orchestrator Foundation

Roadmap build 15.5.0 (Phase 2.5 — Multi-Agent Orchestrator, the first of
15.5.0-15.5.5). Objective: "Coordinate more than one agent working on the
same execution." This build adds the read-only decision layer the rest of
Phase 2.5 (Agent Routing, Sequential Execution, Parallel Execution
Foundation, Retry & Recovery, Dashboard Summary) will build on — it does not
itself route agents, start/stop anything, or change how the existing
single-agent Full Pipeline runs.

### Added
- **`ai_factory.ai_factory.orchestrator`** (new module) —
  - `get_execution_orchestration_state(ai_command)`: reads that execution's
    AI Factory Work Orders (15.4.0+) and AI Factory Agent Assignments
    (15.1.1+), grouping assignments under their Work Order, plus a
    status-count rollup. `coordination_applicable` is `False` whenever no
    Work Orders exist for the execution — today's default, since nothing yet
    creates Work Orders as part of a standard run.
  - `decide_next_action(ai_command, work_orders=None)`: a pure function
    (never mutates a Work Order, Agent Assignment, or AI Command) that
    recommends what should run next — `not_applicable` (no Work Orders),
    `wait` (one is already In Progress), `blocked` (an earlier-sequence Work
    Order hasn't completed), `promote_to_ready` (next Work Order is still
    Draft), `run` (next Work Order is Ready/Blocked and eligible), or
    `all_completed`.
  - `get_orchestration_decision(ai_command)` (whitelisted): the single
    explicit entry point — composes the state above with the decision and
    the recommended Work Order's own agent assignments
    (`agent_code`/`role_in_execution`/`assignment_status`), and writes one
    best-effort audit log entry recording that a decision was computed.
    Nothing elsewhere in the codebase calls this — it only runs when invoked
    by name (console, script, or a future Desk button in 15.5.5).
- **`AI Runtime Audit Log`** — one new `event_type` option: `Orchestrator
  Decision Computed`. Appended to the end of the existing options list — no
  existing value removed or reordered.

### Validation
- An AI Command with zero Work Orders (every execution today) resolves to
  `action="not_applicable"` and touches no Work Order, Agent Assignment, or
  AI Command record — the existing single-agent Full Pipeline is completely
  unaffected.
- Nothing in `ai_factory.ai_factory.runtime`, `build_controller.py`,
  `work_order.py`, or `hooks.py`'s `scheduler_events` imports or calls
  `orchestrator.py` — it is reachable only by a caller invoking
  `get_orchestration_decision` explicitly (acceptance criteria: "Orchestrator
  module exists and is inert unless explicitly invoked" / "Orchestrator
  invocation is opt-in only").
- A multi-Work-Order execution with an earlier-sequence Work Order that is
  not `Completed` recommends `blocked` (naming the blocking Work Order)
  rather than silently recommending the next one out of order.

### Version
- AI Factory bumped 15.4.9 -> 15.5.0 (`ai_factory/__init__.py`).

## 15.4.5 — Work Order Audit Integration

Roadmap build 15.4.5 (Phase 2.4). Work Order lifecycle changes (15.4.0–
15.4.4) had no timeline record — the `work_order.py` module docstring had
explicitly deferred this. This build records every Work Order lifecycle
event into the existing `AI Runtime Audit Log`, reusing `create_audit_log`
exactly as-is rather than introducing a second, parallel logging mechanism.

### Added
- **`AI Runtime Audit Log`** — three new `event_type` Select options:
  `Work Order Created`, `Work Order Status Changed`, `Work Order
  Completed`. Appended to the end of the existing options list — no
  existing value removed or reordered.
- **`ai_factory.ai_factory.work_order._log_work_order_audit`** — a thin,
  best-effort wrapper around `ai_factory.ai_factory.runtime.
  create_audit_log` (same lazy-import, dedup-window, and never-raise
  convention already used by `assignments._log_assignment_timeline` and
  `roadmap._audit`), keyed off the Work Order's own `ai_command`.
- **`create_work_order`** — now fires `Work Order Created` right after
  insert.
- **`_set_work_order_status`** (the shared helper every
  `mark_work_order_*` function funnels through) — now fires `Work Order
  Completed` when the new status is `Completed`, or `Work Order Status
  Changed` for every other transition (Ready/In Progress/Blocked/Failed/
  Cancelled), with the previous and new status in the event message.

### Validation
- Creating a Work Order produces exactly one `Work Order Created` audit
  entry; moving it through Ready → In Progress → Completed produces two
  `Work Order Status Changed` entries and one `Work Order Completed`
  entry.
- `create_audit_log`'s existing dedup window still applies unmodified —
  no change to that function's own logic.
- A Work Order's `save()` still succeeds even if audit logging itself
  hits a problem, since `create_audit_log` already swallows and logs its
  own exceptions rather than raising.

## 15.4.4 — Work Order Dashboard

Roadmap build 15.4.4 (Phase 2.4). Work Orders (15.4.0–15.4.3) had no
visibility on the AI Factory Dashboard — checking a Work Order's status
meant opening its List/Form directly. This build surfaces the current
execution's own Work Orders on the existing Dashboard with a new card,
following the established af-card convention rather than redesigning the
Dashboard.

### Added
- **`ai_factory.ai_factory.runtime.refresh_dashboard`** — now attaches
  `work_order_summary` (status-count rollup, see
  `ai_factory.ai_factory.work_order.get_work_order_summary`) and
  `work_orders` (the ordered list, see `get_work_orders_for_command`) for
  the dashboard's `target_command`, same "scoped to the viewed execution"
  convention already used for `agent_assignments`. Wrapped defensively, same
  as the Roadmap/Build Controller/Project Health additions — a lookup
  failure here can never break the rest of the dashboard payload.
- **AI Factory Dashboard page** — new "Work Order Progress" card (between
  Agent Assignments and Agent Memory), reusing existing markup/CSS only: the
  same `af-progress-summary-grid`/`af-progress-stat-value`/`af-progress-track`
  primitives as the sidebar Progress Summary card for a Total/Completed/In
  Progress/Blocked/Failed stat row plus a completion percentage bar, and the
  same plain `af-table` shape as Agent Assignments for the per-Work-Order
  list (title, type, status badge, started/completed timestamps). No new
  CSS, no existing card removed or restructured.

### Validation
- With zero Work Orders on the viewed execution, the card renders its
  `af-empty-state` message instead of an empty table or a broken stat grid.
- With one or more Work Orders, the stat row and completion percentage match
  `get_work_order_summary`'s counts, and every row in the table matches
  `get_work_orders_for_command`'s list, in the same sequence order.
- Every other Dashboard card, and the 6-second polling loop, are unchanged —
  this only adds one more render call alongside the existing ones in
  `render()`.

## 15.4.3 — Work Order Status Lifecycle

Roadmap build 15.4.3 (Phase 2.4). A Work Order's `status` (15.4.0) was a
plain Select — any value could be written over any other, so nothing
stopped a Work Order from jumping straight from `Draft` to `Completed`, or
being edited back out of a terminal status. This build gives it an
explicit, validated lifecycle, mirroring how `AI Factory Project App`'s
`PROJECT_STATUS_TRANSITIONS` (15.3.1) already does this for project
lifecycle status.

### Added
- **`AI Factory Work Order`** —
  `AIFactoryWorkOrder.validate_status_transition`, called from `validate()`
  right after the existing required-field checks. Enforces
  `WORK_ORDER_STATUS_TRANSITIONS`: `Draft` → `Ready`/`Cancelled`; `Ready` →
  `Draft`/`In Progress`/`Cancelled`; `In Progress` →
  `Blocked`/`Completed`/`Failed`/`Cancelled`; `Blocked` →
  `In Progress`/`Failed`/`Cancelled`. `Completed`/`Failed`/`Cancelled`
  (`TERMINAL_STATUSES`) accept no further change at all. A brand-new Work
  Order must start as `Draft` (its own field default, and the only value
  `create_work_order` ever sets) — any other starting status is rejected.
  Re-saving without changing `status` is always a no-op, never a
  validation error.
- **`ai_factory.ai_factory.work_order`** — three new whitelisted helpers
  completing the mark_work_order_* set for every non-terminal status:
  `mark_work_order_ready`, `mark_work_order_blocked`, and
  `mark_work_order_cancelled`, matching the existing
  `mark_work_order_running`/`mark_work_order_completed`/
  `mark_work_order_failed` convention (System Manager only, set status,
  save).

### Validation
- Every documented transition in `WORK_ORDER_STATUS_TRANSITIONS` succeeds;
  every non-adjacent jump (e.g. `Draft` → `Completed`, `Ready` → `Blocked`)
  raises a friendly `frappe.throw` naming the current status and the
  allowed next one(s) (acceptance criteria).
- Once a Work Order reaches `Completed`, `Failed`, or `Cancelled`, no
  further status change is accepted from any of the mark_work_order_*
  helpers or a direct Desk edit — no orphaned Work Order is left sitting
  in a non-terminal status by a caller that thinks it reached a terminal
  one (validation checklist).
- No schema change and no existing data is remapped — `status`'s Select
  options are unchanged from 15.4.0, so this needs no patch and does not
  affect any existing Work Order record until its status is next edited.

## 15.4.2 — Work Order Assignment

Roadmap build 15.4.2 (Phase 2.4). A Work Order (15.4.0/15.4.1) had no way
to record which agent was actually working it — only its parent AI Command
carried assignments, via `AI Factory Agent Assignment` (Phase 2.1). This
build lets a Work Order carry its own agent assignment(s) by reusing that
same doctype rather than adding a second, duplicate one.

### Added
- **`AI Factory Agent Assignment`** — new optional `work_order` field
  (Link to `AI Factory Work Order`), shown in the list view and available
  as a standard filter. `AIFactoryAgentAssignment.validate_work_order_matches_execution`
  auto-fills `execution_id` from the Work Order's own `ai_command` when
  left blank, and throws if a caller-supplied `execution_id` conflicts with
  it — the same kind of safety net `validate_agent_is_active` already is
  for direct desk edits.
- **`ai_factory.ai_factory.assignments.create_agent_assignment`** — new
  optional `work_order` param (default `None`/unset, so every existing
  execution-level caller is unaffected). The dedupe key is now
  `(execution_id, agent_code, role_in_execution, work_order)`, so the same
  agent/role can be assigned once per Work Order even when several Work
  Orders share one execution.
- **`ai_factory.ai_factory.work_order`** — new `assign_agent_to_work_order`
  (System Manager only; resolves the Work Order's own `ai_command`/
  `project_app` and delegates to `create_agent_assignment`) and
  `get_work_order_agent_assignments` (read-only) helpers.
- **`AI Factory Work Order`** — new Connections-tab link to
  `AI Factory Agent Assignment` (via `work_order`), so an assignment's
  status is visible directly from the Work Order form without a separate
  dashboard page (that's 15.4.4).

### Validation
- `bench migrate` picks up the new `work_order` field on
  `AI Factory Agent Assignment` and the new Connections link on
  `AI Factory Work Order`, with no changes to any existing assignment or
  Work Order record.
- Calling `assign_agent_to_work_order` twice with the same Work Order,
  `agent_code`, and `role_in_execution` returns the same assignment name
  both times — no duplicate record is created (validation checklist).
- Opening a Work Order's Connections tab shows its linked Agent
  Assignment(s), including `assignment_status`, satisfying "Assignment
  status visible from the Work Order" (validation checklist).
- Existing execution-level assignment flows
  (`assign_default_agents_for_execution`, `create_agent_assignment` without
  `work_order`) are unchanged — every current caller keeps deduping exactly
  as before.

## 15.4.1 — Work Order Types & Templates

Roadmap build 15.4.1 (Phase 2.4). Every Work Order (15.4.0) was freeform —
no way to classify one as a Feature vs. a Bug Fix vs. a Deployment, and no
way to reuse a common title/description shape across similar work instead
of typing it out every time. This build adds that classification and
reusable-defaults layer, mirroring how AI Factory Prompt Template already
works for agent prompts: foundation only, nothing in the existing runtime
pipeline changes.

### Added
- **`AI Factory Work Order Type`** — new lookup DocType: `type_name`,
  `type_code` (lowercase snake_case, autoname), `description`, `is_active`.
  Same permission shape as `AI Factory Work Order` (System Manager full
  access, `All` read/print/report).
- **`AI Factory Work Order Template`** — new DocType: `template_name`,
  `template_code` (autoname), `work_order_type` (Link, required), a
  Defaults section (`default_work_order_title` — required, so a template
  can never leave a new Work Order's required title blank —
  `default_description`, `default_sequence`), and a Status section
  (`is_default`, `is_active`, `template_version`).
  `AIFactoryWorkOrderTemplate.validate` enforces the same
  template_code/single-default rules `AI Factory Prompt Template` already
  does, scoped to one default+active template per `work_order_type`
  instead of per template_type/target_agent.
- **`AI Factory Work Order`** — two new fields: `work_order_type` (Link,
  optional) and `work_order_template` (Link, optional).
  `AIFactoryWorkOrder.apply_work_order_template` (runs first in
  `validate`, i.e. on every save) fills `work_order_type`/
  `work_order_title`/`description`/`sequence` from the referenced
  template — but only into a field that is still blank, so a caller's own
  values always win and re-saving (or re-applying) the same template is a
  no-op the second time.
- **`ai_factory.ai_factory.work_order`** — `create_work_order` now accepts
  optional `work_order_type`/`work_order_template` params and only
  requires `work_order_title` when no template is given; new
  `get_work_order_types`/`get_work_order_templates` read-only helpers;
  new `seed_default_work_order_types`/`seed_default_work_order_templates`
  (idempotent, same convention as
  `ai_factory.ai_factory.prompts.seed_default_prompt_templates`) seed six
  default types — Feature, Bug Fix, Review, Deployment, Documentation,
  Refactor — and one default template per type.
- Two new patches (`ai_factory.patches.v15_4`) run the two seed functions
  above after doctype sync.

### Validation
- `bench migrate` picks up the two new DocTypes and the two new fields on
  `AI Factory Work Order`, then seeds the six default types and their
  matching default templates with no changes to any existing record.
- Creating a Work Order with only `ai_command` + `work_order_template` set
  (no `work_order_title`) succeeds and inherits the template's
  `default_work_order_title`/`default_description`/`default_sequence`/
  `work_order_type`; passing an explicit `work_order_title` alongside a
  template keeps the caller's title instead of the template's default.
  Re-saving that Work Order (or re-running `apply_work_order_template`)
  leaves every field unchanged — idempotent, per the build's validation
  checklist.

## 15.4.0 — Work Order Foundation

Roadmap build 15.4.0 (Phase 2.4). Every CEO Command has so far tracked
progress as one monolithic execution — there was no way to see, retry, or
report on an individual unit of work inside a larger command. This build
adds the storage/tracking foundation for breaking a command down into
discrete Work Orders, following the same "foundation first, wiring later"
pattern the Roadmap Runner (15.2.0) and AI CTO Planning Engine (15.2.1)
already established: nothing here is invoked by the existing runtime
pipeline, and no existing AI Command behavior changes.

### Added
- **`AI Factory Work Order`** — new DocType: `ai_command` (Link, required)
  ties every Work Order to the execution it belongs to; `work_order_title`,
  `status` (Draft/Ready/In Progress/Blocked/Completed/Failed/Cancelled,
  default Draft), `sequence`, and `is_active`; a Details section
  (`description`, `result_summary`, `failure_reason`); and a Timing section
  (`started_at`, `completed_at`). Same permission shape as every other AI
  Factory doctype (System Manager full access, `All` read/print/report).
- **`AIFactoryWorkOrder.validate`** (`ai_factory_work_order.py`) — data-model
  guardrails only: requires `ai_command`, `work_order_title`, and `status`;
  stamps `started_at`/`completed_at` when status enters `In Progress` or a
  terminal state. Deliberately does not validate status *transitions* — that
  is roadmap build 15.4.3 (Work Order Status Lifecycle), not this one.
- **`ai_factory.ai_factory.work_order`** — `create_work_order`,
  `get_work_orders_for_command`, `get_work_order_summary`,
  `mark_work_order_running`, `mark_work_order_completed`,
  `mark_work_order_failed`. All write helpers are System Manager only and go
  through `run_with_deadlock_retry`, same convention as `roadmap.py`. Agent
  assignment (15.4.2), validated status transitions (15.4.3), dashboard
  surfacing (15.4.4), and AI Runtime Audit Log integration (15.4.5) are all
  explicitly out of scope here and deferred to those later builds.

### Validation
- `bench migrate` picks up the new DocType with no changes to any existing
  doctype, hook, or the runtime execution pipeline.
- A Work Order is creatable (via `create_work_order` or the desk UI) for any
  existing AI Command without altering that command's own fields or status.

## 15.3.3 — Project Settings & Runtime Configuration

Roadmap build 15.3.3 (Phase 2.3). Every project shared one global `AI
Factory Settings` for execution/safety defaults — real development,
build/migrate toggles, test execution, execution mode, command timeout,
and the test/build/migrate command strings — with no way for one project
(e.g. a customer project) to run under different defaults than another
(e.g. internal factory self-development). 15.3.2 had already added one such
override (`site_name`), but that field was only ever read by the read-only
`resolve_project_environment` helper — never by the pipeline stages that
actually run commands. This build generalizes that pattern into a proper
override layer and wires it into every stage that actually executes a
command.

### Added
- **`AI Factory Project App`** — nine new fields under a new "Runtime
  Overrides" section, each blank/zero by default (falls back to the
  matching `AI Factory Settings` field): `override_execution_mode`
  (Select, same options as `default_execution_mode`), tri-state Selects
  (`""`/`Enabled`/`Disabled`) `override_enable_real_development`,
  `override_enable_bench_build`, `override_enable_bench_migrate`,
  `override_enable_test_execution`, `override_command_timeout_seconds`
  (Int, `0` = no override), and Data fields `override_test_command`,
  `override_build_command`, `override_migrate_command`.
- **`AIFactoryProjectApp.validate_runtime_overrides`**
  (`ai_factory_project_app.py`) — rejects a negative
  `override_command_timeout_seconds` at save time (would otherwise reach
  `subprocess.run(timeout=...)` as-is and fail every command for that
  project instantly).
- **`ai_factory.ai_factory.runtime.get_effective_settings(project_app, settings=None)`**
  — resolves `AI Factory Settings` for one project: a `frappe._dict`
  snapshot of the global settings with any of the above override fields
  (plus `site_name`) layered on top wherever they're explicitly set.
  Override resolution order: a project's override field wins whenever
  it's explicitly set (non-blank Data, non-zero Int, or
  `Enabled`/`Disabled`); an unset/blank override always falls back to the
  matching `AI Factory Settings` field — identical to today's behavior
  whenever `project_app` is falsy, has no registry row, or sets no
  overrides. Never mutates or returns the live `AI Factory Settings`
  singleton, so resolving one project's overrides can never leak into
  another project's or execution's read of the global document.

### Changed
- **`run_preflight_check`**, **`run_controlled_development`**,
  **`_run_pipeline_from_stage_body`**, **`run_tests`**, **`run_build`**,
  **`run_migrate`**, and **`start_development_execution`** now resolve
  `get_effective_settings(command.project_app)` instead of the raw global
  `get_settings()`, so a project's overrides actually take effect for the
  safety gate (`enable_real_development`), the test/build/migrate
  skip-or-run decision, the command strings executed, the timeout applied,
  and (in `run_migrate`) `site_name` — closing the gap where 15.3.2's
  `site_name` override was set on the doctype but never consulted by a
  real `migrate`/`install-app` run.

### Validation
- A project with no overrides set (or no registry row at all) resolves
  identical settings to `get_settings()` — no regression to existing
  global-settings behavior.
- Setting `override_enable_real_development = "Disabled"` on a project
  blocks that project's real-development gate even when the global
  `enable_real_development` is enabled, and vice versa for `"Enabled"`.
- Setting `override_test_command` / `override_build_command` /
  `override_migrate_command` on a project changes only that project's
  Test/Build/Migration Runner command; other projects keep running the
  global command.
- Setting `override_command_timeout_seconds` changes only that project's
  subprocess timeout; a negative value is rejected at save time instead of
  silently reaching `subprocess.run`.
- Setting `AI Factory Project App.site_name` (15.3.2) now actually changes
  which site `run_migrate`/`_ensure_app_installed_on_site` targets, not
  just what `resolve_project_environment` reports.

### Version
- Bumped to 15.3.3 (`ai_factory/__init__.py`).

## 15.3.2 — Project Environment & App Mapping

Roadmap build 15.3.2 (Phase 2.3). The registry could describe a project's
own app, environment, and status, but had no way to say "this project is
actually a pair of apps" or "resolve me a concrete site for this project"
— callers had to guess or re-derive that from `AI Factory Settings` by
hand. This build adds a link table from a Project App to any number of
additional bench apps it depends on, plus a read-only resolution helper
that turns a `project_app` name into a concrete environment/site/app-list.

### Added
- **`AI Factory Project App.site_name`** — optional per-project override of
  `AI Factory Settings.site_name`; blank means "resolve against the
  factory-wide default site."
- **`AI Factory Project App Link`** (new doctype) — one row per additional
  bench app a project maps to (`project_app` Link + `app_name` Data +
  `role` Select `Frontend`/`Backend`/`Dependency`/`Shared`/`Other` +
  `notes`). Standalone doctype (not an embedded child table) so it can be
  listed/filtered independently; validates: `project_app` and `app_name`
  are required, `app_name` can't equal `project_app` itself or a reserved
  app (`frappe`/`erpnext`), and a given `(project_app, app_name)` pair
  can't be linked twice.
- **`ai_factory.ai_factory.runtime.get_linked_project_apps(project_app)`**
  — returns every `AI Factory Project App Link` row for a project as
  `{"app_name", "role"}` dicts; returns `[]` (never throws) if the doctype
  isn't installed or there are no links.
- **`ai_factory.ai_factory.runtime.resolve_project_environment(project_app)`**
  — read-only resolution helper. Returns `project_app`, `environment`,
  `status`, `site_name`, `app_path`, `bench_path`, `apps_path`, `apps`
  (the project's own app plus every linked app, de-duplicated, primary
  first), and `linked_apps` (the raw link rows). Falls back to sensible
  defaults (`Development`/`Active`/factory-wide site/computed path) when
  the project has no registry record yet. Never creates an app, runs a
  bench command, or writes to the registry.
- **`ai_factory.api.get_project_environment(project_app)`** (whitelisted)
  — thin wrapper exposing `resolve_project_environment` to the client.

### Validation
- `resolve_project_environment` returns a concrete `site_name` and `apps`
  list for a project with no linked apps (falls back to `[project_app]`
  and the factory-wide default site) and for one with multiple
  `AI Factory Project App Link` rows (primary app first, then each linked
  app, de-duplicated).
- Linking the same `(project_app, app_name)` pair twice, self-linking, or
  linking a reserved app name (`frappe`/`erpnext`) all throw at
  validation.
- `ensure_project_app` is unchanged — `resolve_project_environment` /
  `get_linked_project_apps` never call it or write to `AI Factory Project
  App` / `AI Factory Project App Link`.

### Version
- Bumped to 15.3.2 (`ai_factory/__init__.py`).

## 15.3.1 — Project Lifecycle & Status

Roadmap build 15.3.1 (Phase 2.3). 15.3.0 gave every `AI Factory Project
App` a `status` field, but it was still a plain `Active`/`Inactive` toggle
with no rules about how a project moves between states. This build turns
`status` into an explicit lifecycle — `Planning`/`Active`/`Paused`/
`Retired` — with enforced transitions, and makes `Retired` mean something
operationally: retired projects disappear from the Command Center's
Project App selector.

### Added
- **`AI Factory Project App.status`** — Select options changed from
  `Active`/`Inactive` to `Planning`/`Active`/`Paused`/`Retired` (default
  still `Active`).
- **`AIFactoryProjectApp.validate_status_transition`**
  (`ai_factory_project_app.py`) — enforces `PROJECT_STATUS_TRANSITIONS`:
  `Planning` -> `Active`/`Retired`; `Active` -> `Paused`/`Retired`;
  `Paused` -> `Active`/`Retired`; `Retired` is terminal. Re-saving without
  changing status is always allowed; new records skip the check (there is
  no previous status to validate against).
- **`ai_factory.patches.v15_3.migrate_project_lifecycle_status`**
  (post-model-sync patch) — remaps any existing `status = "Inactive"` row
  to `Paused` (the closest lifecycle equivalent — "temporarily excluded,"
  not "decommissioned"). Idempotent.

### Changed
- **`ai_factory.api.get_available_apps`** — now excludes `Retired`
  projects from the Command Center's Project App selector, even if the
  app is still installed on the site.

### Validation
- Status transitions are rejected with a clear message when illegal (e.g.
  `Retired` -> `Active` throws); legal transitions and no-op re-saves
  succeed.
- Existing rows with `status = "Inactive"` become `Paused` after
  migration; the patch is a no-op on a second run.
- `Retired` projects no longer appear in `get_available_apps`, even when
  `runtime_enabled = 1` and the app is installed.

### Version
- Bumped to 15.3.1 (`ai_factory/__init__.py`).

## 15.3.0 — Project Registry Foundation

Roadmap build 15.3.0 (Phase 2.3). Every AI Command has always carried its
target app as a free-text `project_app` string; `ensure_project_app`
already upserted an `AI Factory Project App` row per app as a side effect,
but that row only recorded runtime bookkeeping (path, whether AI Factory
created it, last-checked time) — no repo, environment, or lifecycle
status. This build turns that existing row into the actual first-class
project registry the roadmap calls for, and backfills it for any
`project_app` value that predates the row ever being created.

### Added
- **`AI Factory Project App`** (doctype) — three new fields: `status`
  (Select `Active`/`Inactive`, default `Active`), `environment` (Select
  `Development`/`Staging`/`Production`, default `Development`), and
  `repo_url` (Data/URL) under a new "Repository" section. Existing
  `app_name`/`app_path`/`runtime_enabled`/`created_by_ai_factory`/
  `last_checked_at` fields are unchanged.
- **`ai_factory.patches.v15_3.backfill_project_registry`** (post-model-sync
  patch) — creates a registry record for every distinct `AI Command.
  project_app` value that doesn't already have one (e.g. commands created
  before the registry existed). Only ever inserts new `AI Factory Project
  App` rows; never reads or writes `AI Command` itself.

### Validation
- `AI Factory Project App` gains the three new fields with the defaults
  above; existing rows keep their current `app_name`/`app_path`/
  `runtime_enabled`/`created_by_ai_factory`/`last_checked_at` values
  untouched (new fields fall back to their column default on migrate).
- Backfill patch is idempotent: running it twice does not create
  duplicate registry rows, and it never modifies an `AI Command` record.
- `ensure_project_app` / `get_available_apps` / Command Center's Project
  App selector are unchanged — they already read/write this same doctype.

### Version
- Bumped to 15.3.0 (`ai_factory/__init__.py`).

## 15.2.3 — Build Controller approval action controls (follow-up)

Follow-up within the same version: clicking "Run Next Roadmap Build" could
already reach `Waiting Approval` correctly, but the Command Center gave no
way to act on it. Added a status panel + three action buttons wherever a
Build Controller is awaiting approval — no version bump, since this
completes 15.2.3's own roadmap-runner UI rather than starting new work.

### Added
- **`ai_factory.ai_factory.build_controller.approve_and_run_build_controller(controller_name)`**
  — the "Update and Run" primary action: approves (reusing
  `approve_build_controller`'s own logic/audit) then immediately calls
  `run_build_controller`, in one click. System Manager only. Never
  bypasses approval for Semi-Autonomous (or any) mode — it only ever acts
  on a controller that already required, and has just received, explicit
  approval; nothing here skips the approval gate itself.
- **Command Center**: a Build Controller status panel (Build Controller /
  Controller Status / Approval Required / Approval Status / Automation
  Mode / Roadmap Build) now loads on page load and after every relevant
  action — not only right after clicking "Run Next Roadmap Build" — so a
  controller left `Waiting Approval` from an earlier visit is still
  actionable. **Approve**, **Update and Run**, and **Reject** buttons
  appear only while `approval_status` is `Pending`; each refreshes the
  panel (and the roadmap summary) afterward. Approve keeps the controller
  visible without starting execution (`controller_status` only moves
  `Waiting Approval` -> `Ready`); Reject moves `approval_status` to
  `Rejected` and `controller_status` to `Cancelled` (no `Rejected` state
  exists for `controller_status` in the current model) without invoking
  Claude Code.
- **Audit**: `approve_build_controller`/`reject_build_controller` messages
  now read literally "CEO approved/rejected build controller `<code>`
  (`<user>`)"; a new event type `CEO Approved And Ran Build Controller`
  covers the combined action distinctly from a plain approve.

### Version
- Stays 15.2.3 (`ai_factory/__init__.py`) — this build completes the same
  release's roadmap-runner UI rather than opening a new one.

## 15.2.3 — Allow Factory Core Self-Development

A scoped, explicitly-requested loosening of one existing safety guard, not a
general relaxation: `ai_factory.ai_factory.runtime.CORE_APPS_NEVER_TARGETABLE`
previously blocked `project_app` from ever being `frappe`, `erpnext`, or
`ai_factory`. It now blocks only `frappe`/`erpnext` — `ai_factory` is
temporarily allowed so the roadmap/CTO-planning/Build-Controller pipeline
built in 15.2.0-15.2.2 can actually target AI Factory's own codebase for
Phase 2 self-development automation, which was the whole point of that
pipeline existing. Every other safety rule is untouched: the blocked
destructive-command list, `enable_real_development`/`enable_claude_execution`
gates, execution locking, project-app-name format validation, and the
path-traversal check in `get_target_paths_for_app` all apply to `ai_factory`
exactly as they already do to every other project app.

### Changed
- **`CORE_APPS_NEVER_TARGETABLE`** (`runtime.py`) — narrowed from
  `{"frappe", "erpnext", "ai_factory"}` to `{"frappe", "erpnext"}`, with a
  comment marking this temporary and noting it should be re-tightened after
  the automation roadmap completes. This one constant is the single
  enforcement point for all three of its call sites
  (`ensure_project_app`, `get_target_paths_for_app`, `run_migrate`'s
  install-on-site check), so this narrowing applies consistently
  everywhere `project_app`/target-app validation happens — nothing else
  needed to change.
- **Practical effect**: `project_app = "ai_factory"` no longer throws
  "reserved app name" at AI Command creation; Claude Code Agent, File
  Change Capture, Test Runner, Build Runner, and Migration Runner can all
  now operate against `apps/ai_factory` the same way they already operate
  against any other target app. `ensure_project_app("ai_factory")` always
  resolves to the already-installed app directory (never attempts
  `bench new-app ai_factory`); `run_migrate`'s deployment-agent step
  always finds `ai_factory` already installed (never attempts
  `bench install-app ai_factory`) — both existing idempotency checks
  handle this correctly with no code change needed there.

### Validation
- `ensure_project_app("ai_factory")` no longer throws; `frappe`/`erpnext`
  still throw "reserved app name" exactly as before.
- `get_target_paths_for_app` resolves a real path for `ai_factory`;
  still throws for `frappe`/`erpnext`.
- Project-app name format validation, path-traversal checks, the blocked
  destructive-command list, and the `enable_real_development` gate are
  unmodified and still apply.
- Command Center's Project App selector includes `ai_factory` (it was
  already in `frappe.get_installed_apps()`, which `get_available_apps`
  already lists — no UI change was needed for this to appear).
- `create_ai_command` successfully creates an AI Command with
  `project_app="ai_factory"` for both `Full Pipeline` and
  `Semi-Autonomous` automation mode without being blocked at creation.
  Actually letting a live Claude Code process modify `ai_factory`'s own
  running source was deliberately left untriggered by this validation
  pass — see Remaining Risks in the build's final report — since
  starting a real self-modifying execution is a separate, deliberate
  action for whoever operates this going forward, not something that
  should happen as a side effect of validating a permission change.

### Version
- AI Factory bumped 15.2.2 -> 15.2.3 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.2.2 — Autonomous Build Controller

Phase 2.2 concludes its minimum-viable-automation foundation. This build
connects the roadmap/planning system to the REAL execution pipeline for
the first time: Roadmap Runner -> AI CTO Planning Engine -> Prompt
Compiler -> existing Claude Code runtime pipeline -> Review/Test ->
Deployment -> Audit -> Roadmap update. It reuses the existing Phase 1
pipeline end to end — no preflight validation, Claude Code connector,
file change capture, test/build/migrate stage, audit logging, or
execution lock is bypassed or duplicated. Default behavior remains safe:
Manual mode runs one build and stops; Semi-Autonomous runs one build,
updates the roadmap, and waits for a human to approve continuing;
Autonomous mode may continue on its own but only while every safety gate
below passes, with `max_auto_steps` defaulting to 1.

### Added
- **AI Factory Build Controller** (`ai_factory_build_controller`) — one
  record per roadmap-build execution attempt: links to the roadmap, CTO
  plan, and roadmap build; controller/approval status; automation mode
  and execution scope; selected primary agent; a truncated generated-
  prompt preview; result/failure summaries; and autonomy fields
  (`continue_after_success`, `max_auto_steps` 1-10, `current_step_number`).
  `autoname: field:controller_code`. `approval_status = Approved`
  auto-stamps `approved_by`/`approved_at`; `controller_status = Failed`
  auto-fills a `failure_reason` if none was captured.
- **`ai_factory.ai_factory.build_controller`** — new module with all 11
  spec'd helpers: `create_build_controller_for_next_build`,
  `create_build_controller_for_plan`, `approve_build_controller`,
  `reject_build_controller`, `run_build_controller`,
  `run_next_roadmap_build`, `continue_autonomous_builds`,
  `update_controller_from_execution`, `finalize_build_controller`,
  `get_active_build_controller`, `get_build_controller_summary` — plus
  `pause_build_controller` (backs the Dashboard's "Pause Controller"
  action; requests cancellation via the existing runtime
  `cancel_execution`, never a custom cancellation path) and
  `build_roadmap_execution_plan`, the pure function that composes the
  Claude-facing development plan text from the roadmap build + CTO plan
  (role header, official AI Factory description, current version, target
  build version, roadmap build objective, development plan, technical
  scope, acceptance criteria, validation checklist, selected agents,
  dependencies summary, risk summary, automation mode, safety rules, final
  output requirements). All mutation helpers are System Manager only.
- **Roadmap-to-runtime prompt generation, without duplicating the runtime
  engine**: a single, backward-compatible branch was added to
  `runtime._build_cto_plan` — when an AI Command carries a `roadmap_build`
  reference, its plan text comes from `build_roadmap_execution_plan`
  instead of the generic CEO-command-based generator; every other AI
  Command (every existing freehand CEO Command) takes the exact same path
  as before, byte-for-byte unchanged. Falls back to the generic plan on
  any failure, so a roadmap-plan bug can never break plan generation
  outright.
- **AI Command** gained 3 new fields (`roadmap_build`, `cto_plan`,
  `build_controller`, all read-only Links, in a new collapsible "Roadmap
  Execution" section) — empty for a normal freehand CEO Command, set only
  when the Build Controller started the execution. This is the field
  support the spec asked for ("roadmap_build reference if current
  execution record supports custom fields... controller reference if
  supported") — it didn't exist before this release, so it was added.
- **Execution wiring**: `run_build_controller` creates a normal AI Command
  via the existing `ai_factory.api.create_ai_command` and starts it via
  the existing `runtime.start_development_execution` — the exact same
  entry points every CEO Command already uses. Re-verifies (fresh, at run
  time, not just at plan-generation time) the execution lock, that no
  other Build Controller is Running, the build's dependencies, and the
  selected agent's certification/readiness before starting; blocks with a
  clear reason instead of throwing when any of these aren't ready. If
  starting the pipeline itself fails, the controller and roadmap build are
  both marked Failed with the same reason rather than left stuck Running.
- **Roadmap status updates**: starting a controller marks the roadmap
  build Running (with `execution_id` stored); a Completed execution marks
  the roadmap build Completed and refreshes roadmap progress; a Failed
  execution marks the roadmap build Failed with the failure reason and
  refreshes roadmap progress, and never continues.
- **Semi-Autonomous continuation**: after a successful Semi-Autonomous
  build, the controller's `result_summary` is appended with "Build
  completed. Next roadmap build is ready for approval." — the next build
  is never started automatically; `run_next_roadmap_build`/the Command
  Center action are how a human continues it.
- **Autonomous mode safety gates** (`_autonomous_stop_reason`, checked
  fresh before every continuation step, not assumed from stale state):
  stops if the previous execution failed or was flagged Blocked risk, if
  `max_auto_steps` is reached, if the runtime execution lock is active or
  another Build Controller is Running, if the roadmap has no next build or
  its dependencies aren't complete, if the next build's `approval_policy`
  is CEO/System-Manager-Approval-Required, if its `estimated_complexity`
  is Critical, if the selected agent's certification/readiness requires
  approval, or if runtime health is Failed. Any one of these being true
  stops the chain and logs why; none of them being true is required to
  continue even one more step.
- **Command Center**: a "Run Next Roadmap Build" button (System Manager
  only) using the active roadmap and the existing Automation Mode
  selector — creates/reuses the CTO plan, creates/reuses a Build
  Controller, and starts execution or reports why it's waiting (approval,
  blocked, etc.). The existing CEO Command flow is completely untouched;
  nothing forces a freehand command through the roadmap.
- **Dashboard**: a new "Autonomous Build Controller" card (controller
  status, current roadmap build, automation mode, runtime execution
  status, next build, approval status, last result) wired into
  `runtime.refresh_dashboard` via a lazily-imported, defensively-wrapped
  `build_controller.get_build_controller_summary` call.
- **AI Factory Workspace**: reorganized into logical groups — Command
  Center, Runtime, Agents, Roadmap & Planning, Automation, Audit &
  Knowledge — with links added for AI Factory Roadmap/Roadmap Phase/
  Roadmap Build/CTO Plan/Build Controller and every Phase 2.1 Agent
  Architecture DocType (Agent, Agent Assignment, Prompt Template, Agent
  Memory, Skill, Tool, Agent Skill, Agent Tool, Agent KPI, Agent Handoff,
  Agent Specialization, Agent Learning Event, Agent Certification, Agent
  Readiness Check). No existing link duplicated.
- **AI Runtime Audit Log** `event_type` gained 10 new options: `Build
  Controller Created`, `Build Controller Approved`, `Build Controller
  Rejected`, `Build Controller Started`, `Build Controller Blocked`,
  `Prompt Generated From Roadmap`, `Runtime Execution Linked`, `Build
  Completed`, `Build Failed`, `Autonomous Continuation Stopped`. The full
  compiled prompt is never stored in the audit log — only a truncated
  (~1500 char) preview; the complete roadmap-derived plan lives on the
  linked AI Command's existing `ai_cto_plan` field, same as any other
  execution's plan.

### Permissions
- **AI Factory Build Controller**: System Manager (full CRUD) + `All` role
  (read-only). Creating, approving, rejecting, running, and continuing
  controllers is System Manager only (`frappe.only_for`); normal users
  cannot run autonomous builds. `update_controller_from_execution` itself
  has no extra gate (a read/sync helper), but everything it can trigger
  (`finalize_build_controller` and the roadmap mutations underneath it)
  remains System Manager gated.

### Notes
- `generate_runtime_audit_report`'s own report format was intentionally
  left unmodified — controller/roadmap/CTO-plan context is captured as
  separate audit log entries (tagged to the execution once it exists)
  rather than by changing that existing report generator, to avoid a
  riskier touch to an established function this release didn't need to
  change.
- Autonomous continuation only ever advances one step per
  `continue_autonomous_builds` call, since execution is asynchronous
  (`frappe.enqueue`) — further steps happen when
  `finalize_build_controller` (invoked once that execution completes)
  calls it again, bounded by `max_auto_steps`.

### Version
- AI Factory bumped 15.2.1 -> 15.2.2 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.2.1 — AI CTO Planning Engine

Phase 2.2 continues. This build reads the roadmap, identifies the next
eligible build, validates its dependencies, selects agents (preferring
certified/ready ones), and generates a structured development plan. It
does **not** execute the next build automatically, does **not** invoke
Claude Code from the roadmap, and does **not** replace the existing CEO
Command pipeline — plan preparation only. Existing Phase 1 runtime, Phase
2.1 Agent Architecture, and 15.2.0 Roadmap Runner behavior is unchanged.

### Added
- **AI Factory CTO Plan** (`ai_factory_cto_plan`) — a structured, generated
  development plan for one roadmap build (objective, development plan,
  technical scope, selected agents, dependency/risk summaries, approval
  requirement, acceptance criteria, validation checklist). `autoname:
  field:plan_code`. One active (non-Superseded/Rejected) plan per
  roadmap_build is enforced at the DocType level; approving a plan
  auto-stamps `approved_by`/`approved_at` if not already set.
- **`ai_factory.ai_factory.cto_planning`** — new module with 9 helpers:
  `generate_cto_plan_for_next_build`, `generate_cto_plan_for_build`,
  `get_latest_cto_plan`, `approve_cto_plan`, `reject_cto_plan`,
  `supersede_old_cto_plans`, `check_build_dependencies`,
  `select_agents_for_roadmap_build`, `build_cto_development_plan`. Plan
  generation is idempotent per roadmap_build — calling it again returns
  the existing active plan rather than creating a duplicate. Never invokes
  Claude Code; never writes outside `AI Factory CTO Plan`.
- **Agent selection** (`select_agents_for_roadmap_build`) — ranks
  candidates by certification: Certified/Certified with Conditions first,
  then active-but-uncertified, and only falls back to a Failed/Revoked
  agent when nothing else is selectable (always sets `approval_required`
  in that case). Candidate lists come from the build's own `primary_agent`
  seed hint, its `default_division` (with the same frontend/UI vs.
  report/dashboard keyword refinement `assignments.
  select_claude_code_agent_code` already uses for Engineering Division),
  and a KPI performance-grade check as a lightweight "skills/specialization
  if available" signal. Every Full Pipeline plan includes Review & Test
  Agent as a supporting agent; Knowledge Engineer is included whenever
  active; Deployment Agent is added when the build's text mentions
  deployment/install/migrate/build/release/runtime operation.
- **Dependency validation** (`check_build_dependencies`) — reuses the same
  `dependency_versions` semantics as `roadmap.get_next_roadmap_build`; a
  build with unmet dependencies gets a `Blocked` plan with the missing
  versions named, never a thrown error.
- **Planning preview API** — `preview_next_cto_plan(roadmap_code=None,
  automation_mode=None)` and `preview_cto_plan_for_build(build_version,
  roadmap_code=None, automation_mode=None)`, both System Manager only.
  Generate-or-retrieve the plan and return it in full; never execute
  Claude Code or start runtime execution; friendly error if there's no
  active roadmap or nothing left to plan.
- **Command Center**: a "Preview AI CTO Plan" button (System Manager only,
  next to the existing Development Roadmap summary panel) opens a dialog
  with the next build's plan — build, planning status, primary/supporting
  agents, approval requirement, and the full development plan text. Does
  not execute anything.
- **Dashboard**: the Development Roadmap card now also shows Planning
  Status, Approval Required, and Selected Primary Agent for the next
  build's latest plan (if one has been generated) — wired into
  `runtime.refresh_dashboard` via a lazily-imported, defensively-wrapped
  `cto_planning.get_latest_cto_plan` call that can never break the rest of
  the dashboard.
- **AI Runtime Audit Log** `event_type` gained 6 new options: `CTO Plan
  Generated`, `CTO Plan Approved`, `CTO Plan Rejected`, `CTO Plan Blocked`,
  `CTO Plan Superseded`, `Agent Selection Warning`.

### Permissions
- **AI Factory CTO Plan**: System Manager (full CRUD) + `All` role
  (read-only) — same convention as every other AI Factory DocType.
  Generating, approving, rejecting, and superseding plans is System
  Manager only (`frappe.only_for`); any user with read access can view an
  existing plan via `get_latest_cto_plan`.

### Notes
- Skills/Specialization integration (spec: "if available") is
  intentionally lightweight in this release — no roadmap build currently
  maps to a specific required skill or specialization category, so the
  only concrete signal used today is KPI `performance_grade` (flagging D/F
  grades as a risk note). A build↔skill/specialization mapping is left for
  a future release.
- Execution scope for every generated plan is fixed to `Full Pipeline` —
  roadmap builds have no per-build execution-scope hint of their own yet,
  and Full Pipeline is the system-wide default established in 15.2.0.

### Version
- AI Factory bumped 15.2.0 -> 15.2.1 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.2.0 — Roadmap Runner

Phase 2.2 (Minimum Viable Automation) begins. This build adds the roadmap
storage/tracking foundation only — it does **not** execute builds
automatically, does **not** generate Claude prompts, and does **not**
replace the existing CEO Command pipeline. Existing Phase 1 runtime and
Phase 2.1 Agent Architecture behavior is unchanged: Execution Scope keeps
its four existing options with Full Pipeline as the default, and Manual
Automation Mode behaves exactly as every prior release.

### Added
- **AI Factory Roadmap** (`ai_factory_roadmap`) — top-level roadmap record
  (name/code/type, status, automation_mode, start/current/target version,
  owner, rolled-up progress fields). `autoname: field:roadmap_code`.
- **AI Factory Roadmap Phase** (`ai_factory_roadmap_phase`) — one phase
  under a roadmap (code/title/number, objective/description, status,
  version range, `depends_on_phase`, default automation mode, rolled-up
  build counts). Active roadmap+phase_code combination is enforced unique.
- **AI Factory Roadmap Build** (`ai_factory_roadmap_build`) — one build
  under a phase (version/title/code, objective/description/business
  value, approval_policy, automation_mode, default_division,
  primary_agent, estimated_complexity, acceptance criteria/validation
  checklist, dependency_versions, timing). `autoname: field:build_code`.
  Active roadmap+build_version combination is enforced unique; `status =
  Completed` auto-stamps `completed_at` if not already set.
- **`ai_factory.ai_factory.roadmap`** — new module with 9 helpers:
  `initialize_factory_roadmap`, `get_active_factory_roadmap`,
  `get_roadmap_progress`, `get_next_roadmap_build`,
  `mark_roadmap_build_running`, `mark_roadmap_build_completed`,
  `mark_roadmap_build_failed`, `refresh_roadmap_progress`,
  `get_remaining_roadmap_builds`. All mutation helpers are System-Manager
  gated (`frappe.only_for`); read helpers are usable by any user with the
  DocTypes' existing `All`-role read access. None of these execute Claude
  Code or generate prompts — pure tracking only.
- **Master roadmap seed** — `ai_factory.patches.v15_2.seed_factory_roadmap`
  (added to `patches.txt` after the v15_1 agent-seeding patches, so
  `primary_agent` Links resolve) seeds "AI Software Factory v15 Master
  Roadmap" (`ai_factory_v15_master_roadmap`) idempotently: Phase 1 (Runtime
  MVP, Completed, no enumerated builds), Phase 2.1 (Agent Architecture,
  Completed, 13 builds 15.1.0–15.1.12 all Completed), Phase 2.2 (Minimum
  Viable Automation, Running — 15.2.0 Running→Completed by this release,
  15.2.1/15.2.2 Pending), and Phases 2.3–2.9 (Project Registry through
  Knowledge Engine & Factory OS Preparation, Pending, 5–6 suggested builds
  each). 55 builds total, every one carrying objective, description,
  business value, approval_policy, automation_mode, default_division,
  primary_agent (where a seeded agent fits), estimated_complexity,
  acceptance criteria, validation checklist, dependency_versions, and a
  roadmap-wide sequence number.
- **Automation Mode** field on **AI Command** (Select: Manual /
  Semi-Autonomous / Autonomous, default Manual) — stored with the
  execution for future automatic roadmap planning. Does not change
  execution behavior this release. Added to the Command Center form next
  to Execution Mode, with a friendly note ("Automation Mode is prepared.
  Automatic roadmap execution will activate in upcoming builds.") shown
  when Semi-Autonomous/Autonomous is selected. `ai_factory.api.
  create_ai_command` gained an `automation_mode` parameter (default
  "Manual") stored as-is.
- **Command Center roadmap summary** — a new "Development Roadmap" panel
  next to Recent AI Commands showing Active Roadmap, Current Version,
  Progress, Next Build, and Automation Mode, backed by
  `ai_factory.ai_factory.roadmap.get_roadmap_progress`.
- **Dashboard "Development Roadmap" card** — a new sidebar card (next to
  the existing AI Factory Version card) showing Active Roadmap, Current
  Phase, Next Build, Completed/Total Builds, and a progress bar. Wired
  into `ai_factory.ai_factory.runtime.refresh_dashboard` via a lazy import
  of `get_roadmap_progress` (never raises, so a roadmap failure can't break
  the rest of the dashboard). No existing card removed or restructured.
- **AI Runtime Audit Log** `event_type` gained 4 new options: `Roadmap
  Initialized`, `Roadmap Progress Refreshed`, `Roadmap Build Status
  Changed`, `Roadmap Next Build Calculated` — written by the roadmap
  module via the existing `create_audit_log` (never blocks/raises, same
  5s dedup window). "Next build calculated" is logged once per
  `refresh_roadmap_progress` call (i.e. after initialize/mark_*), not on
  every dashboard poll.
- Workspace sidebar links for all 3 new DocTypes under the existing "AI
  Factory" card.

### Permissions
- All 3 new DocTypes: System Manager (full CRUD) + `All` role (read-only)
  — matching the existing AI Command / AI Runtime Audit Log convention.
  Normal users can read roadmap state; only System Manager can
  initialize, edit, or refresh it.

### Version
- AI Factory bumped 15.1.12 -> 15.2.0 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.1.12 — Agent Form Button Cleanup

Pure frontend cleanup — no backend methods removed, no DocTypes touched, no
dashboard redesign, no Phase 2.2 work. All 8 existing AI Factory Agent form
actions call the exact same whitelisted methods with the exact same
arguments and render the exact same dialogs as before; only how they're
grouped and gated changed.

- Grouped AI Factory Agent form actions into clean button menus.
- Moved prompt, performance, workflow, certification, and admin actions
  into groups.
- Restricted admin/certification actions to System Manager.
- Prevented duplicate form buttons on refresh.
- Improved Agent Management form usability.

### Changed
- **`ai_factory_agent.js`** — the 8 top-level header buttons (Preview
  Compiled Prompt, View Performance KPI, View Handoff Inbox, View
  Specialization Summary, Run Readiness Check, Certify Agent, Apply
  Default Role Profile, Force Refresh Role Profile) are now grouped into 5
  dropdown menus via `frm.add_custom_button`'s third argument:
  - **Prompt** — Preview Compiled Prompt
  - **Performance** — View Performance KPI, View Specialization Summary
  - **Workflow** — View Handoff Inbox
  - **Certification** — Run Readiness Check, Certify Agent
  - **Admin** — Apply Default Role Profile, Force Refresh Role Profile
- **Client-side visibility**: the Certification and Admin groups are only
  added when `frappe.user.has_role("System Manager")` — Prompt/Performance/
  Workflow stay unconditionally visible per spec ("safe view actions can
  remain visible to users with proper read access"). This is a UI-layer
  cleanup on top of an *unchanged* server-side gate: all 8 underlying
  whitelisted methods (`preview_compiled_agent_prompt`,
  `get_agent_kpi_summary`, `get_agent_inbox_summary`,
  `get_agent_specialization_view`, `run_readiness_check_view`,
  `certify_agent_view`, `apply_agent_role_profile_view` ×2) already enforce
  `frappe.only_for("System Manager")` since the release that introduced
  each of them — none of that changed. `AI Factory Agent`'s own DocType
  permissions (System Manager only, no `All` role grant) are also
  unchanged and out of scope for this release, so in practice only System
  Managers can reach this form at all today regardless.
- **Duplicate-button fix**: `refresh(frm)` now calls
  `frm.clear_custom_buttons()` before re-adding the grouped buttons —
  `refresh` fires more than once per form lifecycle (initial load, save,
  and the two Admin actions that call `frm.reload_doc()` themselves), and
  without clearing first, every one of those would have appended a second
  copy of every button.
- Standard Save/Print/Menu buttons untouched.

### Version
- AI Factory bumped 15.1.11 -> 15.1.12 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.1.11

**Dashboard fix: Agent Certification & Readiness summary.** Bug-fix release
— no new DocTypes, no redesign, no backend feature removed. Fixes a
misleading main-dashboard summary: "Agents With Verified Skills" always
read 0 (the default seed never sets `is_verified`), "Certified Agents"
always read 0 (the real seed data lands agents in "Certified with
Conditions", which a literal `certification_status == "Certified"` filter
excludes), and the resulting 0/0/3 pattern read as broken/duplicated even
though "Production Ready Agents" itself was never actually duplicated in
code (verified — see Validation performed).

### Fixed
- **`ai_factory.ai_factory.skills.get_skills_tools_summary`**: added
  `agents_with_skills` (distinct agents with >= 1 active skill assignment,
  regardless of verification) alongside the existing
  `agents_with_verified_skills` (kept for any future Agent-Management view,
  no longer rendered on the main dashboard).
- **`ai_factory.ai_factory.certification.get_certification_dashboard_summary`**:
  - `certified_count` now counts `certification_status` in (`Certified`,
    `Certified with Conditions`) — spec section 3. With real seed data this
    changes the metric from 0 to 6.
  - Added `active_agents_count` (same `AI Factory Agent` active filter
    `ai_factory.ai_factory.agents.ACTIVE_FILTERS` already uses elsewhere)
    and `agents_needing_attention_count` (`certification_status` in
    `Failed`/`Revoked`/`Expired` **OR** `readiness_level = 'Not Ready'` — an
    OR-based net per spec section 3, not just a status filter).
  - `failed_count` kept as a backward-compatible alias of the same value
    under the old key name; `conditions_count` also still returned.
  - `latest_readiness_checks` is still returned (spec: "do not remove
    backend certification features") but is no longer rendered on the main
    Dashboard card — see below.
- **New safety net** (`ai_factory.ai_factory.certification`):
  `_deduplicate_active_certifications` — if more than one
  `AI Factory Agent Certification` is ever `is_active=1` for the same
  (agent, certification_type) pair (should never happen given
  `certify_agent`'s own upsert, but this repairs it if it ever does), keeps
  the most recently certified one active and marks the rest `is_active=0`
  — never deletes anything. Live data checked: **no duplicates existed**
  (see Validation performed) — this is a defensive fix, not evidence of a
  live bug.
- **New helpers**: `refresh_agent_certification_summary()` (dedup +
  fresh `get_certification_dashboard_summary()`, callable anytime) and
  `recalculate_all_agent_readiness()` (dedup + re-certify every active
  agent from current data — the same operation `seed_default_agent_certifications`
  now delegates to, kept under its own name for the existing patch).
- **Dashboard**: the "Agent Certification & Readiness" card now shows
  exactly the 5 metrics spec section 5 recommends — Active Agents, Agents
  With Skills, Certified Agents, Production Ready Agents, Agents Needing
  Attention — replacing the old 4-metric table (Certified/Production
  Ready/Conditions/Failed) plus its "Latest Readiness Checks" detail table,
  which is no longer shown on the main dashboard (still available from the
  backend for a future Agent Management view). The "Agent Skills & Tools"
  card had its "Agents With Verified Skills" row removed (the same number,
  correctly named "Agents With Skills", now lives on the Certification
  card instead — showing it in both places would recreate the exact
  "duplicate metric" problem this release fixes).
- **Data refresh**: new `refresh_agent_certification_data` post-model-sync
  patch explicitly re-certifies every active agent from current data on
  this and future migrations — the existing 15.1.9
  `seed_default_agent_certifications` patch already ran on any
  already-migrated bench and won't re-fire on its own just because its
  underlying function changed.

### Version
- AI Factory bumped 15.1.10 -> 15.1.11 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.1.10

**Agent Role Profiles & Professional Identity.** Populates every default AI
Factory Agent with a professional role definition — description,
responsibilities, system prompt, Frappe/ERPNext/ERPCloud guidelines, and
allowed/blocked tools — completing the "professional employee" identity
layer for Phase 2.1. This is a content/data release, not new architecture:
no new DocTypes, no new runtime behavior, no redesign of anything. No
Project Registry, no Work Order Engine, no Multi-Agent Orchestrator, no
Roadmap Runner, no Autonomous Build Controller.

### Added
- **`ai_factory.ai_factory.role_profiles`** — `DEFAULT_ROLE_PROFILES`, one
  entry per 15.1.0 default agent (AI CTO Agent, Solution Architect, Frappe
  Backend Engineer, Frontend/UI Engineer, Report & Dashboard Engineer,
  Review & Test Agent, Deployment Agent, Knowledge Engineer, Work Order
  Manager), each populating `job_title`/`description`/`responsibilities`/
  `system_prompt`/`frappe_guidelines`/`erpnext_guidelines`/
  `erpcloud_guidelines`/`blocked_tools`/`allowed_tools` — every one of
  these 9 fields already existed on `AI Factory Agent` since 15.0.0/15.1.0
  and every one except `description` was already read by
  `ai_factory.ai_factory.prompts`' existing block builders (see below).
  `frappe_guidelines`/`erpnext_guidelines`/`erpcloud_guidelines` are
  identical shared text across all 9 agents (spec section 4); the other 6
  fields are agent-specific (spec section 3).
- **Safe-update semantics**: `apply_agent_role_profile(agent_code,
  force=False)` — per field, a blank value is always populated; a field
  already holding exactly this module's own default text is left alone
  (already correct, which is what makes re-applying idempotent); anything
  else (real customization) is skipped unless `force=True`. Never
  overwrites a System Manager's own edits unless they explicitly ask for a
  force refresh. `apply_default_agent_role_profiles(force=False)` is the
  bulk wrapper over every default agent code.
- **Helpers**: `apply_default_agent_role_profiles`, `get_agent_role_profile`
  (the reference default template for an agent_code), and
  `get_agent_professional_identity` (a concise summary of what's *actually*
  populated on the agent right now — job_title/description/division plus
  has_responsibilities/has_system_prompt/has_*_guidelines/has_*_tools
  booleans). All defensive by design, matching every other module in this
  app — a missing agent_code or unexpected DB error is logged
  (`logs/ai_factory_role_profiles.log`) and skipped, never raised.
- **Seed**: `apply_default_agent_role_profiles` patch, placed right after
  `seed_default_agents` in `patches.txt` (before every other seed) so a
  fresh install's initial `AI Factory Agent Certification` records score
  correctly on "Agent Profile Complete" (job_title/system_prompt already
  populated by the time certifications are computed). Idempotent by
  construction (see safe-update semantics above).
- **Prompt compiler**: `build_agent_identity_block` (`ai_factory.ai_factory.
  prompts`) now also includes `description` when set — the one field of
  the 9 that no existing block builder read before this release. No other
  prompt-compiler change was needed: `responsibilities`, `system_prompt`,
  `frappe_guidelines`/`erpnext_guidelines`/`erpcloud_guidelines`, and
  `allowed_tools`/`blocked_tools` were already wired in as far back as
  15.1.0-15.1.2 — this release's real effect on compiled prompts is simply
  that those sections are no longer empty for the 9 default agents.
- **Dashboard**: new minimal "Agent Role Profiles" card — profiles
  completed (out of active agents), profiles missing responsibilities,
  profiles missing system prompt — via a new, deliberately
  permission-agnostic `get_role_profile_dashboard_summary()` (raw
  `frappe.db.sql`, not `frappe.get_all`), same pattern as
  `get_skills_tools_summary`.
- **Agent Management**: "Apply Default Role Profile" (force=false) and
  "Force Refresh Role Profile" (force=true, behind a confirmation dialog
  since it can discard real customization) buttons on the AI Factory Agent
  form, both backed by a new System-Manager-only
  `apply_agent_role_profile_view` API.
- **Audit**: every apply (seed or button) logs `agent_code`,
  `fields_populated`, `skipped_custom_fields`, and the `force` flag to
  `logs/ai_factory_role_profiles.log` — an agent-lifecycle event, not
  execution-scoped, same reasoning `ai_factory.ai_factory.agents` already
  uses for agent create/disable/retire (not `AI Runtime Audit Log`).

### Remaining risks
- The "already holds exactly this module's own default text" check is a
  literal string comparison. A System Manager who edits a field to
  something that happens to render identically after Frappe's rich-text
  editor normalizes it (e.g. wraps in `<p>` tags) will have that edit
  treated as customization (correctly preserved) rather than recognized as
  "still effectively the default" — the safe direction to err in, but it
  means `apply_default_agent_role_profiles(force=False)` run after any
  desk-side edit may report that field as `skipped_custom_fields` even if
  the visible text is unchanged.

### Version
- AI Factory bumped 15.1.9 -> 15.1.10 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.1.9

**Agent Certification & Readiness.** Completes Phase 2.1 Agent Architecture.
Lets AI Factory Agents be marked ready (or not) for real runtime work based
on their skills, tools, KPIs, specialization, permissions, and safety
requirements. No Project Registry, no full Work Order Engine, no
Multi-Agent Orchestrator, no Roadmap Runner, no Autonomous Build
Controller, and no redesign of the Command Center, Dashboard, or existing
runtime execution pipeline beyond the sections described below — this is
the first release that introduces an actual (narrowly-scoped, backward-
compatible) blocking gate into the pipeline.

### Added
- **`AI Factory Agent Readiness Check` DocType** — an append-only log (same
  shape as `AI Factory Agent Learning Event`); `check_title`/`check_code`
  (required, unique, lowercase snake_case, autoname) identify a check;
  `agent`/`agent_code` (required) + optional `certification` link scope it;
  `check_category` (11 options) and `check_status`
  (Passed/Warning/Failed/Not Checked) classify it; `score` (clamped to
  [0, 100]), `message`, `details`, `checked_at`, `is_blocking`, `is_active`
  round it out.
- **`AI Factory Agent Certification` DocType** — an upserted per-(agent,
  certification_type) profile; `certification_title`/`certification_code`
  (required, unique, lowercase snake_case, autoname) identify it;
  `agent`/`agent_code` (required), `certification_type` (9 options),
  `certification_status` (Draft/In Review/Certified/Certified with
  Conditions/Failed/Expired/Revoked), `readiness_level` (Not Ready/
  Limited/Ready/Production Ready), `certification_score`/
  `minimum_required_score` (both Percent, clamped to [0, 100], default
  minimum 70), the 6 `*_verified` booleans, `certification_summary`/
  `conditions`/`failure_reasons`/`recommended_actions`, and
  `certified_by`/`certified_at`/`expires_at`/`is_active`. Validation:
  `certification_score` must be `>= minimum_required_score` when Certified;
  `failure_reasons` required when Failed; `conditions` required when
  Certified with Conditions; a Disabled/Retired/inactive agent can never be
  saved as Certified/Certified with Conditions. Both new doctypes are
  System Manager only (no `All` role grant — "system-managed" per spec,
  the same shape as `AI Factory Agent KPI`/`Specialization`) — normal
  users cannot manage certification/readiness data; only server-side
  (`ignore_permissions`) runtime/system code does.
- **Readiness scoring** (`ai_factory.ai_factory.certification`): a fixed
  100-point rubric across 8 checks — Agent Profile Complete (15), Active
  Status Valid (10), Skills Assigned (15), Tools Assigned And Safe (15),
  KPI Exists And Acceptable (15), Specialization Exists (10), Safety /
  Approval Policy Valid (15), and an optional Recent Memory/Handoff Context
  bonus (5). Only the Tools and Safety checks can set `is_blocking=1` —
  every blocking condition in spec section 5 (agent Disabled/Retired,
  deploy permission without Level 6/7 authority, DB-modify/app-create
  permission without approval, high-risk/destructive tools without runtime
  approval, missing prompt template) is evaluated by exactly one of those
  two checks, never guessed or duplicated. `readiness_level` is derived
  from the score (0-49 Not Ready, 50-69 Limited, 70-89 Ready, 90-100
  Production Ready); `certification_status` is Failed on any blocking
  failure or a score below 70, else Certified with Conditions if there are
  non-blocking warnings, else Certified — a strict reflection of current
  data, so a freshly seeded agent with an incomplete profile or no prompt
  template configured yet can legitimately come out Failed.
- **Helpers**: `run_agent_readiness_check`, `run_all_agent_readiness_checks`,
  `certify_agent`, `get_agent_certification_status`, `get_certified_agents`,
  `agent_is_ready_for_role`, `revoke_agent_certification`,
  `expire_old_certifications`. All defensive by design, matching every
  other module in this app — a missing/inactive agent or an unexpected DB
  error is logged (`logs/ai_factory_certification.log`) and skipped, never
  raised. `certify_agent` never creates a duplicate certification — the
  single active record for (agent, certification_type) is upserted, and
  every readiness check the run produced is backfilled with a link to it.
  `expire_old_certifications` is wired into the existing hourly scheduler
  (`hooks.py`) alongside `clear_stale_execution_locks`.
- **Runtime integration** (spec section 6): `run_controlled_development`
  now consults `check_agent_readiness_for_assignment` right after the
  Builder agent is resolved (the same point Handoff/Learning-event hooks
  already sit) — deliberately conservative: an agent with **no**
  certification record at all always passes (logged as a warning; Phase 1
  compatibility beats a strict gate), and the *only* thing that actually
  blocks assignment is a real, explicit `certification_status` of Failed or
  Revoked, which fails the step with a friendly message instead of a raw
  traceback. `override=True` (available to any future System-Manager-
  facing caller) always bypasses the gate. Verified against real seed data
  that no default Builder-candidate agent (`frappe_backend_engineer`/
  `frontend_ui_engineer`/`report_dashboard_engineer`) is ever blocked by
  this — see Validation performed.
- **Seed**: `seed_default_agent_certifications` (new post-model-sync patch,
  after the skills/tools/kpi/specialization seeds — so readiness checks
  have real data to evaluate) certifies every active default agent under
  "General Readiness". Idempotent — `certify_agent` always upserts, so
  re-running the patch never creates a duplicate; it simply re-evaluates
  against whatever the current data says.
- **Prompt compiler**: `compile_agent_prompt` now also includes the agent's
  current "General Readiness" certification as an "Agent Certification &
  Readiness" section (`build_agent_certification_block`) —
  certification_status/readiness_level/certification_score/
  certification_type/certified_at, plus conditions if any — never
  `failure_reasons`/`recommended_actions` in full. Like Agent Performance
  Context, never omitted: shows "Agent certification not completed yet."
  when none exists.
- **Dashboard**: new minimal "Agent Certification & Readiness" card —
  certified/production-ready/conditions/failed-or-not-ready agent counts
  plus the latest readiness checks system-wide, via a new, deliberately
  permission-agnostic `get_certification_dashboard_summary()` (raw
  `frappe.db.sql`, not `frappe.get_all`) — same pattern as
  `get_skills_tools_summary`. Certification/readiness-check status values
  added to the shared status-badge color map.
- **Agent Management**: "Run Readiness Check" (diagnostics only) and
  "Certify Agent" (runs checks + upserts the certification) buttons on the
  AI Factory Agent form, both backed by new System-Manager-only
  `run_readiness_check_view`/`certify_agent_view` APIs.
- **Audit report**: new "Agent Certification" section — the execution's
  Builder agent's certification status, readiness level, certification
  score, and an explicit Warning/Block line (`BLOCKED — ...` when
  Failed/Revoked, `Conditions apply — ...` when Certified with Conditions,
  else `None`) — looked up fresh at report-generation time, same
  convention as the Agent Performance section. Readiness-check-run/
  certification-created/revoked/expired events are logged to
  `logs/ai_factory_certification.log` (agent-lifecycle events, not
  execution-scoped — same reasoning `ai_factory.ai_factory.agents` already
  uses, not `AI Runtime Audit Log`).

### Remaining risks
- Only `run_controlled_development`'s Builder-agent selection consults the
  readiness gate — Planner/Reviewer/Tester/Deployer/Knowledge role
  assignments are not gated in this version, matching how KPI/learning-event
  tracking for those roles is also limited today (see 15.1.6/15.1.8's own
  "Remaining risks").
- The 100-point rubric is a fixed, opinionated scoring model (spec's own
  numbers); an agent's certification can flip between Certified and Failed
  across re-certifications purely because unrelated data changed (e.g. its
  KPI reliability score moved), which is by design ("Certification should
  reflect current data") but means a certification is not a permanent
  credential — `expires_at` (90 days) and the hourly expiry sweep exist
  precisely because of this.

### Version
- AI Factory bumped 15.1.8 -> 15.1.9 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.1.8

**Agent Learning & Specialization.** Lets AI Factory Agents develop tracked
specialization profiles from their assignments, skills, memory, handoffs,
reviews, and runtime outcomes, so the AI CTO can later make better
assignment decisions. This does not change the underlying AI model or how
Claude Code behaves — it's a structured learning/specialization metadata
layer only. No Project Registry, no full Work Order Engine, no Multi-Agent
Orchestrator, no Roadmap Runner, no Autonomous Build Controller, and no
redesign of the Command Center, Dashboard, or existing runtime execution
pipeline beyond the sections described below.

### Added
- **`AI Factory Agent Learning Event` DocType** — an append-only log;
  `learning_title`/`learning_code` (required, unique, lowercase snake_case,
  autoname) identify an event; `agent`/`agent_code` (required) /
  `project_app`/`execution_id` scope it; `learning_type` (12 options) and
  `specialization_category` (16 options, shared with the Specialization
  doctype below) classify it; `summary` (required)/`details`/
  `evidence_reference` hold the content; `impact_score` (clamped to [1, 10])
  and `is_positive` score it; `is_active`/`created_at` round it out. Unlike
  every other doctype in this app, there is deliberately **no**
  duplicate-prevention rule — every real occurrence gets its own record;
  history is the point.
- **`AI Factory Agent Specialization` DocType** — an upserted per-(agent,
  category) profile, updated *incrementally* by each new Learning Event
  (spec's literal scoring rule: `confidence_score` +=/-= `impact_score`,
  `evidence_count` += 1) — deliberately different from `AI Factory Agent
  KPI`'s "recompute from scratch" philosophy, since a specialization's
  confidence is a running balance a seed value or a manual System Manager
  adjustment may have already contributed to, not something safe to
  discard and rebuild from an event log alone.
  `agent`/`specialization_name`/`specialization_category` (required),
  `specialization_code` (required, lowercase snake_case, **not** globally
  unique — two different agents may both have a "frappe_backend"
  specialization; see the duplicate-prevention rule below instead),
  `specialization_level` (calculated, never manually required —
  Beginner/Developing/Skilled/Advanced/Expert from `confidence_score`'s
  fixed thresholds), `confidence_score` (Percent, clamped to [0, 100]),
  `evidence_count`/`successful_assignments`/`failed_assignments`/
  `review_pass_count`/`review_fail_count`/`last_evidence_at` (all
  recomputed, read-only), `source_summary`/`learning_notes`,
  `is_primary_specialization`, `is_active`. A second active specialization
  for the same (agent, specialization_code) is blocked rather than
  duplicated. Both new doctypes are System Manager only (no `All` role
  grant — "system-managed" per spec, the same shape as `AI Factory Agent
  KPI`) — normal users cannot create/edit/recompute either; only
  server-side (`ignore_permissions`) runtime/system code does.
- **Learning/specialization helpers** (`ai_factory.ai_factory.specialization`):
  `create_learning_event`, `get_agent_learning_events`,
  `get_agent_specializations`, `update_agent_specialization_from_learning`,
  `calculate_specialization_level`, `get_best_agent_for_specialization`,
  `get_agent_specialization_summary`. All defensive by design, matching
  `ai_factory.ai_factory.assignments`/`memory`/`skills`/`kpi`/`handoffs` — a
  missing/inactive agent, a missing required field, or an unexpected DB
  error is logged (`logs/ai_factory_specialization.log`) and skipped, never
  raised. `create_learning_event` only accepts an active `agent_code`
  (Disabled/Retired/inactive agents can never receive a new learning event)
  and, after inserting the event, calls
  `update_agent_specialization_from_learning`, which applies that one new
  event to the agent's specialization for its category: `confidence_score`
  += the event's `impact_score` if positive, -= if negative (starting from
  whatever the record already holds — a seeded baseline or an earlier
  event's result — never reset to zero), clamped to [0, 100];
  `evidence_count` += 1; whichever of `successful_assignments`/
  `failed_assignments`/`review_pass_count`/`review_fail_count` matches the
  event's `learning_type` += 1; `last_evidence_at` = the event's
  `created_at`. Documented as applying only the *latest* event, not the
  agent/category's full history — its one real caller (`create_learning_event`)
  always invokes it exactly once per newly inserted event, which is the
  only usage this incremental design supports safely.
  `calculate_specialization_level` applies the spec's fixed thresholds
  (0-19 Beginner, 20-39 Developing, 40-59 Skilled, 60-79 Advanced, 80-100
  Expert). `get_best_agent_for_specialization` only ever returns a
  still-active agent, even if a higher-confidence specialization belongs
  to one that's since been disabled.
- **Runtime integration** — 4 of the 8 spec'd learning triggers live as
  lifecycle hooks on doctypes already wired for KPI/handoff tracking, not
  as new runtime.py call sites: `AI Factory Agent Assignment`'s `on_update`
  (already recalculating KPIs on Completed/Failed — 15.1.6) now also fires
  a Successful/Failed Assignment learning event; `AI Factory Agent
  Handoff`'s `_set_handoff_status` (already logging timeline on every
  transition — 15.1.7) now also fires a Handoff Completed/Blocked learning
  event for the receiving agent. Both infer the specialization category
  from the agent's default org-chart role
  (`infer_specialization_category` — silently does nothing for an
  agent_code with no confident default, never guesses). The other 4 fire
  directly from `run_tests`/`run_migrate` in `ai_factory.ai_factory.runtime`
  at their existing success/failure exit points: Review Passed/Failed
  (Testing) and Deployment Success/Failed (Deployment). Every call is a
  plain, already-defensive create that never raises and never gates
  anything — a learning-event failure can never fail an execution.
- **Seed**: `seed_default_agent_specializations` (new post-model-sync
  patch, after `seed_default_agents`) creates the initial specializations
  for the default agents listed in spec section 11 (e.g. Frappe Backend
  Engineer → Frappe Backend/Frappe DocTypes/ERPNext Customization) —
  `confidence_score=40` (level "Skilled"), `evidence_count=1`,
  `source_summary="Seeded from default agent role and skills."`.
  Idempotent — an (agent, specialization_code) pair that already has an
  active record is left completely untouched.
- **Prompt compiler**: `compile_agent_prompt` now also includes the top 3
  active specializations (name/category/level/confidence_score/
  evidence_count) plus one short line each for the agent's most recent
  positive and (if any) negative learning event, as a new "Agent
  Specialization Context" section (`build_agent_specialization_block`) —
  never `learning_notes` or the full event history. Omitted entirely when
  the agent has no active specialization, same convention as Agent Handoff
  Context.
- **Dashboard**: new minimal "Agent Learning & Specialization" card — top
  specialized agents, most improved agents (most positive learning events
  in the last 7 days — a simple, safe proxy since there's no historical
  confidence snapshot to diff against), agents with low confidence
  (active specializations below 40), and a recent-learning-events count,
  via a new, deliberately permission-agnostic
  `get_specialization_dashboard_summary()` (raw `frappe.db.sql`, not
  `frappe.get_all`) — so the numbers stay accurate for any dashboard viewer
  without granting row-level read access to either System-Manager-only
  doctype. No raw Specialization/Learning Event listing is ever shown to a
  non-System-Manager user.
- **Agent Management**: "View Specialization Summary" button on the AI
  Factory Agent form (same read-only-dialog pattern as the KPI/Handoff
  Inbox buttons) — primary specialization, highest-confidence
  specialization, its level/confidence, and recent learning events, via a
  new System-Manager-only `get_agent_specialization_view` API. Never
  creates or recomputes anything.
- **Audit report**: new "Agent Learning" section — `Learning Events
  Created`/`Updated Specializations` counts plus the single specialization
  (agent + category) most affected by this execution's events, via a new
  `get_execution_learning_summary`.

### Remaining risks
- `update_agent_specialization_from_learning(agent_code, specialization_category)`
  applies only the *latest* learning event for that pair, by design (its
  signature carries no delta to apply otherwise). This is safe for its one
  real caller (`create_learning_event`, always one new event per call) but
  calling it standalone with no new event in between would double-apply
  the same latest event — documented in its own docstring, not something
  any current code path does.
- Only 4 of the 8 default learning triggers are true one-line runtime call
  sites (`run_tests`/`run_migrate`); the other 4 (Successful/Failed
  Assignment, Handoff Completed/Blocked) ride on the KPI/timeline lifecycle
  hooks added in 15.1.6/15.1.7, so an agent_code with no entry in
  `DEFAULT_AGENT_SPECIALIZATION_CATEGORY` silently produces no learning
  event for those 4 triggers — expected (never guesses a category), but
  means specialization coverage today is limited to the 9 default agents.

### Version
- AI Factory bumped 15.1.7 -> 15.1.8 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.1.7

**Agent Collaboration & Handoffs.** Structured handoff records between AI
Factory Agents so work can move cleanly from planning to development,
review, testing, deployment, and knowledge capture. This is a tracking-and-
context layer only — no Project Registry, no full Work Order Engine, no
Multi-Agent Orchestrator, no Roadmap Runner, no Autonomous Build Controller,
and no redesign of the Command Center, Dashboard, or existing runtime
execution pipeline beyond the sections described below. The pipeline never
pauses for handoff acceptance and never requires a handoff record to exist
for an execution to complete.

### Added
- **`AI Factory Agent Handoff` DocType** — `handoff_title`/`handoff_code`
  (required, unique, lowercase snake_case, autoname) identify a handoff;
  `execution_id`/`project_app` (plain Data, not Links — a handoff stays
  readable even if the originating AI Command is later deleted) scope it;
  `from_agent`/`from_agent_code`/`from_role` and `to_agent`/`to_agent_code`
  /`to_role` (to_agent required) record who it's between — the `*_code`
  fields are set directly by the helpers below, not fetched from the Link,
  so a handoff stays useful even if the Agent record is later renamed;
  `handoff_type` (10 options), `handoff_status` (Draft/Sent/Accepted/
  Rejected/Completed/Blocked/Cancelled), and `priority` classify it;
  `summary` (required Small Text), `details`/`expected_output`/
  `acceptance_criteria` (Text Editor) hold the content; `blocker_reason`/
  `rejection_reason` record why it stalled; `sent_at`/`accepted_at`/
  `completed_at` and `is_active` track its lifecycle. Validation:
  `to_agent`/`summary`/`handoff_type`/`handoff_status`/`priority` all
  required with friendly messages; a Disabled/Retired/inactive `to_agent` is
  rejected; `handoff_status="Rejected"` requires `rejection_reason`,
  `="Blocked"` requires `blocker_reason`; a second active handoff for the
  same execution_id + from_agent + to_agent + handoff_type + summary is
  blocked rather than duplicated. Same permission shape as `AI Factory
  Agent Assignment`/`Agent Memory`: System Manager full access, `All`
  read-only (chosen over `AI Factory Agent KPI`'s stricter System-Manager-
  only shape because the Dashboard card here shows row-level handoff data,
  not just rolled-up counts) — normal users cannot create/edit/transition a
  handoff; only server-side (`ignore_permissions`) runtime/system code does.
- **Handoff helpers** (`ai_factory.ai_factory.handoffs`): `create_agent_handoff`,
  `get_execution_handoffs`, `get_agent_inbox`, `accept_agent_handoff`,
  `reject_agent_handoff`, `complete_agent_handoff`, `block_agent_handoff`,
  `get_next_agent_for_handoff`. All defensive by design, matching
  `ai_factory.ai_factory.assignments`/`memory`/`skills`/`kpi` — a missing/
  inactive `to_agent`, a missing required field, or an unexpected DB error
  is logged (`logs/ai_factory_handoffs.log`) and skipped, never raised.
  `create_agent_handoff` never creates a duplicate active handoff for the
  same (execution_id, from_agent, to_agent, handoff_type, summary) — the
  existing record's name is returned instead, which is what makes it safe
  to call from a pipeline stage that might run more than once for the same
  execution (a retry, a rerun). `get_agent_inbox` defaults to
  `handoff_status="Sent"` (the literal "awaiting this agent's action"
  state) when no status is given. `complete_agent_handoff`'s optional
  `completion_summary` is appended to `details` as a note — the handoff's
  own `summary` (part of the duplicate-prevention key) is never overwritten.
  `get_next_agent_for_handoff` is a lookup only (`DEFAULT_HANDOFF_CHAIN`,
  spec's "optional handoff type constants/helper map") — it doesn't decide
  or drive anything.
- **Runtime integration** — 3 of the pipeline's existing transitions now
  also create a handoff, and the 4th fires at the execution finish line;
  none of them gate, pause, or require anything from the pipeline itself:
  - AI CTO Agent → selected Builder agent ("Planning to Development"),
    created in `run_controlled_development` right after the Builder agent
    is resolved (before prompt compilation, so it records "the plan says
    this agent should build this" regardless of what happens next).
  - Builder agent → Review & Test Agent ("Development to Review"), created
    in `run_controlled_development` right after Claude Code succeeds.
  - Review & Test Agent → Deployment Agent ("Review to Deployment"),
    created in `run_tests` right after the test command succeeds.
  - Deployment Agent → Knowledge Engineer ("Deployment to Knowledge"),
    created by a new `create_execution_finish_handoff` / (best-effort)
    `_safe_create_handoff_from_execution` at the same universal
    finish-line hook `_safe_create_memory_from_execution` already uses —
    fires for every outcome (success, failure, cancel), matching how
    knowledge-capture memory already behaves.
  Every one of the 4 calls uses a fixed, verbatim summary string (spec's
  own wording) so a retried/rerun stage is recognized as the same handoff
  by the duplicate-prevention check above, not a new one.
- **Timeline**: "Handoff sent/accepted/rejected/completed/blocked: `<from>`
  -> `<to>` (`<type>`)" entries on creation and every real status
  transition, through the existing `create_audit_log`, so its dedup window
  applies the same way it does for Agent Assignment/Memory events.
- **Prompt compiler**: `compile_agent_prompt` now also asks for the single
  most relevant active handoff addressed to the agent (preferring one
  scoped to the current execution — see `get_latest_relevant_handoff`) and
  includes it as an "Agent Handoff Context" section (`build_agent_handoff_block`)
  — from_agent, handoff_type, priority, summary, expected_output, and
  acceptance_criteria only, never the agent's full handoff history. Omitted
  entirely when there's no relevant handoff, the module's usual convention
  (unlike Agent Performance Context's "not rated yet" placeholder — "nothing
  to hand off" isn't itself a signal worth telling the agent about).
- **Dashboard**: new minimal "Agent Handoffs" card — latest 5 active
  handoffs system-wide (From Agent / To Agent / Type / Status / Priority),
  same plain-table shape as the existing Agent Assignments/Agent Memory
  cards, via `get_recent_handoffs`. `handoff_status` values (Sent/Accepted/
  Rejected/Cancelled) added to the shared status-badge color map.
- **Agent Management**: "View Handoff Inbox" button on the AI Factory Agent
  form (same read-only-dialog pattern as "Preview Compiled Prompt"/"View
  Performance KPI") — this agent's pending (Sent) handoffs (From / Type /
  Priority / Summary), via a new System-Manager-only
  `get_agent_inbox_summary` API. Never accepts, rejects, completes, or
  otherwise modifies anything.
- **Audit report**: new "Agent Handoffs" section — `Handoffs Created`/
  `Handoffs Completed`/`Blocked Handoffs`/`Rejected Handoffs` counts plus a
  short list of every handoff recorded for the execution (type, from/to,
  status, priority, summary), via a new `get_execution_handoff_summary`.

### Remaining risks
- Handoff acceptance/rejection/completion is tracked but not enforced —
  nothing in the runtime checks a handoff's status before the next pipeline
  stage runs (by design, per spec: "do not pause execution waiting for
  handoff acceptance yet"). A handoff can sit `Sent` forever with no effect
  on execution.
- The 4 default pipeline handoffs assume the standard 5-stage flow (AI CTO
  Agent → Builder → Review & Test Agent → Deployment Agent → Knowledge
  Engineer). An execution mode that skips a stage (e.g. Plan Only, which
  never reaches `run_controlled_development`) simply never creates that
  stage's handoff — expected, not a bug, but means handoff coverage for an
  execution mirrors exactly which stages actually ran, not a guaranteed
  4-per-execution count.

### Version
- AI Factory bumped 15.1.6 -> 15.1.7 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.1.6

**Agent Performance & KPIs.** Tracks measurable performance for AI Factory
Agents — success/failure rate, runtime, and an overall reliability
score/letter grade — so the AI CTO can later assign work based on success
rate, reliability, review quality, deployment quality, and operational
readiness. This is a performance-tracking foundation only — no Project
Registry, no Work Order Engine, no Multi-Agent Orchestrator, no Roadmap
Runner, no Autonomous Build Controller, and no redesign of the Command
Center, Dashboard, execution pipeline, or prompt compiler flow beyond the
sections described below.

### Added
- **`AI Factory Agent KPI` DocType** — `agent`/`agent_code` identify the
  agent; `kpi_period` (Daily/Weekly/Monthly/All Time) + `period_start`/
  `period_end` identify the window. Execution KPIs (`total_assignments`,
  `completed_assignments`, `failed_assignments`, `skipped_assignments`,
  `success_rate`, `failure_rate`), Quality KPIs (`review_pass_count`,
  `review_fail_count`, `review_pass_rate`, `rework_count`, `bug_count`,
  `quality_score`), Runtime KPIs (`average_completion_seconds`,
  `total_runtime_seconds`, `last_assignment_at`, `last_success_at`,
  `last_failure_at`), Deployment KPIs (`deployment_success_count`,
  `deployment_failure_count`, `deployment_success_rate`), and Governance
  KPIs (`approval_required_count`, `approval_blocked_count`,
  `policy_violation_count`) are all real fields; `reliability_score` and
  `performance_grade` (A/B/C/D/F/Not Rated) roll everything up.
  `performance_grade` is always calculated by the controller from
  `reliability_score` — never a value a caller or desk user sets directly.
  Every Percent field is clamped to [0, 100] on save. A second `is_current=1`
  record for the same agent + kpi_period + period_start + period_end is
  blocked with a friendly `frappe.throw`. System Manager only (no `All`
  role grant) — KPI records are system-managed; runtime/system code writes
  them with `ignore_permissions`, matching `AI Factory Agent`'s own
  permission shape.
- **KPI helpers** (`ai_factory.ai_factory.kpi`): `calculate_agent_kpis`,
  `calculate_all_agent_kpis`, `get_agent_kpi`,
  `update_agent_kpi_from_assignment`, `compute_performance_grade`,
  `get_top_performing_agents`, `get_agents_needing_attention`,
  `get_agent_performance_summary`. All defensive by design, matching
  `ai_factory.ai_factory.assignments`/`memory`/`skills` — a missing
  `agent_code` or an unexpected DB error is logged
  (`logs/ai_factory_kpis.log`) and skipped, never raised.
  `calculate_agent_kpis`/`calculate_all_agent_kpis` compute Execution KPIs
  directly from `AI Factory Agent Assignment` history (the only
  per-execution signal the Phase 1/2.1 runtime actually records today) and
  always **upsert** the single current record for a given
  agent/period/window rather than inserting a new one — recalculating the
  same window never creates a duplicate. Quality/Deployment/Governance
  counts are always computed as `0` for now: no existing runtime signal
  records a review verdict, a deployment outcome, an approval block, or a
  policy violation per agent/assignment yet — see the module docstring and
  "Remaining risks" below. `reliability_score` = `success_rate` minus
  weighted penalties for `failure_rate`/policy violations/approval
  blocks/deployment failures (the last three are always `0` today, so in
  practice this reduces to `success_rate` minus half of `failure_rate`),
  clamped to [0, 100]; `0` with no assignments yet.
  `compute_performance_grade(reliability_score, quality_score=None,
  success_rate=None)` returns `"Not Rated"` for `reliability_score=None`
  (no assignments), else the spec's fixed A/B/C/D/F thresholds on
  `reliability_score` — `quality_score`/`success_rate` are accepted for
  forward-compatible weighting once Quality KPIs carry a real signal, not
  used by today's grading. `get_top_performing_agents`/
  `get_agents_needing_attention` are the permission-checked (System-Manager-
  facing) mirror-sorted (desc/asc `reliability_score`) lists, restricted to
  agents with at least one assignment.
- **Runtime integration**: `AI Factory Agent Assignment`'s controller
  (`ai_factory_agent_assignment.py`) now triggers a lightweight, single-agent
  `update_agent_kpi_from_assignment` (the "All Time" rollup only) from
  `on_update` whenever `assignment_status` actually transitions into
  Completed/Failed/Skipped — best-effort, logged on failure, never blocks or
  re-fails the assignment update it's reacting to. No pipeline stage in
  `ai_factory.ai_factory.runtime` was changed to know KPIs exist; the hook
  lives entirely on the assignment doctype it's reacting to.
- **Seed**: `seed_default_agent_kpis` (new post-model-sync patch, after
  `seed_default_agents`) creates the initial All Time KPI record for every
  active default agent — `total_assignments=0`, `performance_grade="Not
  Rated"` for an agent with no history yet. Idempotent —
  `calculate_agent_kpis` always upserts, so re-running the patch (or calling
  it by hand) never creates a duplicate.
- **Prompt compiler**: `compile_agent_prompt` now also includes the Builder
  agent's current All Time KPI as a concise "Agent Performance Context"
  section (`build_agent_performance_block`) — performance grade,
  reliability/success/failure rate, completed/failed assignment counts, and
  last success/failure timestamps only, never period-by-period or
  historical KPI detail. Unlike every other block in this module, this
  section is never omitted — an unrated agent gets a plain "Agent
  performance not rated yet." line instead.
- **Dashboard**: new minimal "Agent Performance" card — overall (weighted)
  average success rate, total completed/failed assignments, and
  top-performing / needing-attention agent lists (agent, grade, reliability
  score), via a new, deliberately permission-agnostic
  `get_agent_performance_summary()` (raw `frappe.db.sql`, not
  `frappe.get_all`) — so the numbers stay accurate for any dashboard viewer
  without granting row-level read access to the System-Manager-only
  `AI Factory Agent KPI` doctype, the same pattern
  `get_skills_tools_summary` already established. No raw KPI listing is
  ever shown to a non-System-Manager user.
- **Agent Management**: "View Performance KPI" button on the AI Factory
  Agent form (same read-only-dialog pattern as "Preview Compiled Prompt") —
  Performance Grade, Reliability Score, Success Rate, Last Success, Last
  Failure, via a new System-Manager-only `get_agent_kpi_summary` API. Never
  recalculates, creates, or modifies anything.
- **Audit report**: new "Agent Performance" section — `Agent KPI Updated:
  true/false`, `Performance Grade After Execution`, and `Success Rate After
  Execution`, looked up fresh at report-generation time for the execution's
  Builder agent (same "look up fresh, don't pass through in-process state"
  convention as the existing Agent Memory section).

### Remaining risks
- Quality KPIs (review pass/fail, rework, bugs), Deployment KPIs, and
  Governance KPIs (approval blocks, policy violations) are real fields on
  `AI Factory Agent KPI` but always compute to `0`: the Review & Test Agent,
  Deployment Agent, and approval/policy flow don't yet write a structured,
  per-assignment verdict anywhere `ai_factory.ai_factory.kpi` can read it.
  `reliability_score`/`performance_grade` today are therefore driven
  entirely by Execution KPIs (success/failure rate) — accurate, but not yet
  the full picture the spec's field list anticipates. Wiring a real signal
  into these fields is future work, not a redesign of anything added here.
- Only the Builder role's assignment is ever moved to a terminal status by
  the existing Phase 1/2.1 runtime (`run_controlled_development` in
  `ai_factory.ai_factory.runtime`) — Planner/Reviewer/Tester/Deployer/
  Knowledge assignments stay `Assigned` forever today (pre-existing
  behavior, unchanged by this release). KPI recalculation is correctly
  wired for every role via the assignment controller's `on_update`, but in
  practice only Builder-role KPIs move today.

### Version
- AI Factory bumped 15.1.5 -> 15.1.6 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.1.5

**Agent Skills & Tool Registry.** Gives every AI Factory Agent a controlled,
auditable registry of skills and tools so the AI CTO can later assign work
based on verified capabilities. This is a registry foundation only — no
Project Registry, no Work Order Engine, no Multi-Agent Orchestrator, no
Roadmap Runner, no Autonomous Build Controller, and no redesign of the
Command Center, Dashboard, execution pipeline, or prompt compiler flow
beyond the two new sections described below.

### Added
- **`AI Factory Skill` DocType** — `skill_name`/`skill_code` (required,
  unique, lowercase snake_case, autoname) identify a skill; `skill_category`
  (16 options), `skill_level` (Basic/Intermediate/Advanced/Expert), and
  `applies_to_agent_type` classify it; `description`, `is_active`, and
  `skill_version` round it out. System Manager only, same permission shape
  as `AI Factory Agent`.
- **`AI Factory Tool` DocType** — `tool_name`/`tool_code` (required, unique,
  lowercase snake_case) identify a tool; `tool_category` (14 options),
  `risk_level` (Low/Medium/High/Critical), `requires_approval`,
  `is_destructive`, and `is_runtime_safe` classify and gate it;
  `command_pattern` is reference-only text (never executed from this field)
  and is rejected outright if it contains any of `rm -rf`, `sudo`,
  `chmod 777`, `curl | sh`, `wget | sh`, `DROP DATABASE`, `TRUNCATE`, or
  `DELETE FROM`. `requires_approval` is mandatory whenever `risk_level` is
  High/Critical or `is_destructive` is enabled — enforced with a friendly
  `frappe.throw`, not silently defaulted. System Manager only.
- **`AI Factory Agent Skill` / `AI Factory Agent Tool` DocTypes** — link an
  `AI Factory Agent` to a skill/tool with a proficiency/access level and
  (for skills) verification tracking (`is_verified`/`verified_by`/
  `verified_at`). Both block: assigning to a Disabled/Retired/inactive
  agent, assigning an inactive skill/tool, and a second active assignment
  of the same agent+skill or agent+tool. `AI Factory Agent Tool` additionally
  enforces `requires_runtime_approval` whenever the linked tool's
  `risk_level` is High/Critical or `is_destructive` is enabled — the same
  rule as `AI Factory Tool` itself, re-checked here so it can't be bypassed
  by assigning a dangerous tool with the approval flag left off. System
  Manager only on both — normal users cannot manage the registry; runtime
  code reads it via the same `ignore_permissions`-for-writes /
  plain-`frappe.get_all`-for-reads pattern already used throughout
  `ai_factory.ai_factory.agents`/`assignments`/`memory`.
- **Registry helpers** (`ai_factory.ai_factory.skills`): `get_agent_skills`,
  `get_agent_tools`, `agent_has_skill`, `agent_can_use_tool`,
  `assign_skill_to_agent`, `assign_tool_to_agent`. All defensive by design —
  a missing/inactive agent/skill/tool is logged (`logs/ai_factory_skills.log`)
  and skipped, never raised. A Disabled/Retired/inactive agent always gets
  `[]`/`False` back, never its old assignments. `get_agent_tools`'s
  `safe_only=True` default (and `agent_can_use_tool`, which is built on it)
  excludes anything destructive or not flagged runtime-safe — "never expose
  a destructive tool as a safe tool" — pass `safe_only=False` to see an
  agent's full assigned toolset honestly (used by the prompt compiler, which
  must show a destructive-but-assigned tool clearly approval-gated rather
  than hiding it).
- **16 default skills, 11 default tools, and the spec's example
  agent-skill/agent-tool assignments for 8 of the 9 default agents** —
  seeded once via three idempotic post-model-sync patches
  (`seed_default_skills`, `seed_default_tools`,
  `seed_default_agent_skills_and_tools`), in that dependency order. Re-running
  any of them (patch, console, or by hand) never creates duplicates —
  `assign_skill_to_agent`/`assign_tool_to_agent` already return the existing
  assignment instead of a new one.
- **Prompt compiler**: `compile_agent_prompt` now also includes the Builder
  agent's active skills ("Agent Skills": name/category/proficiency/
  verified-or-not) and active tools ("Agent Tools": name/category/access
  level/risk level/approval-required, with an explicit "DESTRUCTIVE" call-out
  for any destructive-but-assigned tool) — each section capped at 10 entries,
  omitted entirely when the agent has none, same convention as every other
  block in this module. Inactive skills/tools can never appear — enforced by
  `get_agent_skills`/`get_agent_tools` themselves. The existing Agent Memory
  Context integration (15.1.4) is unchanged and still appears.
- **Dashboard**: new minimal "Agent Skills & Tools" card — four rolled-up
  numbers (Total Active Skills, Total Active Tools, Agents With Verified
  Skills, High-Risk Tools Requiring Approval) via a new, deliberately
  permission-agnostic `get_skills_tools_summary()` (raw `frappe.db.count`/
  `frappe.db.sql`, not `frappe.get_all`) — so the numbers stay accurate for
  any dashboard viewer without granting row-level read access to the
  System-Manager-only registry doctypes. No raw skill/tool listing is ever
  shown to a non-System-Manager user.
- **Audit trail**: skill/tool create-or-update and skill/tool-assigned-to-agent
  events are logged to `logs/ai_factory_skills.log`, the same per-concern
  application-logger pattern `ai_factory.ai_factory.agents` already uses for
  agent lifecycle events — not `AI Runtime Audit Log`, which is exclusively
  for per-execution timelines; skills/tools are config/registry data with no
  execution to attach to, exactly like `AI Factory Agent` itself.

### Version
- AI Factory bumped 15.1.4 -> 15.1.5 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.1.4

**Agent Memory & Runtime Context Foundation.** Lets AI Factory Agents remember
short, safe project/runtime context and surface it back into future compiled
prompts. This is a memory *foundation* only — no Knowledge Engine, no Project
Registry, no Command Center/Dashboard redesign, and no change to any existing
pipeline stage's own behavior beyond the prompt compiler and the execution
finish line.

### Added
- **`AI Factory Agent Memory` DocType** — `memory_title`/`memory_code`
  (required, unique, lowercase snake_case, autoname) identify a memory;
  `memory_type` (9 options: Project Context, Runtime Lesson, Coding
  Standard, Decision, Error Resolution, Review Finding, Deployment Note,
  User Preference, Reusable Pattern), `memory_scope` (Global/Project/Agent/
  Execution), and `memory_priority` classify it; `agent`/`agent_code`/
  `project_app`/`execution_id` scope it; `memory_summary` (required Small
  Text) and `memory_details` (optional Text Editor) hold the content;
  `source_type`/`source_reference` record where it came from; `is_active`/
  `is_verified`/`created_from_execution` and `last_used_at`/`usage_count`
  track its lifecycle. `memory_scope=Project` requires `project_app`,
  `=Agent` requires `agent`, `=Execution` requires `execution_id` — enforced
  with friendly `frappe.throw` messages. Same permission shape as `AI
  Factory Agent Assignment`: System Manager full access, everyone else
  read-only (so the new Dashboard card works for any viewer) — normal users
  cannot create/edit/verify/disable a memory; only server-side
  (`ignore_permissions`) runtime/system code does.
- **Memory helpers** (`ai_factory.ai_factory.memory`): `create_agent_memory`,
  `get_relevant_agent_memories`, `mark_memory_used`,
  `summarize_execution_for_memory`, `create_memory_from_execution`. All
  defensive by design, matching `ai_factory.ai_factory.assignments` — bad
  input (missing summary/type, a scope whose required companion field is
  missing) is logged (`logs/ai_factory_memory.log`) and skipped, never
  raised. `get_relevant_agent_memories` only ever returns `is_active=1`
  records, hard-caps at 5 regardless of what's asked for, and ranks by
  verified > same `project_app` > same `agent_code` > Global scope > Runtime
  Lesson, newest first as the tiebreak.
- **Sensitive-content filtering**: every `memory_summary`/`memory_details`
  passed to `create_agent_memory` is checked against a pattern/keyword
  heuristic (private key blocks, `password:`/`api_key=`-style assignments,
  bearer tokens, AWS/GitHub/Slack/OpenAI-style token prefixes, `.env`-style
  secret assignments) — deliberately over-inclusive, not an exhaustive
  secret scanner. A flagged `memory_summary` (required field, can't be
  dropped) is replaced with a safe placeholder; a flagged `memory_details`
  is dropped entirely, keeping only the (separately-checked) summary.
- **Prompt compiler**: `compile_agent_prompt` now also asks for up to 5
  relevant memories for the resolved agent/`project_app` and includes their
  summaries as a new "Agent Memory Context" section (`build_agent_memory_block`)
  — omitted entirely when nothing relevant exists, consistent with every
  other block in this module. Only `memory_summary` is guaranteed; a
  memory's `memory_details` is only appended when short (<= 300 chars) — a
  long one is left out rather than truncated into something misleading, and
  the full compiled prompt is still never persisted anywhere. New
  `track_memory_usage` parameter (default `True`) bumps each included
  memory's `usage_count`/`last_used_at` via `mark_memory_used` —
  `preview_compiled_agent_prompt` passes `track_memory_usage=False` so the
  read-only preview button stays side-effect-free, as its docstring already
  promised. `selected_agent_code` was already a valid runtime-context key
  (added in 15.1.3); no new context keys were needed for this.
- **Execution-completion memory creation**: every execution now
  (re)creates its own memory record at the finish line
  (`create_memory_from_execution`, called from a new
  `_safe_create_memory_from_execution` wrapper that
  `_safe_generate_audit_report` calls *before* generating the report, so the
  report reflects the truth) — capturing `project_app`, `execution_id`,
  final status, the selected Builder agent, key files changed, error
  details when failed, and the deployment/install result (`migrate_result`)
  when one happened, all folded into one `Runtime Lesson` (or `Error
  Resolution`, on failure) memory. De-duplicated on `execution_id` +
  `memory_type` — calling this more than once for the same execution/outcome
  never creates a second record.
- **Audit report**: new "Agent Memory" section — `Memory Created: true/false`
  and `Memory Reference` (looked up fresh from the DB at report-generation
  time, not passed through in-process state, so a manual on-demand refresh
  long after the execution finished still reports correctly).
- **Dashboard**: new minimal "Agent Memory" card — latest 5 active memories
  system-wide (Memory Title / Project App / Agent / Type / Priority), same
  plain-table shape as the existing Agent Assignments card, no new
  interaction.

### Version
- AI Factory bumped 15.1.3 -> 15.1.4 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.1.3

**Phase 2.1 — Agent Prompt Compiler connected to Claude Code execution.** The
15.1.2 compiler foundation is now live on the real execution path:
`run_controlled_development` (the Wave 3 Claude Code stage used by
`start_development_execution` / Full Pipeline / Development / Review Only /
Development + Test\*) sends Claude a role-based prompt compiled for a
selected AI Factory Agent instead of the old flat `CLAUDE_DEV_PROMPT_TEMPLATE`.
No Work Order Engine, no change to execution modes, no Dashboard/Command
Center redesign — this is the Claude Code step's prompt source and the
Builder assignment's lifecycle, nothing else.

### Added
- **Role-based Builder agent selection**
  (`ai_factory.ai_factory.assignments.select_claude_code_agent_code`): resolves
  which agent Claude Code should run as, in order — the "Claude Code Agent"
  record if one has been created and is active; else `frontend_ui_engineer`
  if the CEO command's title/message clearly reads as frontend/UI work
  (`FRONTEND_UI_KEYWORDS`); else `report_dashboard_engineer` if it clearly
  reads as report/dashboard work (`REPORT_DASHBOARD_KEYWORDS`); else
  `frappe_backend_engineer`. Keyword-only and deliberately conservative —
  ambiguous text falls through to Frappe Backend Engineer rather than
  guessing. The exact same function resolves the Builder role's
  `AI Factory Agent Assignment` at `start_development_execution` and is
  re-consulted (with the same result, barring the agent being disabled in
  between) right before Claude actually runs, so the assignment and the
  prompt always agree on which agent was used.
- **`run_controlled_development` now compiles and sends a role-based
  prompt**: calls `compile_agent_prompt(agent_code, context, template_type="Development
  Prompt")` for the selected Builder agent, then appends the CEO command, the
  AI CTO plan, and the existing runtime safety rules (`BASE_STRICT_RULES` /
  `READ_ONLY_RULE` — unchanged, still always included, never skipped) to
  whatever the compiler produced. `CLAUDE_DEV_PROMPT_TEMPLATE` is removed —
  nothing referenced it outside this one call site.
  `ai_factory.ai_factory.prompts.RUNTIME_CONTEXT_KEYS` gained one entry,
  `selected_agent_code`, so the compiled prompt's Runtime Context block can
  name the agent it was compiled for.
- **Builder assignment lifecycle**: the Builder `AI Factory Agent Assignment`
  now actually moves `Assigned -> Working -> Completed`/`Failed` (previously
  created once at execution start and never updated again). Timeline entries
  read "Claude Code executing as `<Agent Name>`", "`<Agent Name>` completed
  Claude Code execution", and "`<Agent Name>` failed Claude Code execution" —
  `update_agent_assignment_status` gained an optional `timeline_message`
  parameter for this; the existing status-changed gate and
  `create_audit_log`'s own dedup window mean these can never duplicate.
  Two new fields on `AI Factory Agent Assignment` — `prompt_template_used`
  and `compiled_prompt_generated` — record what the compiler actually
  resolved.
- **Friendly failure on prompt-compilation problems**: if compiling the
  selected agent's prompt fails, or no active agent exists at all (including
  the Frappe Backend Engineer fallback), the step fails with "Agent prompt
  could not be compiled. Please check Agent and Prompt Template
  configuration." — never a raw traceback. The real technical detail still
  goes to `frappe.log_error` (title "AI Factory Prompt Compilation Failed")
  and the Builder assignment is marked Failed; the execution lock is
  released exactly the same way any other stage failure releases it (via the
  existing `_handle_failure`).
- **Audit report**: new "Claude Code Execution" section — selected agent
  code/name, prompt template used (or "none — identity/permissions only"),
  `compiled_prompt_generated` (true/false), the Claude Code step's own
  status, and the Builder assignment's status. The full compiled prompt text
  is never stored in the audit report or the assignment record — only the
  resolved template's code and a boolean.

### Version
- AI Factory bumped 15.1.2 -> 15.1.3 (`ai_factory/__init__.py`). Dashboard
  version card picks this up automatically via the existing
  `get_release_info` API — no separate version string to update there.

## 15.1.2

**Phase 2.1 extension — Agent Prompt Compiler Foundation.** Prepares the system so Claude
Code can later execute *as* a selected AI Factory Agent role. This is a compiler
foundation only: `ai_factory.ai_factory.runtime`'s actual Claude Code prompts
(`CLAUDE_PROMPT_TEMPLATE` / `CLAUDE_DEV_PROMPT_TEMPLATE`) are unchanged, nothing on the
execution path calls into this module, and no Work Order Engine was implemented.

### Added
- **`AI Factory Prompt Template` DocType** — `template_code`/`template_type`/`target_agent`
  identify a template; `prompt_body` (required), `required_context_keys` (reference-only
  for now), `output_format`, and `safety_rules` define what it compiles into. Same
  System-Manager-only permission shape as `AI Factory Agent` (this is configuration data,
  not an activity log). `template_code` must be lowercase snake_case, and at most one
  `is_default` + `is_active` template is allowed per `template_type` + `target_agent`
  combination — saving a second one is blocked with a friendly message naming the
  existing default, not silently overwritten.
- **Agent Prompt Compiler** (`ai_factory.ai_factory.prompts`): `compile_agent_prompt`,
  `get_default_prompt_template`, and the block builders
  (`build_agent_identity_block`, `build_agent_permissions_block`,
  `build_agent_guidelines_block`, `build_runtime_context_block`,
  `build_output_contract_block`). Compiling for a Disabled, Retired, or otherwise
  inactive agent_code returns `None` (never raises) — reuses `agents.get_agent_by_code`'s
  existing active-only lookup rather than duplicating that check.
  `build_runtime_context_block` only ever reads 8 explicitly named keys
  (execution_id, project_app, execution_mode, target_path, current_version, command,
  pipeline_step, assigned_role) out of the given context — anything else the caller
  passes is silently ignored, so a stray secret can never end up in a compiled prompt.
  Text Editor fields (system_prompt, guidelines, tool lists, prompt body) are stripped of
  HTML tags before being embedded.
- **7 default prompt templates** seeded (idempotent, missing-only) for AI CTO Agent
  (Agent System Prompt), Frappe Backend Engineer / Frontend-UI Engineer / Report &
  Dashboard Engineer (Development Prompt), Review & Test Agent (Review Prompt),
  Deployment Agent (Deployment Prompt), and Knowledge Engineer (Knowledge Prompt) —
  matching the purposes specified for each. Seeding a template whose `target_agent`
  doesn't exist yet is skipped and logged rather than failing the whole migration.
- **`preview_compiled_agent_prompt(agent_code, template_type=None, context_json=None)`** —
  whitelisted, System-Manager-only (`frappe.only_for`). Compiles and returns the prompt as
  text; never executes Claude Code, never touches a file, never creates or affects an AI
  Command. Logged to `logs/ai_factory_prompts.log` on every call.
- **"Preview Compiled Prompt" button** on the AI Factory Agent form (new
  `ai_factory_agent.js` client script) — calls the API above and shows the result in a
  read-only dialog.
- All prompt-compiler activity (template seeding, missing-template fallback, preview
  requests) logs to `logs/ai_factory_prompts.log`, matching the same per-concern logger
  pattern already used for agents (`logs/ai_factory_agents.log`) and assignments
  (`logs/ai_factory_assignments.log`).

### Version
- AI Factory bumped 15.1.1 -> 15.1.2 (`ai_factory/__init__.py`). Dashboard version card
  picks this up automatically via the existing `get_release_info` API.

## 15.1.1

**Phase 2.1 extension — Agent Assignment Foundation.** Connects the 15.1.0 `AI Factory
Agent` registry to a running execution via a new assignment-tracking layer. This is
assignment *tracking* only: the actual pipeline (`ai_factory.ai_factory.runtime`'s stage
execution, `check_execution_lock`, `EXECUTION_MODES`, etc.) is unchanged, does not read
assignment records, and does not depend on them succeeding. No Work Order Engine yet.

### Added
- **`AI Factory Agent Assignment` DocType** — links an execution (`execution_id`, Link to
  `AI Command`) to an `AI Factory Agent` in a `role_in_execution` (Planner / Builder /
  Reviewer / Tester / Deployer / Knowledge / Coordinator), tracking `assignment_status`
  (Assigned → Working → Completed/Failed/Skipped), timestamps, and free-text
  summary/output/error fields. `agent_code`/`division` are fetched read-only from the
  linked agent. Same permission shape as `AI Command`/`AI Runtime Audit Log`: System
  Manager full access, everyone else read-only — only server-side (`ignore_permissions`)
  runtime code can create or update an assignment. A controller-level check independently
  blocks assigning a Disabled, Retired, or inactive agent, on top of the same rule already
  enforced by the helper functions below.
- **Assignment helpers** (`ai_factory.ai_factory.assignments`): `create_agent_assignment`,
  `get_execution_agent_assignments`, `update_agent_assignment_status`,
  `get_default_agent_for_pipeline_step`. All defensive by design — a missing/inactive
  agent, a duplicate assignment, or an unexpected error is logged
  (`logs/ai_factory_assignments.log`) and returns `None`/an empty list rather than raising,
  so assignment-tracking can never break the execution it's observing. Duplicate
  assignments for the same `(execution_id, agent_code, role_in_execution)` are never
  created — the existing record is reused.
- **Execution start now creates default assignments** (`start_development_execution`):
  AI CTO Agent as Planner; a Builder — the "Claude Code Agent" agent record if one has
  been created via Agent Management, otherwise Frappe Backend Engineer; Review & Test
  Agent as both Reviewer and Tester; Deployment Agent as Deployer; Knowledge Engineer as
  Knowledge if available. Wrapped in its own try/except in `start_development_execution` —
  a failure here is logged and the real execution proceeds exactly as before.
- **Timeline entries**: "Agent assigned: `<agent name>` as `<role>`" on creation and
  "`<agent name>` status changed to `<status>`" on a real status transition — both go
  through the existing `create_audit_log`, so its dedup window applies and a repeated,
  unchanged status update never adds a duplicate line.
- **Audit report**: new "Agent Assignments" section listing every assigned agent, role,
  and final status for the execution.
- **Dashboard**: new "Agent Assignments" card (Agent Name / Role / Status / Division) for
  the current execution — plain table, no new interaction, existing card styling.

### Version
- AI Factory bumped 15.1.0 -> 15.1.1 (`ai_factory/__init__.py`). Dashboard version card
  picks this up automatically via the existing `get_release_info` API.

## 15.1.0

**Phase 2.1 — Agent Architecture Foundation.** Data model only: this release adds the
`AI Factory Agent` DocType and its registry helpers as the foundation future orchestration
work will build on. It does **not** wire the runtime to it — `ai_factory.ai_factory.runtime`
does not read, write, or otherwise depend on `AI Factory Agent` records, and the existing
Phase 1 pipeline (Command Center, Dashboard, execution engine, timeline, Create New App,
local install, runtime audit) is unchanged.

### Added
- **`AI Factory Agent` DocType** — an org-chart record for a future AI agent: identity
  (`agent_name`, `agent_code`), classification (`agent_type`, `division`), reporting line
  (`reports_to`, self-linked), authority (`authority_level`, `execution_scope`), tool access
  (`allowed_tools`/`blocked_tools`), a permissions block (`requires_approval`,
  `can_write_code`, `can_run_tests`, `can_deploy`, `can_modify_database`, `can_create_app`),
  prompt/guideline text (`system_prompt`, `frappe_guidelines`, `erpnext_guidelines`,
  `erpcloud_guidelines`), and lifecycle (`status`, `agent_version`, `is_active`).
  System Manager only — no other role can read, create, or edit agent records.
- **Validation**: `agent_code` must be lowercase snake_case; `agent_name`/`agent_type`/
  `division`/`authority_level` are required; `can_deploy=1` requires Authority Level
  "Level 6 - Deployment" or "Level 7 - Production-Critical"; `can_modify_database=1` and
  `can_create_app=1` each require `requires_approval=1`. All enforced with friendly
  `frappe.throw` messages, never a raw traceback.
- **Default org chart (9 agents)**, seeded once via an idempotent post-model-sync patch —
  AI CTO Agent, Solution Architect, Frappe Backend Engineer, Frontend/UI Engineer, Report &
  Dashboard Engineer, Review & Test Agent, Deployment Agent, Knowledge Engineer, Work Order
  Manager. Re-running the seed (patch, console, or otherwise) never creates duplicates —
  each agent is checked by `agent_code` before insert. Seeding is logged to
  `logs/ai_factory_agents.log`, as is every agent create/disable/retire.
- **Registry helpers** (`ai_factory.ai_factory.agents`): `get_active_agents()`,
  `get_agent_by_code()`, `get_agents_by_division()`, `get_agents_by_type()` — all
  active-only by default (`is_active=1` and `status=Active`; Disabled/Retired agents are
  never returned unless explicitly asked for), and permission-safe by construction (they
  call `frappe.get_all` without `ignore_permissions`, so the DocType's own System-Manager-
  only rule is what actually blocks a normal user, not a second access-control layer).
- **AI Agents** added to the shared sidebar (visible to System Manager only) and to the AI
  Factory workspace's Records card.

### Version
- AI Factory bumped 15.0.17 -> 15.1.0 (`ai_factory/__init__.py`) — a minor bump, since this
  adds a new capability surface rather than patching existing behavior. Dashboard version
  card picks this up automatically via the existing `get_release_info` API.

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
