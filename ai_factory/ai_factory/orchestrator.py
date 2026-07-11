# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Multi-Agent Orchestrator Foundation (v15.5.0 / Phase 2.5).

Roadmap build 15.5.0 — objective: "Coordinate more than one agent working on
the same execution." This is the FIRST build of Phase 2.5 (15.5.0-15.5.5) and
is deliberately a read-only decision layer, not an execution engine: it reads
the AI Factory Work Order (15.4.0+) and AI Factory Agent Assignment (15.1.1+)
records already tracked for one AI Command and computes a recommendation for
what should run next — it never creates, starts, or transitions a Work Order,
Agent Assignment, or AI Command itself. Actually acting on that recommendation
(routing to the right agent, driving sequential execution, parallelism,
retry/recovery, and a dashboard summary) is explicitly deferred to later
builds in this phase (15.5.1 Agent Routing, 15.5.2 Sequential Execution,
15.5.3 Parallel Execution Foundation, 15.5.4 Retry & Recovery, 15.5.5
Orchestrator Dashboard Summary) — see ai_factory.ai_factory.roadmap's Phase
2.5 seed data. Building the decision logic first, with zero side effects,
lets those later builds add real automation on top of behavior that's already
been observed and reasoned about, rather than trusting a new engine to get
routing/execution/recovery right on its first try.

Acceptance criteria (15.5.0):
- "Orchestrator module exists and is inert unless explicitly invoked" —
  nothing in ai_factory.ai_factory.runtime, build_controller.py,
  work_order.py, hooks.py's scheduler_events, or any doc_event imports or
  calls anything in this module. The only way in is a caller explicitly
  invoking get_orchestration_decision (or the pure helpers below) by name —
  console, a script, or a future Desk button (15.5.5). Superseded by design
  in 15.5.2: work_order.mark_work_order_completed now does call into this
  module (advance_work_order_chain), by lazy import, best-effort — that is
  the intended, deliberate exception 15.5.2 introduces so a chain can
  progress unattended; see the 15.5.2 paragraph below. This bullet is kept
  as a historical record of 15.5.0's own, narrower acceptance bar.
- "No change to the single-agent Full Pipeline default" — an AI Command with
  no Work Orders (the default today, since nothing yet creates Work Orders as
  part of a normal execution) resolves to action="not_applicable" and touches
  nothing; the existing single-agent pipeline is never read from, written to,
  or gated by this module.

Every function here is read-only except the one best-effort audit log entry
get_orchestration_decision writes to record that a decision was computed —
that write can never fail the call (create_audit_log is already fully
defensive — see ai_factory.ai_factory.runtime.create_audit_log), and it never
mutates a Work Order, Agent Assignment, or AI Command.

15.5.1 (Agent Routing) adds route_agent_for_work_order and the whitelisted
get_routing_recommendation, generalizing
ai_factory.ai_factory.assignments.select_claude_code_agent_code — which only
ever resolves a whole execution's single Builder by keyword text — to route
any role_in_execution for one AI Factory Work Order by its own
work_order_type, the candidate agents' agent_type/division/authority_level,
and each candidate's current load (open Assigned/Working assignment count).
Same read-only, opt-in-only contract as the rest of this module: neither
function creates, starts, or transitions a Work Order, Agent Assignment, or
AI Command — assign_agent_to_work_order (ai_factory.ai_factory.work_order)
is still what actually records an outcome. Falls back to
select_claude_code_agent_code whenever the Work Order/role combination is
ambiguous (see route_agent_for_work_order's docstring), so a Work Order this
routing can't confidently place is never worse off than before 15.5.1.

15.5.2 (Sequential Execution) adds advance_work_order_chain and the
whitelisted advance_sequential_execution — the first functions in this
module that actually mutate a Work Order instead of only recommending one.
Both only ever take the two actions decide_next_action already allows:
promote a Draft next-in-sequence Work Order to Ready, and start a
Ready/Blocked next-in-sequence Work Order (mark_work_order_running) —
wait/blocked/all_completed/not_applicable still never mutate anything.
ai_factory.ai_factory.work_order.mark_work_order_completed now calls
advance_work_order_chain itself, best-effort, right after recording a Work
Order Completed — this is what makes a chain of 2+ dependent Work Orders
"run to completion unattended" (15.5.2 acceptance criteria): once the
first Work Order in a chain is started, completing each one automatically
promotes/starts the next. mark_work_order_failed is deliberately left
unchanged — decide_next_action already refuses to recommend running
anything past a non-Completed predecessor, so a Failed Work Order halts
the chain simply by never being advanced past, the same "requires an
explicit follow-up action, never silently continues" contract
retry_failed_step already enforces for the AI Command pipeline.
Generalizing that follow-up (resuming an orchestrated chain from its
failed Work Order) to the orchestrator level is explicitly deferred to
15.5.4 (Retry & Recovery) — this build only stops the chain, it does not
yet resume one.

15.5.3 (Parallel Execution Foundation) generalizes the strict "only one
Work Order In Progress at a time" rule to allow up to
max_parallel_work_orders concurrently, opt-in via allow_parallel_work_orders
— the same allow_parallel_executions/max_parallel_executions shape
runtime.check_execution_lock already uses for cross-AI-Command concurrency,
extended here to Work Orders within one AI Command. "Independent" means
sharing a sequence number: decide_next_action's own blocking rule already
only ever blocks a Work Order on a strictly-lower-sequence predecessor that
hasn't reached Completed, so two Work Orders at the same sequence were
already never blocking each other — this build is what lets that
already-independent pair actually run at the same time instead of the
foundation refusing to recommend more than one. decide_parallel_work_order_
actions/advance_parallel_work_orders are the parallel-aware generalizations
of decide_next_action/advance_work_order_chain; when allow_parallel_work_
orders is disabled, decide_parallel_work_order_actions delegates to
decide_next_action verbatim, so sequential mode is provably unaffected.
check_work_order_concurrency_lock is the actual enforcement primitive (also
a no-op when disabled) — work_order.mark_work_order_running calls it
directly so the concurrency cap holds even against a direct/manual call,
not only through this module's own recommendation. work_order.
mark_work_order_completed's best-effort auto-advance now dispatches to
advance_parallel_work_orders instead of advance_work_order_chain whenever
allow_parallel_work_orders is enabled (see advance_work_order_orchestration
below) — the default (disabled) path still calls advance_work_order_chain
exactly as 15.5.2 left it.

15.5.4 (Retry & Recovery) generalizes runtime.retry_failed_step — "retry only
the failed step, then continue the remaining pipeline" — to the orchestrator
level: resume_orchestrated_execution retries every currently-Failed Work
Order for one AI Command (work_order.retry_work_order — Failed -> Ready,
the one deliberate exception to "terminal means terminal" this build adds
to WORK_ORDER_STATUS_TRANSITIONS), then calls
advance_work_order_orchestration exactly as a normal completion would.
"Resume from the failed Work Order, not from the beginning" falls out of
the existing decide_next_action/decide_parallel_work_order_actions blocking
rule by construction: both only ever consider the earliest non-terminal
Work Order(s), so a Completed predecessor is never re-run and nothing
before the failure is touched — this build needed no bespoke skip-Completed
logic of its own, only a way to stop Failed from being a permanent dead
end. Gated by the same allow_retry_failed_step setting
runtime.retry_failed_step already uses, checked both here and
(redundantly, by design — same defense-in-depth convention as
check_work_order_concurrency_lock/_enforce_work_order_concurrency) inside
retry_work_order itself."""

import frappe
from frappe.utils import cint

from ai_factory.ai_factory.agents import get_agent_by_code, get_agents_by_type
from ai_factory.ai_factory.assignments import (
	FRONTEND_UI_KEYWORDS,
	REPORT_DASHBOARD_KEYWORDS,
	get_execution_agent_assignments,
	select_claude_code_agent_code,
	text_matches_keywords,
)
from ai_factory.ai_factory.work_order import (
	TERMINAL_STATUSES,
	get_work_order_agent_assignments,
	get_work_orders_for_command,
	mark_work_order_ready,
	mark_work_order_running,
	retry_work_order,
)

# The closed set of recommendations decide_next_action can return. A
# "foundation" concern only — this module never acts on any of these itself;
# a later build's execution driver (15.5.2 Sequential Execution) is what
# would; routing itself is 15.5.1, immediately below.
ACTION_NOT_APPLICABLE = "not_applicable"
ACTION_ALL_COMPLETED = "all_completed"
ACTION_WAIT = "wait"
ACTION_BLOCKED = "blocked"
ACTION_PROMOTE_TO_READY = "promote_to_ready"
ACTION_RUN = "run"


def _log_orchestrator_audit(ai_command, event_message, event_type="Orchestrator Decision Computed"):
	"""Best-effort timeline entry on the owning AI Command's AI Runtime Audit
	Log — a no-op if ai_command isn't a real AI Command. create_audit_log is
	already fully defensive (never raises, dedupes an identical event within
	its own window), same lazy-import convention as every other module's
	*_log_*_audit helper (assignments._log_assignment_timeline, work_order.
	_log_work_order_audit, handoffs._log_handoff_timeline).

	event_type defaults to "Orchestrator Decision Computed" (15.5.0's only
	caller, get_orchestration_decision) — get_routing_recommendation (15.5.1)
	passes "Agent Routing Computed" instead, so the two whitelisted entry
	points' timeline entries stay distinguishable."""
	if not ai_command or not frappe.db.exists("AI Command", ai_command):
		return

	from ai_factory.ai_factory.runtime import create_audit_log

	create_audit_log(ai_command, event_type, event_message)


def get_execution_orchestration_state(ai_command):
	"""Read-only snapshot of one AI Command's Work Orders and their Agent
	Assignments, in sequence order. coordination_applicable is False whenever
	no Work Orders exist for this execution — the normal state for today's
	single-agent Full Pipeline default, since nothing yet creates Work Orders
	as part of a standard execution.

	Throws if ai_command doesn't resolve to a real AI Command — a caller
	programming error, not an expected runtime condition, same convention as
	ai_factory.ai_factory.work_order._get_work_order_doc."""
	if not ai_command or not frappe.db.exists("AI Command", ai_command):
		frappe.throw(f"No AI Command found for '{ai_command}'.")

	work_orders = get_work_orders_for_command(ai_command)
	assignments = get_execution_agent_assignments(ai_command)

	assignments_by_work_order = {}
	for assignment in assignments:
		assignments_by_work_order.setdefault(assignment.work_order or "", []).append(assignment)

	status_counts = {status: 0 for status in ("Draft", "Ready", "In Progress", "Blocked", "Completed", "Failed", "Cancelled")}
	for work_order in work_orders:
		status_counts[work_order.status] = status_counts.get(work_order.status, 0) + 1
		work_order["agent_assignments"] = assignments_by_work_order.get(work_order.name, [])

	return {
		"ai_command": ai_command,
		"coordination_applicable": bool(work_orders),
		"work_order_count": len(work_orders),
		"status_counts": status_counts,
		"work_orders": work_orders,
	}


def decide_next_action(ai_command, work_orders=None):
	"""Pure decision function — reads Work Order status/sequence only and
	never mutates a Work Order, Agent Assignment, or AI Command. Pass
	work_orders (as returned by get_work_orders_for_command, already ordered
	sequence asc) to reuse a snapshot already fetched by the caller instead of
	querying again; omitted, it fetches its own.

	Coordination rule for this foundation: only one Work Order may be In
	Progress at a time, and a Work Order may only become the recommended
	"next" one once every lower-sequence Work Order for the same execution
	has reached Completed — a Failed/Blocked/Cancelled predecessor blocks the
	chain rather than being silently skipped. Returns a dict with:
	- action: one of the ACTION_* constants above.
	- reason: a human-readable explanation.
	- work_order: the Work Order the recommendation is about, or None.
	- blocking_work_order: set only when action is ACTION_BLOCKED."""
	work_orders = get_work_orders_for_command(ai_command) if work_orders is None else work_orders

	if not work_orders:
		return {
			"action": ACTION_NOT_APPLICABLE,
			"reason": "No Work Orders exist for this execution — the single-agent Full Pipeline default applies.",
			"work_order": None,
			"blocking_work_order": None,
		}

	in_progress = next((wo for wo in work_orders if wo.status == "In Progress"), None)
	if in_progress:
		return {
			"action": ACTION_WAIT,
			"reason": f"{in_progress.name} is already In Progress — only one Work Order runs at a time in this foundation.",
			"work_order": in_progress.name,
			"blocking_work_order": None,
		}

	# work_orders is already ordered sequence asc (get_work_orders_for_command's
	# own order_by) — the first non-terminal entry is the earliest-sequence
	# one still needing attention.
	pending = [wo for wo in work_orders if wo.status not in TERMINAL_STATUSES]
	if not pending:
		return {
			"action": ACTION_ALL_COMPLETED,
			"reason": "Every Work Order for this execution has reached a terminal status.",
			"work_order": None,
			"blocking_work_order": None,
		}

	next_work_order = pending[0]

	blocker = next(
		(wo for wo in work_orders if wo.sequence < next_work_order.sequence and wo.status != "Completed"),
		None,
	)
	if blocker:
		return {
			"action": ACTION_BLOCKED,
			"reason": (
				f"{blocker.name} (sequence {blocker.sequence}, status {blocker.status}) has not completed — "
				f"{next_work_order.name} cannot start yet."
			),
			"work_order": next_work_order.name,
			"blocking_work_order": blocker.name,
		}

	if next_work_order.status == "Draft":
		return {
			"action": ACTION_PROMOTE_TO_READY,
			"reason": f"{next_work_order.name} is next in sequence but still Draft — mark it Ready before it can run.",
			"work_order": next_work_order.name,
			"blocking_work_order": None,
		}

	# Ready or Blocked — both are statuses mark_work_order_running already
	# accepts (ai_factory_work_order.WORK_ORDER_STATUS_TRANSITIONS).
	return {
		"action": ACTION_RUN,
		"reason": f"{next_work_order.name} is next in sequence and eligible to run.",
		"work_order": next_work_order.name,
		"blocking_work_order": None,
	}


@frappe.whitelist()
def get_orchestration_decision(ai_command):
	"""The single explicit entry point into the Multi-Agent Orchestrator
	Foundation — the "opt-in only" invocation the 15.5.0 acceptance criteria
	requires. Nothing elsewhere in the codebase calls this; it only runs when
	a caller asks for it by name.

	Composes get_execution_orchestration_state with decide_next_action's
	recommendation, plus the recommended Work Order's own agent assignments
	(role_in_execution/agent_code/assignment_status) — reading both Work
	Orders and Agent Assignments to decide what runs next, per the roadmap
	objective, without this function ever creating, starting, or
	transitioning anything itself. Read-only; usable by any user with the
	underlying DocTypes' own All-role read access, same convention as
	ai_factory.ai_factory.work_order's get_work_orders_for_command/
	get_work_order_summary."""
	state = get_execution_orchestration_state(ai_command)
	decision = decide_next_action(ai_command, work_orders=state["work_orders"])

	decision["assigned_agents"] = (
		[
			{
				"agent_code": assignment.agent_code,
				"role_in_execution": assignment.role_in_execution,
				"assignment_status": assignment.assignment_status,
			}
			for assignment in get_work_order_agent_assignments(decision["work_order"])
		]
		if decision.get("work_order")
		else []
	)

	state["decision"] = decision

	work_order_suffix = f" ({decision['work_order']})" if decision.get("work_order") else ""
	_log_orchestrator_audit(ai_command, f"Orchestration decision for {ai_command}: {decision['action']}{work_order_suffix}")

	return state


# ---------------------------------------------------------------------------
# Agent Routing (v15.5.1 / Phase 2.5 extension — build_15_5_1)
# ---------------------------------------------------------------------------

# Every rank here matches the authority_level of that agent_type's own
# default agent in ai_factory.ai_factory.agents.DEFAULT_AGENTS exactly (e.g.
# Engineering agents all seed at "Level 3 - Code Changes") — routing never
# invents a stricter or looser bar than the org chart it was seeded from.
AUTHORITY_LEVEL_ORDER = [
	"Level 1 - Read Only",
	"Level 2 - Plan Only",
	"Level 3 - Code Changes",
	"Level 4 - Test Execution",
	"Level 5 - Migration / Build",
	"Level 6 - Deployment",
	"Level 7 - Production-Critical",
]

AGENT_TYPE_DEFAULT_DIVISION = {
	"Executive": "Executive Office",
	"Architecture": "Architecture Division",
	"Engineering": "Engineering Division",
	"QA": "QA Division",
	"Operations": "Operations Division",
	"Knowledge": "Knowledge Division",
	"PMO": "PMO Division",
}

AGENT_TYPE_MIN_AUTHORITY = {
	"Executive": "Level 2 - Plan Only",
	"Architecture": "Level 2 - Plan Only",
	"Engineering": "Level 3 - Code Changes",
	"QA": "Level 4 - Test Execution",
	"Operations": "Level 6 - Deployment",
	"Knowledge": "Level 1 - Read Only",
	"PMO": "Level 2 - Plan Only",
}

# AI Factory Work Order Type.type_code (ai_factory.ai_factory.work_order.
# DEFAULT_WORK_ORDER_TYPES) -> the agent_type that kind of work routes to
# when routing the Builder role. Builder is deliberately the only role
# resolved from work_order_type — every other role has one fixed home
# agent_type regardless of what the Work Order is about (ROLE_AGENT_TYPE
# below), matching assignments.DEFAULT_EXECUTION_ROLE_MAP's existing
# Planner=ai_cto_agent/Reviewer+Tester=review_test_agent/Deployer=
# deployment_agent/Knowledge=knowledge_engineer convention exactly.
WORK_ORDER_TYPE_AGENT_TYPE = {
	"feature": "Engineering",
	"bugfix": "Engineering",
	"refactor": "Engineering",
	"review": "QA",
	"deployment": "Operations",
	"documentation": "Knowledge",
}

# role_in_execution (ai_factory_agent_assignment.json's own Select options)
# -> its one fixed home agent_type. "Builder" is deliberately absent — see
# WORK_ORDER_TYPE_AGENT_TYPE above. "Coordinator" is new in 15.5.1: no
# existing convention assigns it anywhere, so it's routed to PMO
# (work_order_manager) as the natural fit for orchestration-coordination
# work.
ROLE_AGENT_TYPE = {
	"Planner": "Executive",
	"Reviewer": "QA",
	"Tester": "QA",
	"Deployer": "Operations",
	"Knowledge": "Knowledge",
	"Coordinator": "PMO",
}


def _authority_level_rank(authority_level):
	"""Position of authority_level in AUTHORITY_LEVEL_ORDER, or -1 if blank
	or not one of the seven known levels — ranking it below every real level
	so a blank/invalid authority_level is always excluded by a minimum-level
	filter rather than accidentally passing one."""
	try:
		return AUTHORITY_LEVEL_ORDER.index(authority_level)
	except ValueError:
		return -1


def get_agent_current_load(agent_code):
	"""Count of agent_code's own non-terminal AI Factory Agent Assignment
	records (assignment_status Assigned or Working) — the routing function's
	load-balancing signal. Completed/Failed/Skipped (terminal) and
	Post-Processing (background Knowledge-role bookkeeping, never a blocking
	assignment — see assignments.assign_default_agents_for_execution) are
	excluded, since neither reflects capacity actually in use right now.
	Returns 0 for a blank agent_code rather than counting every assignment."""
	if not agent_code:
		return 0
	return frappe.db.count(
		"AI Factory Agent Assignment",
		{"agent_code": agent_code, "assignment_status": ["in", ["Assigned", "Working"]]},
	)


def _candidate_agents_for_agent_type(agent_type):
	"""Active agents of agent_type (ai_factory.ai_factory.agents.
	get_agents_by_type already restricts to is_active=1/status=Active),
	further restricted to that agent_type's own home division
	(AGENT_TYPE_DEFAULT_DIVISION) and to at least its expected minimum
	authority_level (AGENT_TYPE_MIN_AUTHORITY, ranked by
	AUTHORITY_LEVEL_ORDER) — an agent whose division or authority_level was
	hand-edited away from that agent_type's norm is never a routing
	candidate, regardless of load."""
	division = AGENT_TYPE_DEFAULT_DIVISION.get(agent_type)
	min_rank = _authority_level_rank(AGENT_TYPE_MIN_AUTHORITY.get(agent_type))
	return [
		agent
		for agent in get_agents_by_type(agent_type)
		if (division is None or agent.get("division") == division) and _authority_level_rank(agent.get("authority_level")) >= min_rank
	]


def _pick_least_loaded_agent(candidates):
	"""agent_code of the candidate (as returned by get_agents_by_type/
	_candidate_agents_for_agent_type) with the lowest current load
	(get_agent_current_load), ties broken alphabetically by agent_name for a
	deterministic result. None if candidates is empty."""
	if not candidates:
		return None
	ranked = sorted(candidates, key=lambda agent: (get_agent_current_load(agent["agent_code"]), agent["agent_name"]))
	return ranked[0]["agent_code"]


def _agent_type_for_route(work_order_type, role_in_execution):
	"""The agent_type routing should target for one (work_order_type,
	role_in_execution) pair. Every role except Builder has one fixed home
	agent_type (ROLE_AGENT_TYPE) regardless of what the Work Order is about.
	Builder is resolved from the Work Order's own work_order_type instead
	(WORK_ORDER_TYPE_AGENT_TYPE), since it's the one role
	select_claude_code_agent_code already specializes by task content rather
	than a single fixed division. Returns None when nothing maps — an
	untyped Work Order routing a Builder, or a role_in_execution outside the
	known set — the caller's signal that this Work Order/role is ambiguous
	and should fall back to select_claude_code_agent_code."""
	if role_in_execution and role_in_execution != "Builder":
		return ROLE_AGENT_TYPE.get(role_in_execution)
	return WORK_ORDER_TYPE_AGENT_TYPE.get(work_order_type)


def _route_agent_for_work_order(work_order, role_in_execution):
	"""Shared implementation behind route_agent_for_work_order (public,
	plain agent_code) and get_routing_recommendation (whitelisted, richer
	explanation) — resolved once so the two never disagree. Returns
	(agent_code, matched_agent_type, used_fallback):
	- matched_agent_type is the agent_type this routed on, or None if it fell
	  all the way through to the select_claude_code_agent_code fallback.
	- used_fallback is True whenever select_claude_code_agent_code's existing
	  behavior (not this build's new routing) is what actually produced the
	  result — the "ambiguous" case the 15.5.1 acceptance criteria calls out.

	Priority order:
	1. "claude_code_agent" if that agent record exists and is active — the
	   same explicit admin override select_claude_code_agent_code honors,
	   kept first here so a manually-created override agent always wins
	   regardless of routing.
	2. The Engineering frontend/report keyword specialization
	   (assignments.FRONTEND_UI_KEYWORDS/REPORT_DASHBOARD_KEYWORDS) applied
	   against the Work Order's own title/description, when routing targets
	   Engineering — an unambiguous frontend/report Work Order still gets its
	   matching specialist before load-balancing decides between the rest.
	3. The least-loaded active agent among _candidate_agents_for_agent_type's
	   candidates for the agent_type _agent_type_for_route resolves.
	4. select_claude_code_agent_code(work_order.work_order_title,
	   work_order.description) — the existing, pre-15.5.1 selection
	   behavior — whenever nothing above resolves an agent_code."""
	if get_agent_by_code("claude_code_agent"):
		return "claude_code_agent", None, False

	agent_type = _agent_type_for_route(work_order.work_order_type, role_in_execution)

	if agent_type == "Engineering":
		text = f"{work_order.work_order_title or ''}\n{work_order.description or ''}"
		if text_matches_keywords(text, FRONTEND_UI_KEYWORDS) and get_agent_by_code("frontend_ui_engineer"):
			return "frontend_ui_engineer", agent_type, False
		if text_matches_keywords(text, REPORT_DASHBOARD_KEYWORDS) and get_agent_by_code("report_dashboard_engineer"):
			return "report_dashboard_engineer", agent_type, False

	if agent_type:
		picked = _pick_least_loaded_agent(_candidate_agents_for_agent_type(agent_type))
		if picked:
			return picked, agent_type, False

	fallback_code = select_claude_code_agent_code(work_order.work_order_title, work_order.description)
	return fallback_code, None, True


def _get_work_order_routing_fields(work_order_name):
	"""ai_command/work_order_title/description/work_order_type for one Work
	Order — the only fields route_agent_for_work_order/
	get_routing_recommendation need. Throws if work_order_name doesn't
	resolve to a real AI Factory Work Order — a caller programming error,
	same convention as ai_factory.ai_factory.work_order._get_work_order_doc."""
	if not frappe.db.exists("AI Factory Work Order", work_order_name):
		frappe.throw(f"No AI Factory Work Order found for '{work_order_name}'.")

	return frappe.db.get_value(
		"AI Factory Work Order",
		work_order_name,
		["ai_command", "work_order_title", "description", "work_order_type"],
		as_dict=True,
	)


def route_agent_for_work_order(work_order_name, role_in_execution="Builder"):
	"""Recommend the agent_code best suited to run role_in_execution for one
	AI Factory Work Order — the 15.5.1 Agent Routing acceptance criteria's
	"routing function that considers agent_type, division, authority_level,
	and current load" (see _route_agent_for_work_order for the full priority
	order). Generalizes assignments.select_claude_code_agent_code, which
	only ever resolves the Builder role for a whole execution by keyword
	text alone, falling back to it verbatim whenever this Work Order/role
	combination is ambiguous (no work_order_type, an unrecognized one, or no
	active agent matching the resolved agent_type) — an ambiguous Work Order
	is never worse off than before this build existed.

	Returns None only if select_claude_code_agent_code's own fallback also
	finds no active agent anywhere in its chain — same "no agent available"
	contract callers must already handle for that function. Read-only: never
	creates or mutates an Agent Assignment itself (see
	ai_factory.ai_factory.work_order.assign_agent_to_work_order for actually
	recording the outcome)."""
	work_order = _get_work_order_routing_fields(work_order_name)
	agent_code, _matched_agent_type, _used_fallback = _route_agent_for_work_order(work_order, role_in_execution)
	return agent_code


@frappe.whitelist()
def get_routing_recommendation(work_order_name, role_in_execution="Builder"):
	"""Whitelisted entry point for 15.5.1 Agent Routing — same "read-only
	decision + one best-effort audit log entry" contract as
	get_orchestration_decision (15.5.0). Resolves route_agent_for_work_order's
	recommendation and reports back enough of its own reasoning
	(matched_agent_type, current_load, used_fallback) for a caller to
	understand why, without ever creating, starting, or transitioning a Work
	Order, Agent Assignment, or AI Command — assign_agent_to_work_order is
	still what actually records an outcome. Read-only; usable by any user
	with the underlying DocTypes' own All-role read access, same convention
	as get_orchestration_decision."""
	work_order = _get_work_order_routing_fields(work_order_name)
	agent_code, matched_agent_type, used_fallback = _route_agent_for_work_order(work_order, role_in_execution)

	result = {
		"work_order": work_order_name,
		"role_in_execution": role_in_execution,
		"agent_code": agent_code,
		"matched_agent_type": matched_agent_type,
		"used_fallback": used_fallback,
		"current_load": get_agent_current_load(agent_code) if agent_code else None,
	}

	fallback_suffix = " (fell back to select_claude_code_agent_code)" if used_fallback else ""
	_log_orchestrator_audit(
		work_order.ai_command,
		f"Routing recommendation for {work_order_name} ({role_in_execution}): {agent_code or 'none'}{fallback_suffix}",
		event_type="Agent Routing Computed",
	)

	return result


# ---------------------------------------------------------------------------
# Sequential Execution (v15.5.2 / Phase 2.5 extension — build_15_5_2)
# ---------------------------------------------------------------------------


def _advance_work_order_chain(ai_command):
	"""Mutating implementation behind advance_work_order_chain/
	advance_sequential_execution — the first logic in this module that acts
	on decide_next_action's recommendation instead of only reporting it.
	Only ever takes the two actions decide_next_action allows to be acted on:

	- promote_to_ready: mark_work_order_ready the recommended Work Order,
	  then re-decide once more, since a freshly-promoted Work Order that is
	  now immediately Ready-and-eligible should also start in the same call
	  rather than needing a second round trip.
	- run: mark_work_order_running the recommended Work Order.

	wait/blocked/all_completed/not_applicable never mutate anything — same
	as decide_next_action's own contract. Returns decide_next_action's own
	decision dict (recomputed fresh after any mutation) with one extra key,
	"advanced": the ordered list of actions actually taken here (empty when
	nothing was eligible to advance)."""
	decision = decide_next_action(ai_command)
	advanced = []

	if decision["action"] == ACTION_PROMOTE_TO_READY:
		mark_work_order_ready(decision["work_order"])
		advanced.append(ACTION_PROMOTE_TO_READY)
		decision = decide_next_action(ai_command)

	if decision["action"] == ACTION_RUN:
		mark_work_order_running(decision["work_order"])
		advanced.append(ACTION_RUN)
		decision = decide_next_action(ai_command)

	decision["advanced"] = advanced
	return decision


def advance_work_order_chain(ai_command):
	"""Public, plain (non-whitelisted) entry point to _advance_work_order_chain
	— what ai_factory.ai_factory.work_order.mark_work_order_completed's
	best-effort auto-advance (v15.5.2) calls right after a Work Order
	completes, and what advance_sequential_execution (whitelisted, below)
	itself calls. Deliberately un-audited here, same convention as
	route_agent_for_work_order (15.5.1) — logging happens only at the
	explicit whitelisted entry point below; this function's own mutations
	(mark_work_order_ready/mark_work_order_running) already write their own
	"Work Order Status Changed" audit entries regardless of caller, so
	logging again here would only duplicate that, not add information.

	Throws if ai_command doesn't resolve to a real AI Command — a caller
	programming error, same convention as get_execution_orchestration_state."""
	if not ai_command or not frappe.db.exists("AI Command", ai_command):
		frappe.throw(f"No AI Command found for '{ai_command}'.")
	return _advance_work_order_chain(ai_command)


@frappe.whitelist()
def advance_sequential_execution(ai_command):
	"""Whitelisted, explicit entry point for 15.5.2 Sequential Execution —
	same "decide, optionally act, log once" shape as get_orchestration_decision
	(15.5.0) / get_routing_recommendation (15.5.1), except this one can
	actually change a Work Order's status (promote_to_ready/run only — see
	_advance_work_order_chain). Manual/Desk-button use: starts the first
	eligible Work Order in a chain (there is no predecessor completion to
	auto-trigger that first step), or re-nudges a chain that stalled for any
	reason. Every subsequent step after the first already advances on its
	own the moment each Work Order is marked Completed — see
	work_order.mark_work_order_completed's auto-advance. A no-op whenever
	nothing is eligible to promote/run (wait/blocked/all_completed/
	not_applicable) — same as before this build."""
	decision = advance_work_order_chain(ai_command)

	if decision.get("advanced"):
		work_order_suffix = f" ({decision['work_order']})" if decision.get("work_order") else ""
		_log_orchestrator_audit(
			ai_command,
			f"Sequential execution advanced for {ai_command}: {'+'.join(decision['advanced'])}{work_order_suffix}",
			event_type="Sequential Execution Advanced",
		)

	return decision


# ---------------------------------------------------------------------------
# Parallel Execution Foundation (v15.5.3 / Phase 2.5 extension — build_15_5_3)
# ---------------------------------------------------------------------------


def get_parallel_work_order_settings():
	"""(allow_parallel_work_orders: bool, max_parallel_work_orders: int) read
	from AI Factory Settings — same cint/"or 1" fallback convention
	runtime.check_execution_lock already uses for allow_parallel_executions/
	max_parallel_executions, extended here to Work Orders. Lazy-imported:
	runtime.py doesn't import this module, so no circularity risk, but every
	other reach into runtime.py from this file (_log_orchestrator_audit) is
	already lazy — kept consistent here rather than importing at module
	load time."""
	from ai_factory.ai_factory.runtime import get_settings

	settings = get_settings()
	return cint(settings.allow_parallel_work_orders), cint(settings.max_parallel_work_orders) or 1


def _in_progress_work_orders(work_orders, exclude_work_order=None):
	"""Work Orders already In Progress, in work_orders — the concurrency
	usage signal both check_work_order_concurrency_lock and
	decide_parallel_work_order_actions read. exclude_work_order lets a Work
	Order about to be (re-)started exclude itself from its own count."""
	return [wo for wo in work_orders if wo.status == "In Progress" and wo.name != exclude_work_order]


def check_work_order_concurrency_lock(ai_command, exclude_work_order=None):
	"""Return (allowed: bool, message: str|None) — the Work Order-level
	analogue of runtime.check_execution_lock. A no-op (always allowed) when
	allow_parallel_work_orders is disabled: nothing before 15.5.3 ever
	enforced "only one Work Order In Progress at a time" as an actual lock —
	that was always just decide_next_action's own recommendation, never a
	guarantee against a direct mark_work_order_running call — so leaving
	this disabled by default is what keeps sequential mode's behavior
	unaffected. When enabled, blocks starting exclude_work_order (or
	evaluating in general, if omitted) whenever ai_command already has
	max_parallel_work_orders or more OTHER Work Orders In Progress."""
	allow_parallel, max_parallel = get_parallel_work_order_settings()
	if not allow_parallel:
		return True, None

	work_orders = get_work_orders_for_command(ai_command)
	in_progress = _in_progress_work_orders(work_orders, exclude_work_order=exclude_work_order)
	if len(in_progress) >= max_parallel:
		return False, f"Maximum parallel Work Orders ({max_parallel}) already In Progress for {ai_command}."
	return True, None


def decide_parallel_work_order_actions(ai_command, work_orders=None):
	"""Pure decision function generalizing decide_next_action to recommend up
	to max_parallel_work_orders Work Orders at once instead of always exactly
	one — the 15.5.3 acceptance criteria's "independent Work Orders don't
	block each other." Same blocking rule as decide_next_action: a Work
	Order is only eligible once every strictly-lower-sequence Work Order for
	the same execution has reached Completed; two Work Orders that share a
	sequence number never block one another, so a "wave" of same-sequence
	Work Orders is what this build lets run concurrently.

	When allow_parallel_work_orders is disabled, delegates to
	decide_next_action verbatim and wraps its single recommendation as a
	0-or-1-item actions list — provably identical behavior to before this
	build, satisfying "sequential mode remains the unaffected default".

	Promoting a Draft Work Order to Ready never itself consumes a
	concurrency slot (it doesn't start anything), so every eligible,
	unblocked Draft is promoted in the same pass; only the actual "run"
	actions are capped at the currently available slots
	(max_parallel_work_orders minus how many are already In Progress).

	Returns a dict: action (one ACTION_* constant summarizing the overall
	outcome), reason, actions (list of {"work_order", "action"} — action is
	always ACTION_PROMOTE_TO_READY or ACTION_RUN), parallel_enabled,
	max_parallel_work_orders, in_progress_count, and blocking_work_order
	(only set when action is ACTION_BLOCKED)."""
	work_orders = get_work_orders_for_command(ai_command) if work_orders is None else work_orders
	allow_parallel, max_parallel = get_parallel_work_order_settings()

	base = {
		"parallel_enabled": bool(allow_parallel),
		"max_parallel_work_orders": max_parallel,
	}

	if not work_orders:
		return {
			**base,
			"action": ACTION_NOT_APPLICABLE,
			"reason": "No Work Orders exist for this execution — the single-agent Full Pipeline default applies.",
			"actions": [],
			"in_progress_count": 0,
		}

	in_progress_count = len(_in_progress_work_orders(work_orders))

	if not allow_parallel:
		decision = decide_next_action(ai_command, work_orders=work_orders)
		decision["actions"] = (
			[{"work_order": decision["work_order"], "action": decision["action"]}]
			if decision["action"] in (ACTION_PROMOTE_TO_READY, ACTION_RUN)
			else []
		)
		decision.update(base, in_progress_count=in_progress_count)
		return decision

	available_slots = max(0, max_parallel - in_progress_count)
	pending = [wo for wo in work_orders if wo.status not in TERMINAL_STATUSES and wo.status != "In Progress"]

	if not pending:
		if in_progress_count:
			return {
				**base,
				"action": ACTION_WAIT,
				"reason": f"{in_progress_count} Work Order(s) already In Progress — nothing else is eligible yet.",
				"actions": [],
				"in_progress_count": in_progress_count,
			}
		return {
			**base,
			"action": ACTION_ALL_COMPLETED,
			"reason": "Every Work Order for this execution has reached a terminal status.",
			"actions": [],
			"in_progress_count": in_progress_count,
		}

	actions = []
	run_count = 0
	blocking_work_order = None
	slot_starved = False
	for work_order in pending:
		blocker = next(
			(wo for wo in work_orders if wo.sequence < work_order.sequence and wo.status != "Completed"),
			None,
		)
		if blocker:
			blocking_work_order = blocking_work_order or blocker.name
			continue

		if work_order.status == "Draft":
			actions.append({"work_order": work_order.name, "action": ACTION_PROMOTE_TO_READY})
		elif run_count < available_slots:
			actions.append({"work_order": work_order.name, "action": ACTION_RUN})
			run_count += 1
		else:
			slot_starved = True

	if not actions:
		if blocking_work_order:
			return {
				**base,
				"action": ACTION_BLOCKED,
				"reason": f"{blocking_work_order} has not completed — no later Work Order can start yet.",
				"actions": [],
				"in_progress_count": in_progress_count,
				"blocking_work_order": blocking_work_order,
			}
		return {
			**base,
			"action": ACTION_WAIT,
			"reason": f"Maximum parallel Work Orders ({max_parallel}) already In Progress for {ai_command}.",
			"actions": [],
			"in_progress_count": in_progress_count,
		}

	overall_action = ACTION_RUN if run_count else ACTION_PROMOTE_TO_READY
	promote_count = len(actions) - run_count
	reason = f"{len(actions)} Work Order(s) eligible ({run_count} to run, {promote_count} to promote to Ready)"
	if slot_starved:
		reason += f" — {max_parallel} parallel slot(s) already in use, some eligible Work Orders are waiting for one to free up"
	return {
		**base,
		"action": overall_action,
		"reason": reason + ".",
		"actions": actions,
		"in_progress_count": in_progress_count,
	}


def _advance_parallel_work_orders(ai_command):
	"""Mutating implementation behind advance_parallel_work_orders/
	advance_parallel_execution — same two-pass shape as
	_advance_work_order_chain (15.5.2), generalized to a list of actions
	instead of exactly one. Promotes every eligible Draft Work Order to
	Ready first, then re-decides once so any Work Order freshly Ready is
	also considered for running in the same call, then starts up to the
	currently available concurrency slots (mark_work_order_running) — which
	itself also re-checks check_work_order_concurrency_lock, so this never
	exceeds max_parallel_work_orders even if called concurrently. Returns
	decide_parallel_work_order_actions' own dict (recomputed fresh after any
	mutation) plus "advanced": the ordered list of (action, work_order_name)
	tuples actually taken here (empty when nothing was eligible)."""
	decision = decide_parallel_work_order_actions(ai_command)
	advanced = []

	to_promote = [item["work_order"] for item in decision["actions"] if item["action"] == ACTION_PROMOTE_TO_READY]
	for work_order_name in to_promote:
		mark_work_order_ready(work_order_name)
		advanced.append((ACTION_PROMOTE_TO_READY, work_order_name))

	if to_promote:
		decision = decide_parallel_work_order_actions(ai_command)

	to_run = [item["work_order"] for item in decision["actions"] if item["action"] == ACTION_RUN]
	for work_order_name in to_run:
		mark_work_order_running(work_order_name)
		advanced.append((ACTION_RUN, work_order_name))

	if to_run:
		decision = decide_parallel_work_order_actions(ai_command)

	decision["advanced"] = advanced
	return decision


def advance_parallel_work_orders(ai_command):
	"""Public, plain (non-whitelisted) entry point to
	_advance_parallel_work_orders — mirrors advance_work_order_chain (15.5.2)
	exactly, generalized to start more than one Work Order at once. Throws
	if ai_command doesn't resolve to a real AI Command, same convention as
	advance_work_order_chain. Deliberately un-audited here, same convention
	as advance_work_order_chain — logging happens only at the explicit
	whitelisted entry point below."""
	if not ai_command or not frappe.db.exists("AI Command", ai_command):
		frappe.throw(f"No AI Command found for '{ai_command}'.")
	return _advance_parallel_work_orders(ai_command)


def advance_work_order_orchestration(ai_command):
	"""Auto-advance dispatcher used by
	ai_factory.ai_factory.work_order.mark_work_order_completed's best-effort
	hook — the single place that decides whether a completed Work Order's
	execution advances sequentially (advance_work_order_chain, 15.5.2,
	default) or in parallel (advance_parallel_work_orders, 15.5.3, opt-in).
	Reads allow_parallel_work_orders itself so callers never need to branch
	on the setting; the default (disabled) path calls advance_work_order_
	chain exactly as 15.5.2 left it, so sequential mode is unaffected."""
	allow_parallel, _max_parallel = get_parallel_work_order_settings()
	if allow_parallel:
		return advance_parallel_work_orders(ai_command)
	return advance_work_order_chain(ai_command)


@frappe.whitelist()
def advance_parallel_execution(ai_command):
	"""Whitelisted entry point for 15.5.3 Parallel Execution Foundation —
	same "decide, act, log once" shape as advance_sequential_execution
	(15.5.2), generalized to start up to max_parallel_work_orders eligible
	Work Orders at once instead of exactly one. A no-op whenever nothing is
	eligible to promote/run — including when allow_parallel_work_orders is
	disabled and decide_parallel_work_order_actions has delegated straight
	to decide_next_action."""
	decision = advance_parallel_work_orders(ai_command)

	if decision.get("advanced"):
		advanced_suffix = "+".join(f"{action}:{name}" for action, name in decision["advanced"])
		_log_orchestrator_audit(
			ai_command,
			f"Parallel execution advanced for {ai_command}: {advanced_suffix}",
			event_type="Parallel Execution Advanced",
		)

	return decision


# ---------------------------------------------------------------------------
# Retry & Recovery (v15.5.4 / Phase 2.5 extension — build_15_5_4)
# ---------------------------------------------------------------------------


def get_failed_work_orders(ai_command, work_orders=None):
	"""Every Failed Work Order for one AI Command, in sequence order — the
	read-only signal resume_orchestrated_execution acts on. Pass work_orders
	(as returned by get_work_orders_for_command, already ordered sequence
	asc) to reuse a snapshot already fetched by the caller instead of
	querying again; omitted, it fetches its own."""
	work_orders = get_work_orders_for_command(ai_command) if work_orders is None else work_orders
	return [work_order.name for work_order in work_orders if work_order.status == "Failed"]


def _resume_failed_work_order_chain(ai_command):
	"""Mutating implementation behind resume_failed_execution/
	resume_orchestrated_execution. Retries every currently-Failed Work Order
	for ai_command (work_order.retry_work_order — Failed -> Ready, clearing
	failure_reason, incrementing retry_count), then advances the
	orchestration exactly as a normal completion would
	(advance_work_order_orchestration — sequential or parallel, whichever
	allow_parallel_work_orders currently selects).

	Never touches an already-Completed Work Order: retry_work_order itself
	throws for anything that isn't currently Failed, and
	decide_next_action/decide_parallel_work_order_actions (which
	advance_work_order_orchestration ultimately calls) only ever consider
	the earliest non-terminal Work Order(s) — a Completed predecessor is
	read, never re-run. This is what makes "resume from the failed Work
	Order, not from the beginning" true by construction, rather than this
	build needing its own bespoke skip-Completed logic.

	Throws if there is no Failed Work Order for ai_command to resume — same
	"nothing to retry" contract as runtime.retry_failed_step. Returns
	advance_work_order_orchestration's own decision dict with one extra
	key, "retried": the ordered list of Work Order names actually retried."""
	failed_work_orders = get_failed_work_orders(ai_command)
	if not failed_work_orders:
		frappe.throw(f"No Failed Work Order found to resume for '{ai_command}'.")

	for work_order_name in failed_work_orders:
		retry_work_order(work_order_name)

	decision = advance_work_order_orchestration(ai_command)
	decision["retried"] = failed_work_orders
	return decision


def resume_failed_execution(ai_command):
	"""Public, plain (non-whitelisted) entry point to
	_resume_failed_work_order_chain — mirrors advance_work_order_chain
	(15.5.2)/advance_parallel_work_orders (15.5.3)'s own plain/whitelisted
	split. Throws if ai_command doesn't resolve to a real AI Command, same
	convention as advance_work_order_chain. Does NOT check
	allow_retry_failed_step itself — resume_orchestrated_execution (the
	whitelisted entry point, below) is what gates and audits that; this
	plain function is for a caller that has already decided a retry should
	happen. Deliberately un-audited here, same convention as
	advance_work_order_chain/advance_parallel_work_orders — logging happens
	only at the explicit whitelisted entry point below."""
	if not ai_command or not frappe.db.exists("AI Command", ai_command):
		frappe.throw(f"No AI Command found for '{ai_command}'.")
	return _resume_failed_work_order_chain(ai_command)


@frappe.whitelist()
def resume_orchestrated_execution(ai_command):
	"""Whitelisted, explicit entry point for 15.5.4 Retry & Recovery — same
	"decide, act, log once" shape as advance_sequential_execution (15.5.2)/
	advance_parallel_execution (15.5.3), except this one retries every
	Failed Work Order for ai_command before advancing (see
	_resume_failed_work_order_chain). Manual/Desk-button use: recovers an
	orchestrated multi-Work-Order run from a partial failure without
	restarting anything that already completed.

	Gated by allow_retry_failed_step (AI Factory Settings) — the same
	policy switch runtime.retry_failed_step already uses to gate automatic
	retry at the AI Command step level, generalized here to Work Orders. A
	blocked attempt writes a best-effort "Safety Blocked" audit log entry
	and re-raises, same convention as runtime.retry_failed_step/
	cancel_execution, rather than silently no-op-ing."""
	from ai_factory.ai_factory.runtime import get_settings

	settings = get_settings()
	if not cint(settings.allow_retry_failed_step):
		_log_orchestrator_audit(
			ai_command, f"Resume blocked for {ai_command} — allow_retry_failed_step is disabled", event_type="Safety Blocked"
		)
		frappe.throw("Retrying failed steps is disabled in AI Factory Settings")

	decision = resume_failed_execution(ai_command)

	retried_suffix = "+".join(decision.get("retried") or [])
	_log_orchestrator_audit(
		ai_command,
		f"Resumed orchestrated run for {ai_command}: retried {retried_suffix}",
		event_type="Orchestrated Execution Resumed",
	)

	return decision


# ---------------------------------------------------------------------------
# Orchestrator Dashboard Summary (v15.5.5 / Phase 2.5 extension — build_15_5_5)
# ---------------------------------------------------------------------------

EMPTY_ORCHESTRATOR_DASHBOARD_SUMMARY = {
	"total_orchestrated_runs": 0,
	"active_runs": 0,
	"queued_runs": 0,
	"completed_runs": 0,
}


@frappe.whitelist()
def get_orchestrator_dashboard_summary():
	"""Rolled-up, system-wide summary of orchestrated multi-agent runs — every
	AI Command that has at least one active AI Factory Work Order (the same
	"coordination_applicable" signal get_execution_orchestration_state already
	uses, generalized across every execution instead of just one) — for the
	Dashboard's Orchestrated Runs card (15.5.5 acceptance criteria: "Summary
	card shows active/queued/completed orchestrated runs").

	Deliberately permission-agnostic (frappe.db.sql, not frappe.get_all) and
	rolled-up counts only, same convention as skills.get_skills_tools_summary/
	project_health.get_project_health_summary: never a raw Work Order listing
	beyond what a viewer's own AI Command/Work Order permissions already
	surface elsewhere (the Work Order Progress card, scoped to one execution).
	Never raises — returns EMPTY_ORCHESTRATOR_DASHBOARD_SUMMARY on any failure,
	same "the dashboard must not break because of this card" contract as
	get_build_controller_summary.

	Bucketed per orchestrated AI Command (not per Work Order):
	- active_runs: at least one of its Work Orders is currently In Progress.
	- completed_runs: every one of its Work Orders has reached Completed.
	- queued_runs: everything else for an orchestrated run — still has a
	  Draft/Ready/Blocked Work Order and nothing In Progress yet, OR is
	  stalled behind a Failed/Cancelled Work Order (decide_next_action's own
	  ACTION_BLOCKED case). Both read as "not currently running, not yet
	  finished" from this card's three-bucket view — resume_orchestrated_
	  execution (15.5.4) is how a stalled run gets unstuck."""
	try:
		rows = frappe.db.sql(
			"""
			SELECT ai_command,
				SUM(CASE WHEN status = 'In Progress' THEN 1 ELSE 0 END) AS in_progress_count,
				SUM(CASE WHEN status = 'Completed' THEN 1 ELSE 0 END) AS completed_count,
				COUNT(*) AS total_count
			FROM `tabAI Factory Work Order`
			WHERE is_active = 1 AND ai_command IS NOT NULL AND ai_command != ''
			GROUP BY ai_command
			""",
			as_dict=True,
		)
	except Exception:
		return dict(EMPTY_ORCHESTRATOR_DASHBOARD_SUMMARY)

	active_runs = 0
	queued_runs = 0
	completed_runs = 0

	for row in rows:
		if cint(row.in_progress_count) > 0:
			active_runs += 1
		elif cint(row.completed_count) == cint(row.total_count):
			completed_runs += 1
		else:
			queued_runs += 1

	return {
		"total_orchestrated_runs": len(rows),
		"active_runs": active_runs,
		"queued_runs": queued_runs,
		"completed_runs": completed_runs,
	}
