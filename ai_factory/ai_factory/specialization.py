# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Learning & Specialization (v15.1.8).

Lets AI Factory Agents develop tracked specialization profiles from their
assignments, skills, memory, handoffs, reviews, and runtime outcomes — a
structured metadata layer the AI CTO can later use to make better assignment
decisions. This does not change the underlying AI model or how Claude Code
itself behaves; it is a learning/specialization *tracking* foundation, not
the Project Registry, the Work Order Engine, the Multi-Agent Orchestrator,
the Roadmap Runner, or the Autonomous Build Controller.

Two doctypes, two different shapes:
- `AI Factory Agent Learning Event` is an append-only log — every real
  occurrence (a completed assignment, a failed review, a blocked handoff...)
  gets its own record. No duplicate-prevention rule; history is the point.
- `AI Factory Agent Specialization` is an upserted per-(agent, category)
  profile, updated *incrementally* by each new learning event (spec section
  4's literal scoring rule: confidence_score +=/-= impact_score,
  evidence_count += 1 — see update_agent_specialization_from_learning's own
  docstring for exactly how). This is deliberately different from AI
  Factory Agent KPI's "recompute from scratch every time" philosophy: a
  specialization's confidence_score is a running balance that a seeded
  initial value, a manual System Manager adjustment, or an earlier event
  can all have legitimately contributed to, and an incremental update is
  the only way to advance that balance without silently discarding
  whatever established it.

Every write helper here is defensive by design, mirroring
ai_factory.ai_factory.assignments/memory/skills/kpi/handoffs: a missing/
inactive agent, a missing required field, or an unexpected DB error is
logged (logs/ai_factory_specialization.log) and skipped (returns None),
never raised — learning/specialization bookkeeping must never be able to
break the pipeline or lifecycle hook it's observing. Every read helper uses
plain frappe.get_all (no ignore_permissions), so both doctypes' own
permission rule (System Manager only — "system-managed" per spec, the same
shape as AI Factory Agent KPI) is what actually gates a caller;
get_specialization_dashboard_summary is the one exception, deliberately
using permission-agnostic frappe.db.sql so the Dashboard's rolled-up numbers
stay accurate for any viewer without granting row-level read access to
either System-Manager-only doctype — the same pattern
ai_factory.ai_factory.skills.get_skills_tools_summary already established."""

import logging
import re
import traceback

import frappe
from frappe.utils import add_days, cint, flt, now_datetime, nowdate

from ai_factory.ai_factory.agents import get_agent_by_code

# Application-level log (logs/ai_factory_specialization.log), matching the
# same per-concern logger pattern already used for agents/assignments/
# prompts/memory/skills/kpi/handoffs. Explicit level: frappe.logger()
# defaults to WARNING/ERROR outside the dev server, which would otherwise
# silently drop these INFO entries.
SPECIALIZATION_LOGGER = frappe.logger("ai_factory_specialization", allow_site=True)
SPECIALIZATION_LOGGER.setLevel(logging.INFO)

SPECIALIZATION_CATEGORIES = [
	"Frappe DocTypes",
	"Frappe Backend",
	"Frappe Frontend",
	"Frappe Reports",
	"Frappe Dashboards",
	"ERPNext Customization",
	"ERPCloud Applications",
	"Testing",
	"Review",
	"Deployment",
	"Git",
	"Security",
	"Performance",
	"Documentation",
	"Knowledge",
	"Project Management",
]

SPECIALIZATION_FIELDS = [
	"name",
	"agent",
	"agent_code",
	"specialization_name",
	"specialization_code",
	"specialization_category",
	"specialization_level",
	"confidence_score",
	"evidence_count",
	"successful_assignments",
	"failed_assignments",
	"review_pass_count",
	"review_fail_count",
	"last_evidence_at",
	"source_summary",
	"is_primary_specialization",
	"is_active",
]

LEARNING_EVENT_FIELDS = [
	"name",
	"learning_title",
	"learning_code",
	"agent",
	"agent_code",
	"project_app",
	"execution_id",
	"learning_type",
	"specialization_category",
	"summary",
	"details",
	"evidence_reference",
	"impact_score",
	"is_positive",
	"is_active",
	"created_at",
]

# Reasonable ceiling so a caller can never be handed an unbounded event log
# — mirrors ai_factory.ai_factory.memory's MAX_RELEVANT_MEMORIES.
MAX_LEARNING_EVENTS = 50

# specialization_level thresholds (spec section 4) — checked highest-first.
LEVEL_THRESHOLDS = [
	(80, "Expert"),
	(60, "Advanced"),
	(40, "Skilled"),
	(20, "Developing"),
]

# Default agent_code -> specialization_category mapping (mirrors the 15.1.0
# default org chart and the 15.1.5 default skill assignments) — used to
# infer which specialization a learning event should affect when the
# runtime doesn't have (or need) anything more specific (spec section 5A:
# "category inferred from agent type/role/pipeline step"). Not exhaustive
# over every possible custom agent; an agent_code with no entry here simply
# gets no learning event — never a guess.
DEFAULT_AGENT_SPECIALIZATION_CATEGORY = {
	"ai_cto_agent": "Project Management",
	"solution_architect": "Frappe DocTypes",
	"frappe_backend_engineer": "Frappe Backend",
	"frontend_ui_engineer": "Frappe Frontend",
	"report_dashboard_engineer": "Frappe Reports",
	"review_test_agent": "Testing",
	"deployment_agent": "Deployment",
	"knowledge_engineer": "Knowledge",
	"work_order_manager": "Project Management",
}


def infer_specialization_category(agent_code):
	"""Best-effort specialization_category for agent_code, from the default
	org chart's role. Returns None (no learning event should be created) for
	an agent_code with no confident default."""
	return DEFAULT_AGENT_SPECIALIZATION_CATEGORY.get(agent_code)


def _slugify(value):
	value = (value or "").strip().lower()
	value = re.sub(r"[^a-z0-9]+", "_", value)
	return re.sub(r"_+", "_", value).strip("_")


def _generate_learning_code(learning_type, agent_code=None):
	parts = [_slugify(learning_type) or "learning", _slugify(agent_code) or "agent", frappe.generate_hash(length=8)]
	return "_".join(part for part in parts if part)


def calculate_specialization_level(confidence_score, evidence_count=0):
	"""Specialization tier from confidence_score, per the spec's fixed
	thresholds (0-19 Beginner, 20-39 Developing, 40-59 Skilled, 60-79
	Advanced, 80-100 Expert). evidence_count is accepted for future
	weighting (e.g. requiring a minimum evidence count before a high
	confidence_score is fully trusted) but today's calculation uses
	confidence_score's thresholds alone, exactly as the spec's table defines
	it — mirrors ai_factory.ai_factory.kpi.compute_performance_grade's same
	reasoning."""
	score = flt(confidence_score)
	for threshold, level in LEVEL_THRESHOLDS:
		if score >= threshold:
			return level
	return "Beginner"


# ---------------------------------------------------------------------------
# Learning events (append-only log)
# ---------------------------------------------------------------------------


def create_learning_event(
	agent_code,
	learning_type,
	specialization_category,
	summary,
	project_app=None,
	execution_id=None,
	details=None,
	evidence_reference=None,
	impact_score=1,
	is_positive=True,
):
	"""Create one AI Factory Agent Learning Event, then recompute the
	agent's specialization for specialization_category from its full event
	history (see update_agent_specialization_from_learning). Only an active
	agent_code can receive a learning event — a missing, Disabled, Retired,
	or otherwise inactive agent_code fails gracefully: logged
	(logs/ai_factory_specialization.log), returns None, never raises.
	Unlike AI Factory Agent Handoff/KPI, this never dedupes — every call is
	a genuinely new event, by design (this is a log, not an upserted
	profile)."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		SPECIALIZATION_LOGGER.warning(
			"create_learning_event: agent_code=%s is missing, Disabled/Retired, or inactive — skipped.", agent_code
		)
		return None

	summary = (summary or "").strip()
	if not summary:
		SPECIALIZATION_LOGGER.warning("create_learning_event: summary is required — skipped.")
		return None
	if not learning_type:
		SPECIALIZATION_LOGGER.warning("create_learning_event: learning_type is required — skipped.")
		return None
	if not specialization_category:
		SPECIALIZATION_LOGGER.warning("create_learning_event: specialization_category is required — skipped.")
		return None

	try:
		doc = frappe.new_doc("AI Factory Agent Learning Event")
		doc.learning_title = f"{learning_type} — {agent['agent_name']}"
		doc.learning_code = _generate_learning_code(learning_type, agent_code)
		doc.agent = agent["name"]
		doc.agent_code = agent_code
		doc.project_app = project_app or ""
		doc.execution_id = execution_id or ""
		doc.learning_type = learning_type
		doc.specialization_category = specialization_category
		doc.summary = summary
		doc.details = details
		doc.evidence_reference = evidence_reference
		doc.impact_score = cint(impact_score) or 1
		doc.is_positive = 1 if is_positive else 0
		doc.is_active = 1
		doc.created_at = now_datetime()
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		SPECIALIZATION_LOGGER.error("create_learning_event failed: %s", traceback.format_exc()[:2000])
		return None

	SPECIALIZATION_LOGGER.info(
		"Created AI Factory Agent Learning Event '%s' (agent_code=%s, type=%s, category=%s, positive=%s)",
		doc.name,
		agent_code,
		learning_type,
		specialization_category,
		is_positive,
	)

	update_agent_specialization_from_learning(agent_code, specialization_category)

	return doc.name


def get_agent_learning_events(agent_code, limit=10):
	"""Up to `limit` (capped at MAX_LEARNING_EVENTS) learning events for
	agent_code, newest first. Returns [] — never raises — for a missing
	agent_code."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		return []

	limit = min(cint(limit) or 10, MAX_LEARNING_EVENTS)
	return frappe.get_all(
		"AI Factory Agent Learning Event",
		filters={"agent": agent["name"], "is_active": 1},
		fields=LEARNING_EVENT_FIELDS,
		order_by="creation desc",
		limit=limit,
	)


def get_recent_learning_highlights(agent_code):
	"""The single most recent positive and most recent negative learning
	event for agent_code (independently — may or may not be recent relative
	to each other). Either or both may be None. What
	ai_factory.ai_factory.prompts.build_agent_specialization_block's "recent
	learning" lines show."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		return {"recent_positive": None, "recent_negative": None}

	positive = frappe.get_all(
		"AI Factory Agent Learning Event",
		filters={"agent": agent["name"], "is_active": 1, "is_positive": 1},
		fields=LEARNING_EVENT_FIELDS,
		order_by="creation desc",
		limit=1,
	)
	negative = frappe.get_all(
		"AI Factory Agent Learning Event",
		filters={"agent": agent["name"], "is_active": 1, "is_positive": 0},
		fields=LEARNING_EVENT_FIELDS,
		order_by="creation desc",
		limit=1,
	)
	return {
		"recent_positive": positive[0] if positive else None,
		"recent_negative": negative[0] if negative else None,
	}


# ---------------------------------------------------------------------------
# Specializations (upserted per-agent profile)
# ---------------------------------------------------------------------------


def get_agent_specializations(agent_code, active_only=True):
	"""agent_code's specializations, highest confidence first. Returns []
	— never raises — for a missing agent_code."""
	agent = get_agent_by_code(agent_code, only_active=False)
	if not agent:
		return []

	filters = {"agent": agent["name"]}
	if cint(active_only):
		filters["is_active"] = 1

	return frappe.get_all(
		"AI Factory Agent Specialization",
		filters=filters,
		fields=SPECIALIZATION_FIELDS,
		order_by="confidence_score desc, evidence_count desc",
	)


def update_agent_specialization_from_learning(agent_code, specialization_category):
	"""Apply the single most recently created active AI Factory Agent
	Learning Event for (agent_code, specialization_category) to that pair's
	specialization record, incrementally (spec section 4's literal scoring
	rule): confidence_score += the event's impact_score if positive, -=
	if negative, clamped to [0, 100]; evidence_count += 1; whichever
	breakdown counter matches the event's learning_type
	(successful_assignments/failed_assignments/review_pass_count/
	review_fail_count) += 1; last_evidence_at = the event's created_at.
	Creates the specialization record (starting from confidence_score=0)
	if this is the very first evidence for this agent/category — an
	existing record's current confidence_score/evidence_count (whether from
	an earlier real event or from the seed's initial baseline) is always
	the starting point the new delta is added to, never overwritten from
	scratch. specialization_level is then derived by the AI Factory Agent
	Specialization controller itself (calculate_specialization_level),
	never set here directly.

	Deliberately applies only the latest event, not agent_code/category's
	full history — this function's own signature carries no delta
	information, and its one real caller (create_learning_event) always
	invokes it exactly once, immediately after inserting exactly one new
	event, which is the only usage this incremental design supports safely.
	Calling it again with no new event in between would double-apply that
	same latest event, so treat it as "advance by the newest event," not as
	an idempotent from-scratch recompute. Never raises; returns the
	specialization record's name, or None if agent_code is missing/
	inactive, specialization_category is missing, or there is no learning
	event yet to apply."""
	agent = get_agent_by_code(agent_code, only_active=False)
	if not agent:
		SPECIALIZATION_LOGGER.warning(
			"update_agent_specialization_from_learning: agent_code=%s does not exist — skipped.", agent_code
		)
		return None
	if not specialization_category:
		SPECIALIZATION_LOGGER.warning(
			"update_agent_specialization_from_learning: specialization_category is required — skipped."
		)
		return None

	latest = frappe.get_all(
		"AI Factory Agent Learning Event",
		filters={"agent": agent["name"], "specialization_category": specialization_category, "is_active": 1},
		fields=["learning_type", "impact_score", "is_positive", "created_at"],
		order_by="creation desc",
		limit=1,
	)
	if not latest:
		SPECIALIZATION_LOGGER.warning(
			"update_agent_specialization_from_learning: no learning event yet for agent_code=%s, category=%s — skipped.",
			agent_code,
			specialization_category,
		)
		return None
	event = latest[0]

	try:
		existing = frappe.db.exists(
			"AI Factory Agent Specialization",
			{"agent": agent["name"], "specialization_category": specialization_category, "is_active": 1},
		)
		if existing:
			doc = frappe.get_doc("AI Factory Agent Specialization", existing)
		else:
			doc = frappe.new_doc("AI Factory Agent Specialization")
			doc.agent = agent["name"]
			doc.agent_code = agent_code
			doc.specialization_name = specialization_category
			doc.specialization_code = _slugify(specialization_category)
			doc.specialization_category = specialization_category
			doc.source_summary = "Derived from agent learning events."
			doc.confidence_score = 0.0
			doc.evidence_count = 0
			doc.is_active = 1

		delta = cint(event.impact_score) or 1
		doc.confidence_score = max(0.0, min(100.0, flt(doc.confidence_score) + (delta if cint(event.is_positive) else -delta)))
		doc.evidence_count = cint(doc.evidence_count) + 1
		if event.learning_type == "Successful Assignment":
			doc.successful_assignments = cint(doc.successful_assignments) + 1
		elif event.learning_type == "Failed Assignment":
			doc.failed_assignments = cint(doc.failed_assignments) + 1
		elif event.learning_type == "Review Passed":
			doc.review_pass_count = cint(doc.review_pass_count) + 1
		elif event.learning_type == "Review Failed":
			doc.review_fail_count = cint(doc.review_fail_count) + 1
		if event.created_at:
			doc.last_evidence_at = event.created_at

		if existing:
			doc.save(ignore_permissions=True)
		else:
			doc.insert(ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		SPECIALIZATION_LOGGER.error(
			"update_agent_specialization_from_learning failed for agent_code=%s, category=%s: %s",
			agent_code,
			specialization_category,
			traceback.format_exc()[:2000],
		)
		return None

	SPECIALIZATION_LOGGER.info(
		"Updated specialization for agent_code=%s, category=%s: confidence=%.1f evidence=%s level=%s",
		agent_code,
		specialization_category,
		flt(doc.confidence_score),
		cint(doc.evidence_count),
		doc.specialization_level,
	)
	return doc.name


def get_best_agent_for_specialization(specialization_category, min_confidence=60):
	"""The single active agent (still active — see get_agent_by_code) with
	the highest confidence_score for specialization_category, among active
	specializations at or above min_confidence. Returns None if nothing
	qualifies. Never returns a Disabled/Retired/inactive agent even if its
	specialization record is still on file."""
	candidates = frappe.get_all(
		"AI Factory Agent Specialization",
		filters={"specialization_category": specialization_category, "is_active": 1, "confidence_score": [">=", cint(min_confidence)]},
		fields=SPECIALIZATION_FIELDS,
		order_by="confidence_score desc, evidence_count desc",
		limit=10,
	)
	for candidate in candidates:
		if get_agent_by_code(candidate.agent_code):
			return candidate
	return None


def get_agent_specialization_summary(agent_code):
	"""Compact profile for agent_code: its primary specialization (if one is
	marked), its single highest-confidence active specialization, up to 3
	active specializations, and its most recent learning events. Backs the
	"View Specialization Summary" button on the AI Factory Agent form and
	ai_factory.ai_factory.prompts.build_agent_specialization_block."""
	specializations = get_agent_specializations(agent_code, active_only=True)
	primary = next((s for s in specializations if cint(s.is_primary_specialization)), None)
	top = specializations[0] if specializations else None

	return {
		"agent_code": agent_code,
		"primary_specialization": primary,
		"top_specialization": top,
		"specializations": specializations[:3],
		"recent_learning_events": get_agent_learning_events(agent_code, limit=5),
	}


def get_execution_learning_summary(execution_id):
	"""Rolled-up learning counts for execution_id — what
	ai_factory.ai_factory.runtime.generate_runtime_audit_report's "Agent
	Learning" section renders. learning_events_created is the total events
	logged for this execution; updated_specializations is the count of
	distinct (agent_code, specialization_category) pairs those events
	touched; top_specialization_affected is whichever pair had the most
	events for this execution, or None. Never raises; returns zeroed counts
	for an execution with no learning events."""
	if not execution_id:
		return {"learning_events_created": 0, "updated_specializations": 0, "top_specialization_affected": None, "events": []}

	events = frappe.get_all(
		"AI Factory Agent Learning Event",
		filters={"execution_id": execution_id, "is_active": 1},
		fields=LEARNING_EVENT_FIELDS,
		order_by="creation asc",
	)

	pair_counts = {}
	for event in events:
		key = (event.agent_code, event.specialization_category)
		pair_counts[key] = pair_counts.get(key, 0) + 1

	top_specialization_affected = None
	if pair_counts:
		(agent_code, category), count = max(pair_counts.items(), key=lambda kv: kv[1])
		top_specialization_affected = {"agent_code": agent_code, "specialization_category": category, "event_count": count}

	return {
		"learning_events_created": len(events),
		"updated_specializations": len(pair_counts),
		"top_specialization_affected": top_specialization_affected,
		"events": events,
	}


def get_specialization_dashboard_summary(top_limit=5, improved_limit=5, low_confidence_limit=5, recent_days=7):
	"""Dashboard-facing rollup: top specialized agents (highest confidence,
	any category), most improved agents (most positive learning events in
	the last `recent_days` days — a simple, safe proxy for "improving" since
	there's no historical confidence snapshot to diff against), agents with
	low confidence (active specializations below 40, i.e. below "Skilled"),
	and a recent learning events count. Deliberately permission-agnostic
	(frappe.db.sql, not frappe.get_all) so these numbers stay accurate for
	any dashboard viewer without granting row-level read access to either
	System-Manager-only doctype — see
	ai_factory.ai_factory.skills.get_skills_tools_summary for the same
	pattern."""
	since = add_days(nowdate(), -cint(recent_days))

	top_rows = frappe.db.sql(
		"""
		SELECT s.agent_code, a.agent_name, s.specialization_name, s.specialization_category,
		       s.specialization_level, s.confidence_score
		FROM `tabAI Factory Agent Specialization` s
		LEFT JOIN `tabAI Factory Agent` a ON a.name = s.agent
		WHERE s.is_active = 1
		ORDER BY s.confidence_score DESC
		LIMIT %s
		""",
		(cint(top_limit) or 5,),
		as_dict=True,
	)

	low_confidence_rows = frappe.db.sql(
		"""
		SELECT s.agent_code, a.agent_name, s.specialization_name, s.specialization_category,
		       s.specialization_level, s.confidence_score
		FROM `tabAI Factory Agent Specialization` s
		LEFT JOIN `tabAI Factory Agent` a ON a.name = s.agent
		WHERE s.is_active = 1 AND s.confidence_score < 40
		ORDER BY s.confidence_score ASC
		LIMIT %s
		""",
		(cint(low_confidence_limit) or 5,),
		as_dict=True,
	)

	most_improved_rows = frappe.db.sql(
		"""
		SELECT a.agent_code, a.agent_name, COUNT(*) AS positive_event_count
		FROM `tabAI Factory Agent Learning Event` e
		LEFT JOIN `tabAI Factory Agent` a ON a.name = e.agent
		WHERE e.is_active = 1 AND e.is_positive = 1 AND e.creation >= %s
		GROUP BY a.agent_code, a.agent_name
		ORDER BY positive_event_count DESC
		LIMIT %s
		""",
		(since, cint(improved_limit) or 5),
		as_dict=True,
	)

	recent_learning_events_count = frappe.db.count(
		"AI Factory Agent Learning Event", {"is_active": 1, "creation": [">=", since]}
	)

	return {
		"top_specialized_agents": top_rows,
		"most_improved_agents": most_improved_rows,
		"low_confidence_specializations": low_confidence_rows,
		"recent_learning_events_count": recent_learning_events_count,
	}


# ---------------------------------------------------------------------------
# Whitelisted, System-Manager-only views
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_agent_specialization_view(agent_code):
	"""System-Manager-only read of one agent's specialization profile —
	backs the "View Specialization Summary" button on the AI Factory Agent
	form. Thin wrapper around get_agent_specialization_summary; never
	creates, recomputes, or modifies anything."""
	frappe.only_for("System Manager")
	return get_agent_specialization_summary(agent_code)


# ---------------------------------------------------------------------------
# 15.1.8 default specializations — created once by the
# seed_default_agent_specializations patch, never duplicated.
# ---------------------------------------------------------------------------

DEFAULT_AGENT_SPECIALIZATIONS = {
	"frappe_backend_engineer": ["Frappe Backend", "Frappe DocTypes", "ERPNext Customization"],
	"frontend_ui_engineer": ["Frappe Frontend", "Frappe Dashboards"],
	"report_dashboard_engineer": ["Frappe Reports", "Frappe Dashboards"],
	"review_test_agent": ["Testing", "Review", "Security"],
	"deployment_agent": ["Deployment", "Performance"],
	"knowledge_engineer": ["Knowledge", "Documentation"],
	"work_order_manager": ["Project Management"],
}

SEED_CONFIDENCE_SCORE = 40
SEED_EVIDENCE_COUNT = 1
SEED_SOURCE_SUMMARY = "Seeded from default agent role and skills."


def seed_default_agent_specializations():
	"""Create the initial specialization records for default agents (spec
	section 11) — confidence_score=40 (specialization_level is then derived
	as "Skilled" by the controller, per calculate_specialization_level),
	evidence_count=1, source_summary="Seeded from default agent role and
	skills.". Idempotent — an (agent, specialization_code) pair that
	already has an active record is left completely untouched (never
	re-created, never overwritten). Skips (logs, doesn't fail the migrate)
	any agent_code that isn't there yet."""
	created = []
	for agent_code, categories in DEFAULT_AGENT_SPECIALIZATIONS.items():
		agent = get_agent_by_code(agent_code)
		if not agent:
			SPECIALIZATION_LOGGER.warning(
				"seed_default_agent_specializations: agent_code=%s not found — skipped.", agent_code
			)
			continue

		for category in categories:
			code = _slugify(category)
			existing = frappe.db.exists(
				"AI Factory Agent Specialization", {"agent": agent["name"], "specialization_code": code, "is_active": 1}
			)
			if existing:
				continue

			try:
				doc = frappe.new_doc("AI Factory Agent Specialization")
				doc.agent = agent["name"]
				doc.agent_code = agent_code
				doc.specialization_name = category
				doc.specialization_code = code
				doc.specialization_category = category
				doc.confidence_score = SEED_CONFIDENCE_SCORE
				doc.evidence_count = SEED_EVIDENCE_COUNT
				doc.source_summary = SEED_SOURCE_SUMMARY
				doc.is_active = 1
				doc.insert(ignore_permissions=True)
				created.append(doc.name)
			except Exception:
				SPECIALIZATION_LOGGER.error(
					"seed_default_agent_specializations failed for agent_code=%s, category=%s: %s",
					agent_code,
					category,
					traceback.format_exc()[:2000],
				)

	if created:
		frappe.db.commit()
		SPECIALIZATION_LOGGER.info("Seeded default AI Factory Agent Specializations: %s", ", ".join(created))
	else:
		SPECIALIZATION_LOGGER.info("Default AI Factory Agent Specializations already present — nothing to seed.")

	return created
