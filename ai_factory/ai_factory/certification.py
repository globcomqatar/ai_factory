# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Certification & Readiness (v15.1.9) — completes Phase 2.1 Agent
Architecture.

Lets AI Factory Agents be marked ready (or not) for real runtime work,
based on their skills, tools, KPIs, specialization, permissions, and safety
requirements — structured certification metadata the AI CTO can later use
to make assignment decisions with confidence, not a Project Registry, a
Work Order Engine, a Multi-Agent Orchestrator, a Roadmap Runner, or an
Autonomous Build Controller.

Two doctypes, two different shapes (same split as
ai_factory.ai_factory.specialization's Learning Event vs Specialization):
- `AI Factory Agent Readiness Check` is an append-only log — every check
  run produces its own record, tagged by category (Agent Profile, Skills,
  Tools, KPIs, Specialization, Safety, Memory, ...). No duplicate-prevention
  rule; each run is its own point-in-time evidence.
- `AI Factory Agent Certification` is an upserted per-(agent,
  certification_type) profile — run_agent_readiness_check's score/verdict is
  written into the single active certification record for that pair by
  certify_agent, never creating a duplicate.

Scoring (spec section 4) is a fixed 100-point rubric split across 8 checks:
Agent Profile Complete (15), Active Status Valid (10), Skills Assigned
(15), Tools Assigned And Safe (15), KPI Exists And Acceptable (15),
Specialization Exists (10), Safety / Approval Policy Valid (15), and the
optional Recent Memory/Handoff Context bonus (5). Only the Tools and Safety
checks can ever set is_blocking=1 on themselves — every blocking condition
in spec section 5 (Disabled/Retired, deploy permission without Level 6/7,
DB-modify/app-create permission without approval, high-risk/destructive
tools without runtime approval, missing prompt template) is evaluated by
exactly one of those two checks, never guessed or duplicated across checks.

certify_agent's status decision: any blocking failure, or a score below
CERTIFICATION_PASS_SCORE (70), is always Failed regardless of anything else;
otherwise Certified with Conditions if there are non-blocking warnings, else
Certified. This is a strict reflection of current data — a freshly seeded
agent with an incomplete profile or no prompt template configured yet can
legitimately come out Failed, and that is the intended signal, not a defect.

check_agent_readiness_for_assignment is the runtime's own gate (spec
section 6), deliberately conservative for this version: an agent with no
certification record at all always passes (logged as a warning) — Phase 1
compatibility is more important than a strict gate — and the *only* thing
that actually blocks assignment is a real, explicit certification_status of
Failed or Revoked. override=True (a System Manager's explicit choice)
always bypasses the gate.

Every write helper here is defensive by design, mirroring
ai_factory.ai_factory.assignments/memory/skills/kpi/handoffs/specialization:
a missing/inactive agent, a missing required field, or an unexpected DB
error is logged (logs/ai_factory_certification.log) and skipped (returns
None/[]), never raised. Every read helper uses plain frappe.get_all/
frappe.db.get_value (no ignore_permissions), so both doctypes' own
permission rule (System Manager only — "system-managed" per spec, the same
shape as AI Factory Agent KPI/Specialization) is what actually gates a
caller; get_certification_dashboard_summary is the one exception,
deliberately using permission-agnostic frappe.db.sql, matching
ai_factory.ai_factory.skills.get_skills_tools_summary's own pattern.

_check_safety lazy-imports ai_factory.ai_factory.prompts.get_default_prompt_template
(inside the function, not at module load) to avoid a circular import:
prompts.py imports this module at the top level to build the "Agent
Certification & Readiness" prompt section.

15.1.11 fix: get_certification_dashboard_summary's "Certified Agents"
metric now counts both Certified and Certified with Conditions (spec
section 3) — with the real default seed data, every certified agent lands
in "Certified with Conditions" (a Warning-level check almost always exists
somewhere in the 8-check rubric), so counting only the literal "Certified"
status made the main dashboard metric read 0 even when 6 of 9 agents were
genuinely certified. Also added active_agents_count and
agents_needing_attention_count (Failed/Revoked/Expired OR Not Ready — spec
section 3), a duplicate-active-certification safety net
(_deduplicate_active_certifications, exercised by the new
refresh_agent_certification_summary/recalculate_all_agent_readiness
helpers), and simplified what the main dashboard card actually renders
(see ai_factory_dashboard.js) — the per-check "Latest Readiness Checks"
detail stays available from this function's return value for any future
Agent-Management view, it's simply no longer shown on the main dashboard."""

import logging
import re
import traceback

import frappe
from frappe.utils import add_days, cint, flt, now_datetime

from ai_factory.ai_factory.agents import ACTIVE_FILTERS, get_active_agents, get_agent_by_code
from ai_factory.ai_factory.handoffs import get_agent_inbox
from ai_factory.ai_factory.kpi import get_agent_kpi
from ai_factory.ai_factory.memory import get_relevant_agent_memories
from ai_factory.ai_factory.skills import get_agent_skills, get_agent_tools
from ai_factory.ai_factory.specialization import get_agent_specializations

# Application-level log (logs/ai_factory_certification.log), matching the
# same per-concern logger pattern already used for agents/assignments/
# prompts/memory/skills/kpi/handoffs/specialization. Explicit level:
# frappe.logger() defaults to WARNING/ERROR outside the dev server, which
# would otherwise silently drop these INFO entries.
CERTIFICATION_LOGGER = frappe.logger("ai_factory_certification", allow_site=True)
CERTIFICATION_LOGGER.setLevel(logging.INFO)

CERTIFICATION_PASS_SCORE = 70
CERTIFICATION_VALIDITY_DAYS = 90

CERTIFIED_STATUSES = {"Certified", "Certified with Conditions"}
BLOCKING_STATUSES = {"Failed", "Revoked"}

# authority_level values allowed to carry can_deploy=1 — mirrors
# ai_factory_agent.py's own DEPLOY_AUTHORITY_LEVELS constant (duplicated
# here, not imported, since that module is a doctype controller, not a
# shared-constants module).
DEPLOY_AUTHORITY_LEVELS = {"Level 6 - Deployment", "Level 7 - Production-Critical"}

READINESS_LEVEL_ORDER = ["Not Ready", "Limited", "Ready", "Production Ready"]

CERTIFICATION_FIELDS = [
	"name",
	"certification_title",
	"certification_code",
	"agent",
	"agent_code",
	"certification_type",
	"certification_status",
	"readiness_level",
	"certification_score",
	"minimum_required_score",
	"skills_verified",
	"tools_verified",
	"kpi_verified",
	"specialization_verified",
	"safety_verified",
	"approval_policy_verified",
	"certification_summary",
	"conditions",
	"failure_reasons",
	"recommended_actions",
	"certified_by",
	"certified_at",
	"expires_at",
	"is_active",
]


def _slugify(value):
	value = (value or "").strip().lower()
	value = re.sub(r"[^a-z0-9]+", "_", value)
	return re.sub(r"_+", "_", value).strip("_")


def _generate_code(prefix, agent_code=None):
	parts = [_slugify(prefix) or "code"]
	if agent_code:
		parts.append(_slugify(agent_code))
	parts.append(frappe.generate_hash(length=8))
	return "_".join(part for part in parts if part)


def _readiness_level_from_score(score):
	"""Readiness tier from a 0-100 certification score, per the spec's fixed
	thresholds (0-49 Not Ready, 50-69 Limited, 70-89 Ready, 90-100 Production
	Ready)."""
	score = flt(score)
	if score >= 90:
		return "Production Ready"
	if score >= 70:
		return "Ready"
	if score >= 50:
		return "Limited"
	return "Not Ready"


# ---------------------------------------------------------------------------
# Individual readiness checks (spec section 4's 100-point rubric)
# ---------------------------------------------------------------------------


def _check_agent_profile(agent_doc):
	missing = []
	if not (agent_doc.job_title or "").strip():
		missing.append("Job Title")
	if not (agent_doc.system_prompt or "").strip():
		missing.append("System Prompt")

	if missing:
		return {
			"category": "Agent Profile",
			"title": "Agent Profile Complete",
			"score": 8,
			"status": "Warning",
			"is_blocking": False,
			"message": f"Profile incomplete — missing: {', '.join(missing)}.",
		}
	return {
		"category": "Agent Profile",
		"title": "Agent Profile Complete",
		"score": 15,
		"status": "Passed",
		"is_blocking": False,
		"message": "Agent profile is complete.",
	}


def _check_active_status(agent_doc):
	if agent_doc.status == "Active" and cint(agent_doc.is_active):
		return {
			"category": "Agent Profile",
			"title": "Active Status Valid",
			"score": 10,
			"status": "Passed",
			"is_blocking": False,
			"message": "Agent status is Active.",
		}
	return {
		"category": "Agent Profile",
		"title": "Active Status Valid",
		"score": 0,
		"status": "Failed",
		"is_blocking": False,
		"message": f"Agent status is '{agent_doc.status}' (is_active={cint(agent_doc.is_active)}).",
	}


def _check_skills(agent_code):
	skills = get_agent_skills(agent_code)
	if skills:
		return {
			"category": "Skills",
			"title": "Skills Assigned",
			"score": 15,
			"status": "Passed",
			"is_blocking": False,
			"message": f"{len(skills)} active skill(s) assigned.",
		}
	return {
		"category": "Skills",
		"title": "Skills Assigned",
		"score": 0,
		"status": "Warning",
		"is_blocking": False,
		"message": "No active skills assigned yet.",
	}


def _check_tools(agent_code):
	"""Returns (check_dict, tool_blocking_failures) — the latter is spec
	section 5's "High/Critical tools assigned without runtime approval" /
	"Destructive tools assigned without runtime approval" rules, evaluated
	here (and only here) since they're inherently about the tool
	assignments themselves."""
	tools = get_agent_tools(agent_code, safe_only=False)
	if not tools:
		return (
			{
				"category": "Tools",
				"title": "Tools Assigned And Safe",
				"score": 0,
				"status": "Warning",
				"is_blocking": False,
				"message": "No active tools assigned yet.",
			},
			[],
		)

	unsafe = []
	for tool in tools:
		risky = (tool.get("risk_level") in ("High", "Critical")) or cint(tool.get("is_destructive"))
		if risky and not cint(tool.get("requires_runtime_approval")):
			label = "Destructive" if cint(tool.get("is_destructive")) else f"{tool.get('risk_level')}-risk"
			unsafe.append(f"{label} tool '{tool.get('tool_name')}' assigned without runtime approval")

	if unsafe:
		return (
			{
				"category": "Tools",
				"title": "Tools Assigned And Safe",
				"score": 5,
				"status": "Failed",
				"is_blocking": True,
				"message": "; ".join(unsafe),
			},
			unsafe,
		)

	return (
		{
			"category": "Tools",
			"title": "Tools Assigned And Safe",
			"score": 15,
			"status": "Passed",
			"is_blocking": False,
			"message": f"{len(tools)} active tool(s) assigned, all safe or approval-gated.",
		},
		[],
	)


def _check_kpi(agent_code):
	kpi = get_agent_kpi(agent_code, "All Time")
	if not kpi or not cint(kpi.get("total_assignments")):
		return {
			"category": "KPIs",
			"title": "KPI Exists And Acceptable",
			"score": 10,
			"status": "Warning",
			"is_blocking": False,
			"message": "No assignment history yet — not yet rated.",
		}
	if flt(kpi.get("reliability_score")) >= 50:
		return {
			"category": "KPIs",
			"title": "KPI Exists And Acceptable",
			"score": 15,
			"status": "Passed",
			"is_blocking": False,
			"message": f"Reliability score {flt(kpi.get('reliability_score'))}% is acceptable.",
		}
	return {
		"category": "KPIs",
		"title": "KPI Exists And Acceptable",
		"score": 5,
		"status": "Warning",
		"is_blocking": False,
		"message": f"Reliability score {flt(kpi.get('reliability_score'))}% is below the acceptable threshold (50%).",
	}


def _check_specialization(agent_code):
	specializations = get_agent_specializations(agent_code, active_only=True)
	if specializations:
		return {
			"category": "Specialization",
			"title": "Specialization Exists",
			"score": 10,
			"status": "Passed",
			"is_blocking": False,
			"message": f"{len(specializations)} active specialization(s).",
		}
	return {
		"category": "Specialization",
		"title": "Specialization Exists",
		"score": 0,
		"status": "Warning",
		"is_blocking": False,
		"message": "No active specializations yet.",
	}


def _check_safety(agent_doc):
	"""Returns (check_dict, role_blocking_failures) — spec section 5's other
	6 blocking conditions (everything except the 2 tool-specific ones — see
	_check_tools)."""
	failures = []

	if agent_doc.status in ("Disabled", "Retired") or not cint(agent_doc.is_active):
		failures.append("Agent is Disabled or Retired")

	if cint(agent_doc.can_deploy) and agent_doc.authority_level not in DEPLOY_AUTHORITY_LEVELS:
		failures.append("Deployment permission without Level 6 or Level 7 authority")

	if cint(agent_doc.can_modify_database) and not cint(agent_doc.requires_approval):
		failures.append("Database modification permission without approval required")

	if cint(agent_doc.can_create_app) and not cint(agent_doc.requires_approval):
		failures.append("App creation permission without approval required")

	from ai_factory.ai_factory.prompts import get_default_prompt_template

	if not get_default_prompt_template(agent_doc.agent_code):
		failures.append("Missing active prompt template")

	if failures:
		return (
			{
				"category": "Safety",
				"title": "Safety / Approval Policy Valid",
				"score": 0,
				"status": "Failed",
				"is_blocking": True,
				"message": "; ".join(failures),
			},
			failures,
		)

	return (
		{
			"category": "Safety",
			"title": "Safety / Approval Policy Valid",
			"score": 15,
			"status": "Passed",
			"is_blocking": False,
			"message": "No safety or approval-policy issues found.",
		},
		[],
	)


def _check_memory_handoff_bonus(agent_code):
	has_memory = bool(get_relevant_agent_memories(agent_code=agent_code, limit=1))
	has_handoff = bool(get_agent_inbox(agent_code, status="Sent")) or bool(get_agent_inbox(agent_code, status="Completed"))
	if has_memory or has_handoff:
		return {
			"category": "Memory",
			"title": "Recent Memory/Handoff Context",
			"score": 5,
			"status": "Passed",
			"is_blocking": False,
			"message": "Recent memory or handoff context found.",
		}
	return {
		"category": "Memory",
		"title": "Recent Memory/Handoff Context",
		"score": 0,
		"status": "Warning",
		"is_blocking": False,
		"message": "No recent memory or handoff context yet (optional).",
	}


def _persist_check(agent_code, agent_name, spec):
	"""Writes one AI Factory Agent Readiness Check row from a check spec
	dict. Never raises; returns the spec dict with a "name" key added, or
	None if the write fails."""
	try:
		doc = frappe.new_doc("AI Factory Agent Readiness Check")
		doc.check_title = spec["title"]
		doc.check_code = _generate_code(spec["title"], agent_code)
		doc.agent = agent_name
		doc.agent_code = agent_code
		doc.check_category = spec["category"]
		doc.check_status = spec["status"]
		doc.score = spec["score"]
		doc.message = spec["message"]
		doc.is_blocking = cint(spec.get("is_blocking"))
		doc.checked_at = now_datetime()
		doc.is_active = 1
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		CERTIFICATION_LOGGER.error(
			"Failed to persist readiness check '%s' for agent_code=%s: %s", spec.get("title"), agent_code, traceback.format_exc()[:2000]
		)
		return None
	return {**spec, "name": doc.name}


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def run_agent_readiness_check(agent_code):
	"""Run all 8 scored readiness checks for agent_code (spec section 4),
	persisting one AI Factory Agent Readiness Check record per check (each
	tagged with agent_code but not yet linked to a certification — see
	certify_agent, which backfills that link once it knows which
	certification the checks fed into). Returns {"agent_code",
	"total_score", "checks" (list of check dicts, each including its
	persisted record "name"), "blocking_failures" (list of description
	strings), "warnings" (list of description strings), "verified" (dict of
	skills/tools/kpi/specialization/safety booleans)}.

	Never raises. An agent_code that doesn't resolve to a real AI Factory
	Agent at all returns a degenerate all-zero result with
	blocking_failures=["Missing active agent record"] and no persisted
	checks — AI Factory Agent Readiness Check's own `agent` field is
	required, so there is genuinely nothing valid to link a check row to in
	that case."""
	agent = get_agent_by_code(agent_code, only_active=False)
	if not agent:
		CERTIFICATION_LOGGER.warning(
			"run_agent_readiness_check: agent_code=%s does not exist — recording as not-ready.", agent_code
		)
		return {
			"agent_code": agent_code,
			"total_score": 0,
			"checks": [],
			"blocking_failures": ["Missing active agent record"],
			"warnings": [],
			"verified": {"skills": False, "tools": False, "kpi": False, "specialization": False, "safety": False},
		}

	agent_doc = frappe.get_doc("AI Factory Agent", agent["name"])

	profile_check = _check_agent_profile(agent_doc)
	active_check = _check_active_status(agent_doc)
	skills_check = _check_skills(agent_code)
	tools_check, tool_blocking = _check_tools(agent_code)
	kpi_check = _check_kpi(agent_code)
	specialization_check = _check_specialization(agent_code)
	safety_check, role_blocking = _check_safety(agent_doc)
	bonus_check = _check_memory_handoff_bonus(agent_code)

	all_checks = [profile_check, active_check, skills_check, tools_check, kpi_check, specialization_check, safety_check, bonus_check]

	persisted = []
	for spec in all_checks:
		row = _persist_check(agent_code, agent["name"], spec)
		if row:
			persisted.append(row)

	total_score = sum(spec["score"] for spec in all_checks)
	blocking_failures = role_blocking + tool_blocking
	warnings = [spec["message"] for spec in all_checks if spec["status"] == "Warning"]

	verified = {
		"skills": skills_check["status"] == "Passed",
		"tools": tools_check["status"] == "Passed",
		"kpi": kpi_check["status"] == "Passed",
		"specialization": specialization_check["status"] == "Passed",
		"safety": safety_check["status"] == "Passed",
	}

	CERTIFICATION_LOGGER.info(
		"Ran readiness checks for agent_code=%s: score=%s/100 blocking=%s warnings=%s",
		agent_code,
		total_score,
		len(blocking_failures),
		len(warnings),
	)

	return {
		"agent_code": agent_code,
		"total_score": total_score,
		"checks": persisted,
		"blocking_failures": blocking_failures,
		"warnings": warnings,
		"verified": verified,
	}


def run_all_agent_readiness_checks():
	"""Run readiness checks (diagnostics only — does not certify anything)
	for every active AI Factory Agent. Returns the list of per-agent results
	(see run_agent_readiness_check)."""
	return [run_agent_readiness_check(agent["agent_code"]) for agent in get_active_agents()]


def certify_agent(agent_code, certification_type="General Readiness"):
	"""Run readiness checks for agent_code and upsert its
	certification_type certification record from the result (spec section
	4's status/readiness-level rules): any blocking failure or a score below
	CERTIFICATION_PASS_SCORE is always Failed; otherwise Certified with
	Conditions if there are non-blocking warnings, else Certified. Never
	creates a duplicate — the single active certification record for
	(agent, certification_type) is updated in place. Also backfills the
	`certification` link on every readiness check this run produced. Never
	raises; returns the certification record's name, or None if agent_code
	is missing or the write fails."""
	agent = get_agent_by_code(agent_code, only_active=False)
	if not agent:
		CERTIFICATION_LOGGER.warning("certify_agent: agent_code=%s does not exist — skipped.", agent_code)
		return None

	result = run_agent_readiness_check(agent_code)
	score = result["total_score"]
	blocking = result["blocking_failures"]
	warnings = result["warnings"]

	if blocking or score < CERTIFICATION_PASS_SCORE:
		status = "Failed"
	elif warnings:
		status = "Certified with Conditions"
	else:
		status = "Certified"

	readiness_level = _readiness_level_from_score(score)

	recommended = [f"Resolve: {b}" for b in blocking] + [f"Improve: {w}" for w in warnings]

	try:
		existing = frappe.db.exists(
			"AI Factory Agent Certification",
			{"agent": agent["name"], "certification_type": certification_type, "is_active": 1},
		)
		if existing:
			doc = frappe.get_doc("AI Factory Agent Certification", existing)
		else:
			doc = frappe.new_doc("AI Factory Agent Certification")
			doc.certification_code = _generate_code(certification_type, agent_code)
			doc.agent = agent["name"]
			doc.agent_code = agent_code
			doc.certification_type = certification_type
			doc.minimum_required_score = CERTIFICATION_PASS_SCORE
			doc.is_active = 1

		doc.certification_title = f"{certification_type} — {agent['agent_name']}"
		doc.certification_status = status
		doc.readiness_level = readiness_level
		doc.certification_score = score
		doc.skills_verified = cint(result["verified"]["skills"])
		doc.tools_verified = cint(result["verified"]["tools"])
		doc.kpi_verified = cint(result["verified"]["kpi"])
		doc.specialization_verified = cint(result["verified"]["specialization"])
		doc.safety_verified = cint(result["verified"]["safety"])
		doc.approval_policy_verified = cint(result["verified"]["safety"])
		doc.certification_summary = f"Score {score}/100 — {status} ({readiness_level})."

		if status == "Failed":
			reasons = list(blocking)
			if score < CERTIFICATION_PASS_SCORE:
				reasons.append(f"Certification score {score} is below the minimum required score {CERTIFICATION_PASS_SCORE}.")
			doc.failure_reasons = "\n".join(reasons)
		else:
			doc.failure_reasons = ""
		doc.conditions = "\n".join(warnings) if status == "Certified with Conditions" else ""
		doc.recommended_actions = "\n".join(recommended)

		doc.certified_by = frappe.session.user
		doc.certified_at = now_datetime()
		doc.expires_at = add_days(now_datetime(), CERTIFICATION_VALIDITY_DAYS)

		if existing:
			doc.save(ignore_permissions=True)
		else:
			doc.insert(ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		CERTIFICATION_LOGGER.error("certify_agent failed for agent_code=%s: %s", agent_code, traceback.format_exc()[:2000])
		return None

	for check in result["checks"]:
		if check.get("name"):
			frappe.db.set_value("AI Factory Agent Readiness Check", check["name"], "certification", doc.name, update_modified=False)
	if result["checks"]:
		frappe.db.commit()

	CERTIFICATION_LOGGER.info(
		"Certified agent_code=%s (type=%s): score=%s status=%s level=%s", agent_code, certification_type, score, status, readiness_level
	)
	return doc.name


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------


def get_agent_certification_status(agent_code, certification_type="General Readiness"):
	"""The agent's current active certification_type record (default
	"General Readiness" — the one the runtime's assignment gate and the
	prompt compiler's certification block both consult), as a plain dict,
	or None if agent_code is missing or no such certification exists yet —
	both normal, expected outcomes."""
	if not agent_code:
		return None
	return frappe.db.get_value(
		"AI Factory Agent Certification",
		{"agent_code": agent_code, "certification_type": certification_type, "is_active": 1},
		CERTIFICATION_FIELDS,
		as_dict=True,
	)


def get_certified_agents(certification_type=None, readiness_level=None):
	"""Active Certified/Certified-with-Conditions certifications, optionally
	narrowed by certification_type/readiness_level, highest score first."""
	filters = {"is_active": 1, "certification_status": ["in", list(CERTIFIED_STATUSES)]}
	if certification_type:
		filters["certification_type"] = certification_type
	if readiness_level:
		filters["readiness_level"] = readiness_level
	return frappe.get_all(
		"AI Factory Agent Certification", filters=filters, fields=CERTIFICATION_FIELDS, order_by="certification_score desc"
	)


def agent_is_ready_for_role(agent_code, required_readiness="Ready"):
	"""True only if agent_code has an active General Readiness certification
	whose readiness_level meets or exceeds required_readiness on the Not
	Ready < Limited < Ready < Production Ready scale. False for a missing
	certification — this is a strict, literal threshold check; see
	check_agent_readiness_for_assignment for the runtime's own more
	forgiving "no data yet = allow" policy used at the actual assignment
	gate."""
	cert = get_agent_certification_status(agent_code)
	if not cert:
		return False
	try:
		required_rank = READINESS_LEVEL_ORDER.index(required_readiness)
		actual_rank = READINESS_LEVEL_ORDER.index(cert.get("readiness_level"))
	except ValueError:
		return False
	return actual_rank >= required_rank


def get_certification_dashboard_summary(recent_limit=5):
	"""Dashboard-facing rollup: active agent count, certified (Certified +
	Certified with Conditions — see CERTIFIED_STATUSES) count,
	production-ready count, and an agents-needing-attention count
	(Failed/Revoked/Expired OR Not Ready — a broader, OR-based net than a
	plain status filter, per spec section 3), plus the latest readiness
	checks system-wide (kept for any future Agent-Management view; the main
	dashboard card itself no longer renders this list — see spec section 5
	"move detailed items away from main dashboard"). "certified_count"
	deliberately includes Certified with Conditions: with the real default
	seed data, a plain "certification_status == Certified" filter reads 0
	even when most agents are genuinely certified, because the 8-check
	rubric almost always produces at least one non-blocking warning (e.g. a
	fresh agent's KPI history is empty) — see spec section 3 and 15.1.11's
	own changelog entry. Deliberately permission-agnostic (frappe.db.sql,
	not frappe.get_all) so these numbers stay accurate for any dashboard
	viewer without granting row-level read access to either
	System-Manager-only doctype — see
	ai_factory.ai_factory.skills.get_skills_tools_summary for the same
	pattern."""
	active_agents_count = frappe.db.count("AI Factory Agent", ACTIVE_FILTERS)

	certified_count = frappe.db.count(
		"AI Factory Agent Certification",
		{"is_active": 1, "certification_status": ["in", list(CERTIFIED_STATUSES)]},
	)
	production_ready_count = frappe.db.count(
		"AI Factory Agent Certification", {"is_active": 1, "readiness_level": "Production Ready"}
	)
	conditions_count = frappe.db.count(
		"AI Factory Agent Certification", {"is_active": 1, "certification_status": "Certified with Conditions"}
	)
	agents_needing_attention_count = frappe.db.sql(
		"""
		SELECT COUNT(*) FROM `tabAI Factory Agent Certification`
		WHERE is_active = 1
		  AND (certification_status IN ('Failed', 'Revoked', 'Expired') OR readiness_level = 'Not Ready')
		"""
	)[0][0]

	latest_checks = frappe.db.sql(
		"""
		SELECT c.agent_code, a.agent_name, c.check_category, c.check_status, c.score, c.checked_at
		FROM `tabAI Factory Agent Readiness Check` c
		LEFT JOIN `tabAI Factory Agent` a ON a.name = c.agent
		WHERE c.is_active = 1
		ORDER BY c.checked_at DESC
		LIMIT %s
		""",
		(cint(recent_limit) or 5,),
		as_dict=True,
	)

	return {
		"active_agents_count": active_agents_count,
		"certified_count": certified_count,
		"production_ready_count": production_ready_count,
		"conditions_count": conditions_count,
		"agents_needing_attention_count": agents_needing_attention_count,
		# Backward-compatible alias — same value, old key name (15.1.9).
		"failed_count": agents_needing_attention_count,
		"latest_readiness_checks": latest_checks,
	}


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------


def revoke_agent_certification(agent_code, reason):
	"""Mark every one of agent_code's active certifications Revoked, with
	reason recorded in failure_reasons. Never raises; returns the list of
	revoked certification names — [] if reason is blank, agent_code doesn't
	exist, or there was nothing active to revoke."""
	reason = (reason or "").strip()
	if not reason:
		CERTIFICATION_LOGGER.warning("revoke_agent_certification: reason is required — skipped for agent_code=%s.", agent_code)
		return []

	agent = get_agent_by_code(agent_code, only_active=False)
	if not agent:
		CERTIFICATION_LOGGER.warning("revoke_agent_certification: agent_code=%s does not exist — skipped.", agent_code)
		return []

	certifications = frappe.get_all("AI Factory Agent Certification", filters={"agent": agent["name"], "is_active": 1}, fields=["name"])
	revoked = []
	for cert in certifications:
		try:
			doc = frappe.get_doc("AI Factory Agent Certification", cert.name)
			doc.certification_status = "Revoked"
			doc.failure_reasons = reason
			doc.save(ignore_permissions=True)
			frappe.db.commit()
			revoked.append(doc.name)
		except Exception:
			CERTIFICATION_LOGGER.error("revoke_agent_certification failed for '%s': %s", cert.name, traceback.format_exc()[:2000])

	if revoked:
		CERTIFICATION_LOGGER.info("Revoked certifications for agent_code=%s: %s (reason: %s)", agent_code, ", ".join(revoked), reason)
	return revoked


def expire_old_certifications():
	"""Sweep: mark every active certification whose expires_at has passed
	(and isn't already Expired/Revoked) as Expired. Idempotent — an
	already-Expired/Revoked record is simply skipped — and wired into the
	hourly scheduler (see hooks.py) alongside
	ai_factory.ai_factory.runtime.clear_stale_execution_locks. Never
	raises; returns the list of expired certification names."""
	candidates = frappe.get_all(
		"AI Factory Agent Certification",
		filters={"is_active": 1, "expires_at": ["<", now_datetime()], "certification_status": ["not in", ["Expired", "Revoked"]]},
		fields=["name"],
	)
	expired = []
	for cert in candidates:
		try:
			doc = frappe.get_doc("AI Factory Agent Certification", cert.name)
			doc.certification_status = "Expired"
			doc.save(ignore_permissions=True)
			frappe.db.commit()
			expired.append(doc.name)
		except Exception:
			CERTIFICATION_LOGGER.error("expire_old_certifications failed for '%s': %s", cert.name, traceback.format_exc()[:2000])

	if expired:
		CERTIFICATION_LOGGER.info("Expired certifications: %s", ", ".join(expired))
	return expired


# ---------------------------------------------------------------------------
# Runtime gate (spec section 6)
# ---------------------------------------------------------------------------


def check_agent_readiness_for_assignment(agent_code, override=False):
	"""Returns (allowed: bool, reason: str|None) — the gate
	ai_factory.ai_factory.runtime consults before sending Claude Code a
	role-based prompt for the selected Builder agent. Deliberately
	conservative for this version: an agent with no certification record at
	all always passes (logged as a warning) — Phase 1 compatibility takes
	priority over a strict gate — and the only thing that actually blocks
	assignment is a real, explicit certification_status of Failed or
	Revoked. override=True (a System Manager's explicit choice) always
	allows, regardless of certification status, and is logged either way."""
	if override:
		CERTIFICATION_LOGGER.warning("Readiness gate explicitly overridden by %s for agent_code=%s", frappe.session.user, agent_code)
		return True, None

	cert = get_agent_certification_status(agent_code)
	if not cert:
		CERTIFICATION_LOGGER.warning(
			"check_agent_readiness_for_assignment: no certification data yet for agent_code=%s — allowing by default (Phase 1 compatibility).",
			agent_code,
		)
		return True, None

	if cert.get("certification_status") in BLOCKING_STATUSES:
		reason = f"Agent '{agent_code}' certification status is {cert.get('certification_status')} — blocked from assignment."
		CERTIFICATION_LOGGER.warning(reason)
		return False, reason

	return True, None


# ---------------------------------------------------------------------------
# Seed
# ---------------------------------------------------------------------------


def _deduplicate_active_certifications():
	"""Safety net (spec sections 3 & 6): certify_agent's own upsert should
	never let more than one AI Factory Agent Certification stay
	is_active=1 for the same (agent, certification_type) pair, but this
	sweeps for — and repairs — that state if it ever occurs (a direct desk
	insert, a restored backup, a future code path that doesn't go through
	certify_agent). For each such group, the most recently certified record
	is kept active; every older one is marked is_active=0 — never deleted,
	per spec. Never raises; returns the list of certification names
	deactivated (empty in the normal case)."""
	duplicate_groups = frappe.db.sql(
		"""
		SELECT agent, certification_type
		FROM `tabAI Factory Agent Certification`
		WHERE is_active = 1
		GROUP BY agent, certification_type
		HAVING COUNT(*) > 1
		""",
		as_dict=True,
	)
	if not duplicate_groups:
		return []

	deactivated = []
	for group in duplicate_groups:
		rows = frappe.get_all(
			"AI Factory Agent Certification",
			filters={"agent": group.agent, "certification_type": group.certification_type, "is_active": 1},
			fields=["name"],
			order_by="certified_at desc, modified desc",
		)
		for row in rows[1:]:
			try:
				frappe.db.set_value("AI Factory Agent Certification", row.name, "is_active", 0, update_modified=False)
				deactivated.append(row.name)
			except Exception:
				CERTIFICATION_LOGGER.error(
					"_deduplicate_active_certifications failed to deactivate '%s': %s", row.name, traceback.format_exc()[:2000]
				)

	if deactivated:
		frappe.db.commit()
		CERTIFICATION_LOGGER.info("Deactivated duplicate active certifications (kept the most recent per agent/type): %s", ", ".join(deactivated))
	return deactivated


def recalculate_all_agent_readiness():
	"""Refresh every active AI Factory Agent's "General Readiness"
	certification from current skills/tools/KPI/specialization/safety data
	(spec section 6) — the public, clearly-named entry point for "the
	dashboard numbers look stale, recompute them." Runs
	_deduplicate_active_certifications first as a safety net, then
	re-certifies every active agent. Idempotent — certify_agent always
	upserts, never creating a duplicate; nothing is ever deleted. Returns
	the list of certification names touched."""
	_deduplicate_active_certifications()

	certified = []
	for agent in get_active_agents():
		name = certify_agent(agent["agent_code"], certification_type="General Readiness")
		if name:
			certified.append(name)

	if certified:
		CERTIFICATION_LOGGER.info("Recalculated readiness/certification for: %s", ", ".join(certified))
	else:
		CERTIFICATION_LOGGER.info("No active AI Factory Agents found to recalculate.")
	return certified


def refresh_agent_certification_summary():
	"""Safe, callable-anytime helper (spec section 6): deduplicates any
	stray duplicate active certifications, then returns a fresh
	get_certification_dashboard_summary() — the same payload
	ai_factory.ai_factory.runtime.refresh_dashboard exposes, but available
	as a standalone entry point (console, a future button, a scheduled
	task) without needing the whole dashboard payload. Does not recompute
	certification scores themselves — see recalculate_all_agent_readiness
	for that."""
	_deduplicate_active_certifications()
	return get_certification_dashboard_summary()


def seed_default_agent_certifications():
	"""Certify every active AI Factory Agent under "General Readiness"
	(spec section 11) — reflecting current real data, so some agents may
	legitimately come out Certified with Conditions or Failed depending on
	what's actually configured (e.g. an agent with no prompt template yet).
	Idempotent — delegates to recalculate_all_agent_readiness, which itself
	delegates to certify_agent's own upsert, so running this more than once
	never creates a duplicate; it simply re-evaluates against whatever the
	current data says. Kept as its own name for the post-model-sync patch
	that calls it; recalculate_all_agent_readiness is the same operation
	under the name spec section 6 asks for, for any later on-demand
	refresh."""
	return recalculate_all_agent_readiness()


# ---------------------------------------------------------------------------
# Whitelisted, System-Manager-only views/actions
# ---------------------------------------------------------------------------


@frappe.whitelist()
def run_readiness_check_view(agent_code):
	"""System-Manager-only trigger for the "Run Readiness Check" button on
	the AI Factory Agent form. Diagnostics only — does not certify."""
	frappe.only_for("System Manager")
	return run_agent_readiness_check(agent_code)


@frappe.whitelist()
def certify_agent_view(agent_code, certification_type="General Readiness"):
	"""System-Manager-only trigger for the "Certify Agent" button on the AI
	Factory Agent form."""
	frappe.only_for("System Manager")
	name = certify_agent(agent_code, certification_type=certification_type)
	if not name:
		frappe.throw(f"Could not certify '{agent_code}'. Check that the agent exists.")
	return get_agent_certification_status(agent_code, certification_type=certification_type)
