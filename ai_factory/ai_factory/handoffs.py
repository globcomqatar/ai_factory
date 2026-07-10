# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Collaboration & Handoffs (v15.1.7).

Structured handoff records between AI Factory Agents, so work can move
cleanly from planning to development, review, testing, deployment, and
knowledge capture. This is a tracking-and-context layer — not the Project
Registry, not a full Work Order Engine, not the Multi-Agent Orchestrator,
the Roadmap Runner, or the Autonomous Build Controller: nothing here
schedules, gates, or drives execution, and the existing Phase 1/2.1 runtime
never waits for a handoff to be accepted before continuing. A handoff is a
record of "this work moved from agent A to agent B," created alongside the
pipeline's own steps, not a control point the pipeline depends on.

Every write helper here is defensive by design, mirroring
ai_factory.ai_factory.assignments/memory/skills/kpi: a missing/inactive
to_agent, a missing required field, or an unexpected DB error is logged
(logs/ai_factory_handoffs.log) and skipped (returns None), never raised —
handoff bookkeeping must never be able to break the pipeline it's observing.
Every read helper uses plain frappe.get_all (no ignore_permissions), so AI
Factory Agent Handoff's own permission rule (System Manager full access,
"All" read-only — same shape as AI Factory Agent Assignment/Memory, chosen
because the Dashboard's "Agent Handoffs" card shows row-level data, not just
rolled-up counts) is what actually gates a caller.

create_agent_handoff never creates a duplicate for the same (execution_id,
from_agent, to_agent, handoff_type, summary) combination while the existing
record is still active — the existing record's name is returned instead,
matching the AI Factory Agent Handoff controller's own duplicate-prevention
rule. This is what makes it safe to call from a pipeline stage that might
run more than once for the same execution (a retry, a rerun) without
piling up duplicate handoffs.

_log_handoff_timeline lazy-imports ai_factory.ai_factory.runtime (inside the
function, not at module load) to avoid a circular import: runtime.py imports
this module at the top level to create handoffs at the pipeline's key
transitions.

15.1.8 adds one more lifecycle hook: whenever a handoff's status actually
transitions into Completed/Blocked, _set_handoff_status also creates a
Handoff Completed/Blocked learning event for the receiving agent (see
_maybe_create_learning_event_for_handoff) — ai_factory.ai_factory.
specialization is lazy-imported inside that function, matching this
module's own lazy-import convention for cross-module calls triggered from a
lifecycle hook."""

import logging
import re
import traceback

import frappe
from frappe.utils import cint, now_datetime

from ai_factory.ai_factory.agents import get_agent_by_code

# Application-level log (logs/ai_factory_handoffs.log), matching the same
# per-concern logger pattern already used for agents/assignments/prompts/
# memory/skills/kpi. Explicit level: frappe.logger() defaults to
# WARNING/ERROR outside the dev server, which would otherwise silently drop
# these INFO entries.
HANDOFF_LOGGER = frappe.logger("ai_factory_handoffs", allow_site=True)
HANDOFF_LOGGER.setLevel(logging.INFO)

HANDOFF_FIELDS = [
	"name",
	"handoff_title",
	"handoff_code",
	"execution_id",
	"project_app",
	"from_agent",
	"from_agent_code",
	"from_role",
	"to_agent",
	"to_agent_code",
	"to_role",
	"handoff_type",
	"handoff_status",
	"priority",
	"summary",
	"details",
	"expected_output",
	"acceptance_criteria",
	"blocker_reason",
	"rejection_reason",
	"sent_at",
	"accepted_at",
	"completed_at",
	"is_active",
	"creation",
]

# Reasonable ceiling so a caller can never be handed an unbounded inbox/
# recent-handoffs list — mirrors ai_factory.ai_factory.memory's
# MAX_RELEVANT_MEMORIES / ai_factory.ai_factory.skills' MAX_*_PER_AGENT caps.
MAX_INBOX_ITEMS = 20
MAX_RECENT_HANDOFFS = 20

# Default pipeline-transition map (spec section 11) — current_agent_code ->
# the agent_code candidates (in preference order) that would receive the
# NEXT handoff in the default 5-stage pipeline (AI CTO Agent -> Builder ->
# Review & Test Agent -> Deployment Agent -> Knowledge Engineer). The
# Builder step has no single fixed agent_code (see
# ai_factory.ai_factory.assignments.select_claude_code_agent_code), so
# ai_cto_agent's entry lists every Builder candidate in the same preference
# order that function already uses — get_next_agent_for_handoff returns the
# first one that's active. This is a lookup table only; nothing here decides
# or drives anything.
DEFAULT_HANDOFF_CHAIN = {
	"ai_cto_agent": ["claude_code_agent", "frappe_backend_engineer", "frontend_ui_engineer", "report_dashboard_engineer"],
	"frappe_backend_engineer": ["review_test_agent"],
	"frontend_ui_engineer": ["review_test_agent"],
	"report_dashboard_engineer": ["review_test_agent"],
	"claude_code_agent": ["review_test_agent"],
	"review_test_agent": ["deployment_agent"],
	"deployment_agent": ["knowledge_engineer"],
}

# Fixed, verbatim summary strings for the runtime's 4 default pipeline
# handoffs (spec section 5 A-D) — kept as named constants (not re-typed at
# each ai_factory.ai_factory.runtime call site) so the exact same string is
# always used, which is what lets create_agent_handoff's duplicate check
# correctly recognize a retried/rerun stage as the same handoff rather than
# a new one.
HANDOFF_SUMMARY_PLANNING_TO_DEVELOPMENT = "Development task ready for implementation"
HANDOFF_SUMMARY_DEVELOPMENT_TO_REVIEW = "Code changes ready for review and testing"
HANDOFF_SUMMARY_REVIEW_TO_DEPLOYMENT = "Reviewed work ready for deployment/build/install if applicable"
HANDOFF_SUMMARY_DEPLOYMENT_TO_KNOWLEDGE = "Execution result ready for knowledge capture"


def _slugify(value):
	value = (value or "").strip().lower()
	value = re.sub(r"[^a-z0-9]+", "_", value)
	return re.sub(r"_+", "_", value).strip("_")


def _generate_handoff_code(handoff_type, from_agent_code=None, to_agent_code=None):
	parts = [_slugify(handoff_type) or "handoff"]
	if from_agent_code:
		parts.append(_slugify(from_agent_code))
	if to_agent_code:
		parts.append(_slugify(to_agent_code))
	parts.append(frappe.generate_hash(length=8))
	return "_".join(part for part in parts if part)


def _build_handoff_title(handoff_type, from_label, to_label):
	return f"{handoff_type}: {from_label or 'System'} -> {to_label}"


def _resolve_role_for_agent(execution_id, agent_code):
	"""The most recent role_in_execution an agent held on this execution, per
	AI Factory Agent Assignment, or None if there isn't one — best-effort
	context for from_role/to_role, never required for a handoff to be
	created."""
	if not execution_id or not agent_code:
		return None
	return frappe.db.get_value(
		"AI Factory Agent Assignment",
		{"execution_id": execution_id, "agent_code": agent_code},
		"role_in_execution",
		order_by="creation desc",
	)


def _enrich_handoffs_with_agent_names(handoffs):
	"""Adds from_agent_name/to_agent_name (agent_name isn't stored on the
	handoff itself — only the Link + agent_code are) — same batch-lookup
	pattern ai_factory.ai_factory.assignments.get_execution_agent_assignments
	already uses."""
	if not handoffs:
		return handoffs

	linked = list({h.from_agent for h in handoffs if h.from_agent} | {h.to_agent for h in handoffs if h.to_agent})
	agent_names = {}
	if linked:
		agent_names = {
			a.name: a.agent_name
			for a in frappe.get_all("AI Factory Agent", filters={"name": ["in", linked]}, fields=["name", "agent_name"])
		}

	for h in handoffs:
		h["from_agent_name"] = agent_names.get(h.from_agent) or h.from_agent_code or "System"
		h["to_agent_name"] = agent_names.get(h.to_agent) or h.to_agent_code or h.to_agent

	return handoffs


def _log_handoff_timeline(execution_id, event_type, event_message):
	"""Best-effort timeline entry on the owning execution's AI Runtime Audit
	Log — a no-op if execution_id isn't a real AI Command (e.g. called from a
	test/console context with a made-up id). create_audit_log already
	dedupes an identical event within a short window, so this doesn't need
	its own duplicate check on top."""
	if not execution_id or not frappe.db.exists("AI Command", execution_id):
		return

	from ai_factory.ai_factory.runtime import create_audit_log

	create_audit_log(execution_id, event_type, event_message)


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------


def create_agent_handoff(
	execution_id,
	project_app,
	from_agent_code,
	to_agent_code,
	handoff_type,
	summary,
	details=None,
	expected_output=None,
	acceptance_criteria=None,
	priority="Medium",
	initial_status=None,
):
	"""Create (or reuse) a handoff from from_agent_code to to_agent_code.
	Only an active to_agent can receive a handoff — a missing, Disabled,
	Retired, or otherwise inactive to_agent_code fails gracefully: logged
	server-side, returns None, never raises. from_agent_code is optional
	(a handoff can originate from "System" with no agent on the From side).
	Never creates a duplicate active handoff for the same (execution_id,
	from_agent, to_agent, handoff_type, summary) — returns the existing
	handoff's name instead, so this is always safe to call more than once
	for the same pipeline transition (a retry, a rerun) within one
	execution. Created directly as handoff_status="Sent" (stamping sent_at)
	— a handoff produced by the runtime is, by definition, already on its
	way to the receiving agent, not a draft.

	initial_status (15.4.8) overrides that default "Sent" status — every
	existing caller keeps its exact previous behavior by leaving it unset.
	create_execution_finish_handoff (Deployment -> Knowledge) passes
	"Informational": that handoff is a background/audit record of knowledge
	capture being queued, not something anyone needs to accept/reject/
	complete, and it must never be mistaken for a handoff that's "awaiting
	action" and therefore holding anything (e.g. the Build Controller) open."""
	summary = (summary or "").strip()
	if not summary:
		HANDOFF_LOGGER.warning("create_agent_handoff: summary is required — skipped.")
		return None
	if not handoff_type:
		HANDOFF_LOGGER.warning("create_agent_handoff: handoff_type is required — skipped.")
		return None

	to_agent = get_agent_by_code(to_agent_code) if to_agent_code else None
	if not to_agent:
		HANDOFF_LOGGER.warning(
			"create_agent_handoff: to_agent_code=%s is missing, Disabled/Retired, or inactive — skipped.",
			to_agent_code,
		)
		return None

	from_agent = get_agent_by_code(from_agent_code) if from_agent_code else None

	existing = frappe.db.exists(
		"AI Factory Agent Handoff",
		{
			"execution_id": execution_id or "",
			"from_agent": from_agent["name"] if from_agent else None,
			"to_agent": to_agent["name"],
			"handoff_type": handoff_type,
			"summary": summary,
			"is_active": 1,
		},
	)
	if existing:
		return existing

	try:
		doc = frappe.new_doc("AI Factory Agent Handoff")
		doc.handoff_code = _generate_handoff_code(handoff_type, from_agent_code, to_agent_code)
		doc.handoff_title = _build_handoff_title(
			handoff_type, from_agent["agent_name"] if from_agent else from_agent_code, to_agent["agent_name"]
		)
		doc.execution_id = execution_id or ""
		doc.project_app = project_app or ""
		if from_agent:
			doc.from_agent = from_agent["name"]
		doc.from_agent_code = from_agent_code or ""
		doc.from_role = _resolve_role_for_agent(execution_id, from_agent_code) or ""
		doc.to_agent = to_agent["name"]
		doc.to_agent_code = to_agent_code
		doc.to_role = _resolve_role_for_agent(execution_id, to_agent_code) or ""
		doc.handoff_type = handoff_type
		doc.handoff_status = initial_status or "Sent"
		doc.priority = priority or "Medium"
		doc.summary = summary
		doc.details = details
		doc.expected_output = expected_output
		doc.acceptance_criteria = acceptance_criteria
		doc.sent_at = now_datetime()
		doc.is_active = 1
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		HANDOFF_LOGGER.error("create_agent_handoff failed: %s", traceback.format_exc()[:2000])
		return None

	_log_handoff_timeline(
		execution_id,
		"Handoff Created",
		f"Handoff sent: {doc.from_agent_code or 'System'} -> {doc.to_agent_code} ({handoff_type})",
	)
	HANDOFF_LOGGER.info(
		"Created AI Factory Agent Handoff '%s' (%s -> %s, type=%s, execution=%s)",
		doc.name,
		from_agent_code,
		to_agent_code,
		handoff_type,
		execution_id,
	)
	return doc.name


def create_execution_finish_handoff(execution_id):
	"""Create (at most once per execution_id) the Deployment Agent ->
	Knowledge Engineer handoff for execution_id's finish line (spec section
	5D). Mirrors ai_factory.ai_factory.memory.create_memory_from_execution's
	shape: a one-argument convenience wrapper called from the runtime's
	universal finish-line hook, fired for every outcome (success, failure,
	cancel) since it's an audit record of knowledge capture, not a gate on
	anything. Never raises; returns None if execution_id doesn't resolve to a
	real AI Command.

	15.4.8 — Pipeline Restore: created directly as handoff_status=
	"Informational" (not the usual "Sent") — this handoff was already
	non-blocking (nothing ever reads its status before proceeding — see
	build_controller.py, which only watches AI Command.status/is_running),
	but "Informational" makes that explicit instead of implying it's an
	active handoff awaiting acceptance/completion by the Knowledge Engineer.
	It must never be able to hold the Build Controller open."""
	if not execution_id or not frappe.db.exists("AI Command", execution_id):
		return None

	from ai_factory.ai_factory.assignments import get_execution_agent_assignments

	deployer = next(
		(a for a in get_execution_agent_assignments(execution_id) if a.role_in_execution == "Deployer"),
		None,
	)
	from_agent_code = (deployer.agent_code if deployer else None) or "deployment_agent"

	command = frappe.get_doc("AI Command", execution_id)

	return create_agent_handoff(
		execution_id=execution_id,
		project_app=command.project_app,
		from_agent_code=from_agent_code,
		to_agent_code="knowledge_engineer",
		handoff_type="Deployment to Knowledge",
		summary=HANDOFF_SUMMARY_DEPLOYMENT_TO_KNOWLEDGE,
		initial_status="Informational",
	)


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------


def get_execution_handoffs(execution_id):
	"""All handoffs for a given execution, in creation order, enriched with
	each agent's display name — same convention as
	ai_factory.ai_factory.assignments.get_execution_agent_assignments."""
	if not execution_id:
		return []
	handoffs = frappe.get_all(
		"AI Factory Agent Handoff", filters={"execution_id": execution_id}, fields=HANDOFF_FIELDS, order_by="creation asc"
	)
	return _enrich_handoffs_with_agent_names(handoffs)


def get_agent_inbox(agent_code, status=None):
	"""Handoffs addressed TO agent_code — its "inbox". Defaults to
	handoff_status="Sent" (the literal "awaiting this agent's action" state)
	when status isn't given; pass an explicit status (e.g. "Accepted",
	"Completed") to see a different slice. Returns [] — never raises — for a
	missing/inactive agent_code, capped at MAX_INBOX_ITEMS, newest first."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		return []

	filters = {"to_agent": agent["name"], "is_active": 1, "handoff_status": status or "Sent"}
	handoffs = frappe.get_all(
		"AI Factory Agent Handoff", filters=filters, fields=HANDOFF_FIELDS, order_by="creation desc", limit=MAX_INBOX_ITEMS
	)
	return _enrich_handoffs_with_agent_names(handoffs)


def get_latest_relevant_handoff(agent_code, execution_id=None):
	"""The single most relevant active handoff addressed to agent_code — the
	one ai_factory.ai_factory.prompts.build_agent_handoff_block folds into a
	compiled prompt's "Agent Handoff Context" section. Prefers a handoff
	scoped to execution_id (if given) over any other; within that, the most
	recently created active handoff wins. Returns None (never raises) if
	agent_code is missing/inactive or no active handoff addressed to it
	exists — both normal, expected outcomes."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		return None

	base_filters = {"to_agent": agent["name"], "is_active": 1}

	if execution_id:
		scoped = frappe.get_all(
			"AI Factory Agent Handoff",
			filters=dict(base_filters, execution_id=execution_id),
			fields=HANDOFF_FIELDS,
			order_by="creation desc",
			limit=1,
		)
		if scoped:
			return _enrich_handoffs_with_agent_names(scoped)[0]

	matches = frappe.get_all(
		"AI Factory Agent Handoff", filters=base_filters, fields=HANDOFF_FIELDS, order_by="creation desc", limit=1
	)
	return _enrich_handoffs_with_agent_names(matches)[0] if matches else None


def get_recent_handoffs(limit=5):
	"""Latest `limit` (capped at MAX_RECENT_HANDOFFS) active handoffs
	system-wide — what the Dashboard's "Agent Handoffs" card shows (see
	ai_factory.ai_factory.runtime.refresh_dashboard), same "recent
	highlights" convention as get_relevant_agent_memories/
	get_execution_agent_assignments."""
	limit = min(cint(limit) or 5, MAX_RECENT_HANDOFFS)
	handoffs = frappe.get_all(
		"AI Factory Agent Handoff", filters={"is_active": 1}, fields=HANDOFF_FIELDS, order_by="creation desc", limit=limit
	)
	return _enrich_handoffs_with_agent_names(handoffs)


def get_execution_handoff_summary(execution_id):
	"""Rolled-up handoff counts + the enriched handoff list for execution_id
	— what ai_factory.ai_factory.runtime.generate_runtime_audit_report's
	"Agent Handoffs" section renders. Never raises; returns zeroed counts and
	an empty list if execution_id has no handoffs."""
	handoffs = get_execution_handoffs(execution_id)
	return {
		"handoffs_created": len(handoffs),
		"handoffs_completed": sum(1 for h in handoffs if h.handoff_status == "Completed"),
		"blocked_handoffs": sum(1 for h in handoffs if h.handoff_status == "Blocked"),
		"rejected_handoffs": sum(1 for h in handoffs if h.handoff_status == "Rejected"),
		"handoffs": handoffs,
	}


def get_next_agent_for_handoff(current_agent_code, handoff_type=None):
	"""The agent_code that should receive the next handoff after
	current_agent_code in the default 5-stage pipeline (spec section 11) —
	the first active candidate in DEFAULT_HANDOFF_CHAIN[current_agent_code].
	handoff_type is accepted for future disambiguation (e.g. an Escalation/
	Blocker/Clarification handoff might route differently than the default
	forward-pipeline chain) but the default chain doesn't yet vary by type —
	this is a lookup only, not a decision-maker that drives anything. Returns
	None if current_agent_code isn't in the chain, or none of its candidates
	resolve to a real, active agent."""
	for candidate_code in DEFAULT_HANDOFF_CHAIN.get(current_agent_code, []):
		if get_agent_by_code(candidate_code):
			return candidate_code
	return None


# ---------------------------------------------------------------------------
# Status transitions
# ---------------------------------------------------------------------------


def _set_handoff_status(handoff_name, status, timeline_event, **field_updates):
	"""Shared status-transition writer for accept/reject/complete/block —
	stamps the given status + any extra fields (accepted_at, rejection_reason,
	etc.), commits, and logs a timeline entry if the status actually changed.
	Never raises; returns the handoff's name, or None if handoff_name doesn't
	resolve to a real record or the write fails."""
	if not handoff_name:
		return None

	try:
		doc = frappe.get_doc("AI Factory Agent Handoff", handoff_name)
	except frappe.DoesNotExistError:
		HANDOFF_LOGGER.warning("%s: '%s' not found", timeline_event, handoff_name)
		return None

	try:
		status_changed = status != doc.handoff_status
		doc.handoff_status = status
		for fieldname, value in field_updates.items():
			doc.set(fieldname, value)
		doc.save(ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		HANDOFF_LOGGER.error("%s failed for '%s': %s", timeline_event, handoff_name, traceback.format_exc()[:2000])
		return None

	if status_changed:
		_log_handoff_timeline(
			doc.execution_id,
			timeline_event,
			f"{timeline_event}: {doc.from_agent_code or 'System'} -> {doc.to_agent_code} ({doc.handoff_type})",
		)
		_maybe_create_learning_event_for_handoff(doc, status)

	HANDOFF_LOGGER.info("%s: '%s' -> %s", timeline_event, handoff_name, status)
	return doc.name


def _maybe_create_learning_event_for_handoff(doc, status):
	"""15.1.8: best-effort Handoff Completed/Blocked learning event for the
	receiving agent (to_agent_code) — the one who actually did (or got stuck
	on) the handed-off work. Never raises; silently does nothing for any
	other status, or if to_agent_code has no confident default
	specialization category to attribute the event to (see
	ai_factory.ai_factory.specialization.infer_specialization_category)."""
	if status not in ("Completed", "Blocked"):
		return
	try:
		from ai_factory.ai_factory.specialization import create_learning_event, infer_specialization_category

		category = infer_specialization_category(doc.to_agent_code)
		if not category:
			return

		create_learning_event(
			agent_code=doc.to_agent_code,
			learning_type="Handoff Completed" if status == "Completed" else "Handoff Blocked",
			specialization_category=category,
			summary=f"Handoff {status.lower()}: {doc.handoff_type}",
			project_app=doc.project_app,
			execution_id=doc.execution_id,
			evidence_reference=doc.name,
			is_positive=(status == "Completed"),
		)
	except Exception:
		HANDOFF_LOGGER.error(
			"Learning event creation failed for handoff '%s': %s", doc.name, traceback.format_exc()[:2000]
		)


def accept_agent_handoff(handoff_name):
	"""Mark handoff_name Accepted, stamping accepted_at. Never raises."""
	return _set_handoff_status(handoff_name, "Accepted", "Handoff Accepted", accepted_at=now_datetime())


def reject_agent_handoff(handoff_name, rejection_reason):
	"""Mark handoff_name Rejected with rejection_reason — required, matching
	the controller's own validate_status_reasons. Returns None (logged,
	never raised) if rejection_reason is blank."""
	rejection_reason = (rejection_reason or "").strip()
	if not rejection_reason:
		HANDOFF_LOGGER.warning("reject_agent_handoff: rejection_reason is required — skipped for '%s'.", handoff_name)
		return None
	return _set_handoff_status(handoff_name, "Rejected", "Handoff Rejected", rejection_reason=rejection_reason)


def complete_agent_handoff(handoff_name, completion_summary=None):
	"""Mark handoff_name Completed, stamping completed_at. completion_summary,
	if given, is appended to `details` as a note — the handoff's own
	`summary` (its original request text, part of the duplicate-prevention
	key) is never overwritten."""
	updates = {"completed_at": now_datetime()}
	if completion_summary:
		existing_details = frappe.db.get_value("AI Factory Agent Handoff", handoff_name, "details") or ""
		updates["details"] = f"{existing_details}\n\n**Completion Note:** {completion_summary}".strip()
	return _set_handoff_status(handoff_name, "Completed", "Handoff Completed", **updates)


def block_agent_handoff(handoff_name, blocker_reason):
	"""Mark handoff_name Blocked with blocker_reason — required, matching the
	controller's own validate_status_reasons. Returns None (logged, never
	raised) if blocker_reason is blank."""
	blocker_reason = (blocker_reason or "").strip()
	if not blocker_reason:
		HANDOFF_LOGGER.warning("block_agent_handoff: blocker_reason is required — skipped for '%s'.", handoff_name)
		return None
	return _set_handoff_status(handoff_name, "Blocked", "Handoff Blocked", blocker_reason=blocker_reason)


# ---------------------------------------------------------------------------
# Whitelisted, System-Manager-only views
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_agent_inbox_summary(agent_code, status=None):
	"""System-Manager-only read of one agent's handoff inbox — backs the
	"View Handoff Inbox" button on the AI Factory Agent form. Thin wrapper
	around get_agent_inbox; never creates, transitions, or modifies
	anything."""
	frappe.only_for("System Manager")
	return get_agent_inbox(agent_code, status=status)
