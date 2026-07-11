# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Assignment Foundation (v15.1.1 / Phase 2.1 extension; role-based
Builder selection added in v15.1.3).

Assignment-tracking helpers that connect AI Factory Agent records to a
running execution, without changing how the execution itself runs. Every
function here is defensive by design: a missing/inactive agent, a duplicate
assignment, or an unexpected error never raises into the caller — the actual
Phase 1 pipeline (ai_factory.ai_factory.runtime) must keep working exactly as
before whether or not assignment-tracking succeeds. This is not a Work Order
Engine — nothing here schedules, gates, or drives execution; it only records
who was assigned to what, after the fact.

15.1.3 adds one narrow exception to "after the fact": select_claude_code_agent_code
decides which agent the Builder role should be for a given command's text,
so ai_factory.ai_factory.runtime can compile and send a role-based prompt to
Claude Code. It's still just a lookup — the same function is used both when
the Builder assignment is first created (start_development_execution) and
again right before Claude actually runs, so the two never disagree.

create_audit_log is imported lazily (inside each function, not at module
load) to avoid a circular import: runtime.py imports this module at the top
level to call assign_default_agents_for_execution.

15.4.2 (Work Order Assignment) adds an optional work_order param to
create_agent_assignment so an AI Factory Work Order can carry one or more
agent assignments by reusing this same doctype/function instead of a
second, duplicate one — see ai_factory.ai_factory.work_order.
assign_agent_to_work_order, the Work Order-facing entry point that resolves
a work order's own execution_id/project_app before delegating here."""

import logging
import traceback

import frappe
from frappe.utils import cint, now_datetime

from ai_factory.ai_factory.agents import get_agent_by_code

# Application-level log (logs/ai_factory_assignments.log). Explicit level:
# frappe.logger() defaults to WARNING/ERROR outside the dev server, which
# would otherwise silently drop these INFO entries.
ASSIGNMENT_LOGGER = frappe.logger("ai_factory_assignments", allow_site=True)
ASSIGNMENT_LOGGER.setLevel(logging.INFO)

ASSIGNMENT_FIELDS = [
	"name",
	"execution_id",
	"project_app",
	"work_order",
	"agent",
	"agent_code",
	"division",
	"role_in_execution",
	"assignment_status",
	"assigned_at",
	"started_at",
	"completed_at",
	"summary",
	"error_message",
	"prompt_template_used",
	"compiled_prompt_generated",
]

TERMINAL_STATUSES = ("Completed", "Failed", "Skipped")

# Maps a pipeline display-stage key to the AI Factory Agent code(s) that
# should be assigned to it, in preference order. Only "claude_code_agent"
# has a documented fallback today (no agent is seeded with that code yet —
# see get_default_agent_for_pipeline_step); the rest have a single, direct
# match to one of the 15.1.0 default agents.
PIPELINE_STEP_DEFAULT_AGENTS = {
	"ai_cto_agent": ["ai_cto_agent"],
	"claude_code_agent": ["claude_code_agent", "frappe_backend_engineer"],
	"review_test_agent": ["review_test_agent"],
	"deployment_agent": ["deployment_agent"],
	"knowledge_engineer": ["knowledge_engineer"],
}

# (pipeline step key, role_in_execution) pairs assigned when an execution
# starts — see assign_default_agents_for_execution. Review & Test Agent
# covers both the Reviewer and Tester roles as two separate assignments.
DEFAULT_EXECUTION_ROLE_MAP = [
	("ai_cto_agent", "Planner"),
	("claude_code_agent", "Builder"),
	("review_test_agent", "Reviewer"),
	("review_test_agent", "Tester"),
	("deployment_agent", "Deployer"),
	("knowledge_engineer", "Knowledge"),
]


def get_default_agent_for_pipeline_step(step_key):
	"""Return the agent_code that should be assigned to a given pipeline
	stage: the agent literally coded for that stage if it exists and is
	active, else the first active fallback in PIPELINE_STEP_DEFAULT_AGENTS.
	Returns None if nothing in the chain resolves to a real, active agent."""
	for candidate_code in PIPELINE_STEP_DEFAULT_AGENTS.get(step_key, []):
		if get_agent_by_code(candidate_code):
			return candidate_code
	return None


# 15.1.3 — lightweight, keyword-only specialization for the Builder role. A
# real Work Order Engine would classify tasks properly; this only recognizes
# a handful of unambiguous frontend/report terms in the CEO's own command
# text so obviously-UI or obviously-report work gets its matching specialist
# instead of the generic Backend Engineer. Text that doesn't clearly match
# either list falls through to the default chain — "safely detectable" means
# staying silent on ambiguous text, not guessing.
FRONTEND_UI_KEYWORDS = [
	"frontend",
	"front-end",
	"front end",
	"user interface",
	"ui/ux",
	"ux design",
	"css",
	"javascript",
	"client script",
	"html",
	"web page",
	"webpage",
	"responsive design",
	"page layout",
	"stylesheet",
	"desk theme",
]

REPORT_DASHBOARD_KEYWORDS = [
	"report",
	"dashboard",
	"query report",
	"script report",
	"kpi",
	"analytics",
	"chart",
	"graph",
	"pivot table",
	"data visualization",
]


def text_matches_keywords(text, keywords):
	"""True if any of keywords appears in text (case-insensitive). Public
	(no leading underscore) since 15.5.1 — ai_factory.ai_factory.orchestrator's
	route_agent_for_work_order reuses this and FRONTEND_UI_KEYWORDS/
	REPORT_DASHBOARD_KEYWORDS to apply the same Builder-role specialization
	to a Work Order's own title/description."""
	lowered = (text or "").lower()
	return any(keyword in lowered for keyword in keywords)


def select_claude_code_agent_code(command_title=None, command_message=None):
	"""Resolve the agent_code the Builder role should run Claude Code as, for
	a command's title/message text, in priority order:

	1. "claude_code_agent" if that agent record exists and is active — an
	   explicit admin override (most installs never create this record, since
	   it isn't part of the 15.1.0 default org chart).
	2. "frontend_ui_engineer" if the command text clearly reads as frontend/UI
	   work (FRONTEND_UI_KEYWORDS) and that agent is active.
	3. "report_dashboard_engineer" if the command text clearly reads as
	   report/dashboard work (REPORT_DASHBOARD_KEYWORDS) and that agent is
	   active.
	4. "frappe_backend_engineer" (the default) if active.

	Returns None only if none of the above resolve to a real, active agent —
	callers must treat that as "no agent available", not proceed silently."""
	if get_agent_by_code("claude_code_agent"):
		return "claude_code_agent"

	text = f"{command_title or ''}\n{command_message or ''}"

	if text_matches_keywords(text, FRONTEND_UI_KEYWORDS) and get_agent_by_code("frontend_ui_engineer"):
		return "frontend_ui_engineer"

	if text_matches_keywords(text, REPORT_DASHBOARD_KEYWORDS) and get_agent_by_code("report_dashboard_engineer"):
		return "report_dashboard_engineer"

	if get_agent_by_code("frappe_backend_engineer"):
		return "frappe_backend_engineer"

	return None


def create_agent_assignment(execution_id, project_app, agent_code, role_in_execution, work_order=None, initial_status="Assigned"):
	"""Create (or reuse) the assignment of agent_code to execution_id in the
	given role. Only active agents can be assigned — a missing, Disabled,
	Retired, or otherwise inactive agent_code fails gracefully: logged
	server-side, returns None, never raises. Never creates a duplicate for
	the same (execution_id, agent_code, role_in_execution, work_order) —
	returns the existing assignment's name instead.

	work_order (15.4.2) is optional and defaults to "" (no Work Order), same
	as an unset Link field's stored value — so existing execution-level
	callers that never pass it keep deduping exactly as before, while a Work
	Order's own agent (assigned via
	ai_factory.ai_factory.work_order.assign_agent_to_work_order) dedupes
	per work_order instead, letting the same agent/role be assigned once per
	Work Order even when several Work Orders share one execution_id.

	initial_status (15.4.8) defaults to "Assigned" — every existing caller
	keeps its exact previous behavior. assign_default_agents_for_execution
	passes "Post-Processing" for the Knowledge role, so the Knowledge
	Engineer's assignment record reads as background/non-blocking bookkeeping
	from the moment it's created, never as an active/blocking pipeline
	assignment — see PIPELINE_STEP_DEFAULT_AGENTS."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		ASSIGNMENT_LOGGER.warning(
			"Skipped assignment: agent_code=%s (role=%s, execution=%s) is missing, Disabled/Retired, or inactive.",
			agent_code,
			role_in_execution,
			execution_id,
		)
		return None

	existing = frappe.db.exists(
		"AI Factory Agent Assignment",
		{
			"execution_id": execution_id,
			"agent_code": agent["agent_code"],
			"role_in_execution": role_in_execution,
			"work_order": work_order or "",
		},
	)
	if existing:
		return existing

	try:
		doc = frappe.new_doc("AI Factory Agent Assignment")
		doc.execution_id = execution_id
		doc.project_app = project_app
		doc.agent = agent["name"]
		doc.role_in_execution = role_in_execution
		doc.work_order = work_order
		doc.assignment_status = initial_status or "Assigned"
		doc.assigned_at = now_datetime()
		doc.is_active = 1
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		ASSIGNMENT_LOGGER.error(
			"Failed to create assignment for agent_code=%s (role=%s, execution=%s): %s",
			agent_code,
			role_in_execution,
			execution_id,
			traceback.format_exc()[:2000],
		)
		return None

	_log_assignment_timeline(
		execution_id, "Agent Assigned", f"Agent assigned: {agent['agent_name']} as {role_in_execution}"
	)

	return doc.name


def assign_default_agents_for_execution(execution_id, project_app, command_title=None, command_message=None):
	"""Create the default agent assignments for a freshly started execution,
	matching the current 5-stage display pipeline (AI CTO Agent -> Claude
	Code Agent -> Review & Test Agent -> Deployment Agent -> Final Result):
	AI CTO Agent as Planner; a Builder (select_claude_code_agent_code(command_title,
	command_message) — the "Claude Code Agent" agent record if one exists, else
	a frontend/report specialist if the command text clearly calls for one,
	else Frappe Backend Engineer); Review & Test Agent as both Reviewer and
	Tester; Deployment Agent as Deployer; and Knowledge Engineer as Knowledge
	if available — created with assignment_status="Post-Processing" (15.4.8),
	not "Assigned", since knowledge capture runs in the background after
	Final Result, never as an active/blocking pipeline assignment. Assignment-
	tracking only — never raises, never blocks execution start, and never
	required for the pipeline to actually run (see module docstring)."""
	created = []
	try:
		for step_key, role in DEFAULT_EXECUTION_ROLE_MAP:
			if step_key == "claude_code_agent":
				agent_code = select_claude_code_agent_code(command_title, command_message)
			else:
				agent_code = get_default_agent_for_pipeline_step(step_key)
			if not agent_code:
				continue
			initial_status = "Post-Processing" if step_key == "knowledge_engineer" else "Assigned"
			name = create_agent_assignment(execution_id, project_app, agent_code, role, initial_status=initial_status)
			if name:
				created.append(name)
	except Exception:
		ASSIGNMENT_LOGGER.error(
			"assign_default_agents_for_execution failed for execution=%s: %s",
			execution_id,
			traceback.format_exc()[:2000],
		)
	return created


def get_execution_agent_assignments(execution_id):
	"""All assignments for a given execution, in the order they were
	created, enriched with each agent's display name (agent_name isn't
	stored on the assignment itself — only agent_code/division are fetched
	fields — so it's resolved here in one extra batch query)."""
	if not execution_id:
		return []

	assignments = frappe.get_all(
		"AI Factory Agent Assignment",
		filters={"execution_id": execution_id},
		fields=ASSIGNMENT_FIELDS,
		order_by="creation asc",
	)
	if not assignments:
		return assignments

	agent_names = {
		a.name: a.agent_name
		for a in frappe.get_all(
			"AI Factory Agent",
			filters={"name": ["in", list({a.agent for a in assignments if a.agent})]},
			fields=["name", "agent_name"],
		)
	}
	for a in assignments:
		a["agent_name"] = agent_names.get(a.agent) or a.agent_code or a.agent

	return assignments


def update_agent_assignment_status(
	assignment_name,
	status,
	summary=None,
	output=None,
	error_message=None,
	timeline_message=None,
	prompt_template_used=None,
	compiled_prompt_generated=None,
):
	"""Update an assignment's status (+ optional summary/output/error/prompt-
	compilation bookkeeping), stamping started_at/completed_at appropriately,
	and log a timeline entry for the transition (skipped if the status isn't
	actually changing, so calling this repeatedly with the same status never
	duplicates timeline entries). timeline_message, if given, replaces the
	generic "<agent> status changed to <status>" wording with caller-supplied
	text (e.g. "Claude Code executing as <Agent Name>") — still subject to
	the same status-changed gate and create_audit_log's own dedup window, so
	it never duplicates either. Never raises — assignment bookkeeping must
	never break the pipeline it's observing."""
	if not assignment_name:
		return None

	try:
		doc = frappe.get_doc("AI Factory Agent Assignment", assignment_name)
	except frappe.DoesNotExistError:
		ASSIGNMENT_LOGGER.warning("update_agent_assignment_status: '%s' not found", assignment_name)
		return None

	try:
		status_changed = bool(status) and status != doc.assignment_status

		if status:
			doc.assignment_status = status
			if status == "Working" and not doc.started_at:
				doc.started_at = now_datetime()
			if status in TERMINAL_STATUSES and not doc.completed_at:
				doc.completed_at = now_datetime()
		if summary is not None:
			doc.summary = summary
		if output is not None:
			doc.output = output
		if error_message is not None:
			doc.error_message = error_message
		if prompt_template_used is not None:
			doc.prompt_template_used = prompt_template_used
		if compiled_prompt_generated is not None:
			doc.compiled_prompt_generated = cint(compiled_prompt_generated)

		doc.save(ignore_permissions=True)
		frappe.db.commit()

		if status_changed:
			agent_name = frappe.db.get_value("AI Factory Agent", doc.agent, "agent_name") or doc.agent_code or doc.agent
			_log_assignment_timeline(
				doc.execution_id, "Agent Status Changed", timeline_message or f"{agent_name} status changed to {status}"
			)

		return doc.name
	except Exception:
		ASSIGNMENT_LOGGER.error(
			"update_agent_assignment_status failed for '%s': %s", assignment_name, traceback.format_exc()[:2000]
		)
		return None


def _log_assignment_timeline(execution_id, event_type, event_message):
	"""Best-effort timeline entry on the owning execution's AI Runtime Audit
	Log — a no-op if execution_id isn't a real AI Command (e.g. called from
	a test/console context with a made-up id). create_audit_log already
	dedupes an identical event within a short window, so this doesn't need
	its own duplicate check on top."""
	if not execution_id or not frappe.db.exists("AI Command", execution_id):
		return

	from ai_factory.ai_factory.runtime import create_audit_log

	create_audit_log(execution_id, event_type, event_message)
