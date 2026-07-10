# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""AI CTO Planning Engine Foundation (v15.2.1 / Phase 2.2).

Reads the roadmap, identifies the next eligible build, checks its
dependencies, selects agents (preferring certified/ready ones), and
generates a structured AI Factory CTO Plan record. This module never
executes Claude Code, never starts runtime execution, and never writes
anything outside AI Factory CTO Plan — it prepares the plan only. The
Autonomous Build Controller that will actually act on an Approved plan is
15.2.2, not this build.

Plan generation is idempotent per roadmap_build: if an active (non-
Superseded/Rejected) plan already exists for a build, generate_* returns
it unchanged rather than creating a duplicate — the same "create once,
never silently re-create" convention as ai_factory.ai_factory.roadmap's
seeding helpers.

All mutation helpers (generate/approve/reject/supersede) are System
Manager only. Read helpers (get_latest_cto_plan, check_build_dependencies,
select_agents_for_roadmap_build) are usable by any user with the
DocType's own `All`-role read access — they never write anything."""

import logging
import re
import traceback

import frappe
from frappe.utils import cint, now_datetime

from ai_factory.ai_factory.agents import get_agent_by_code
from ai_factory.ai_factory.assignments import FRONTEND_UI_KEYWORDS, REPORT_DASHBOARD_KEYWORDS, _text_matches_keywords
from ai_factory.ai_factory.certification import BLOCKING_STATUSES, CERTIFIED_STATUSES, get_agent_certification_status
from ai_factory.ai_factory.kpi import get_agent_kpi
from ai_factory.ai_factory.roadmap import _audit, _resolve_roadmap, _unmet_dependencies, get_next_roadmap_build
from ai_factory.ai_factory.workspace_sync import detect_workspace_impact_from_text
from ai_factory.utils.db_retry import run_with_deadlock_retry

CTO_PLANNING_LOGGER = frappe.logger("ai_factory_cto_planning", allow_site=True)
CTO_PLANNING_LOGGER.setLevel(logging.INFO)

PLAN_FIELDS = [
	"name",
	"plan_title",
	"plan_code",
	"roadmap",
	"roadmap_build",
	"build_version",
	"build_title",
	"planning_status",
	"automation_mode",
	"execution_scope",
	"primary_agent",
	"supporting_agents",
	"approval_required",
	"approval_reason",
	"created_from_roadmap",
	"generated_at",
	"approved_by",
	"approved_at",
	"is_active",
]

# Every generated plan currently targets Full Pipeline — roadmap builds
# have no per-build execution-scope hint of their own yet, and Full
# Pipeline is the standing system-wide default (see AI Command Center).
DEFAULT_PLAN_EXECUTION_SCOPE = "Full Pipeline"

# Rank used by _select_best_candidate — lower is better.
_RANK_CERTIFIED = 0
_RANK_UNCERTIFIED_ACTIVE = 1
_RANK_BLOCKED = 2

DIVISION_DEFAULT_AGENT = {
	"Executive Office": "ai_cto_agent",
	"Architecture Division": "solution_architect",
	"Engineering Division": "frappe_backend_engineer",
	"QA Division": "review_test_agent",
	"Operations Division": "deployment_agent",
	"Knowledge Division": "knowledge_engineer",
	"PMO Division": "work_order_manager",
}

# "Include Deployment Agent when build mentions deployment, install,
# migrate, build, release, or runtime operation." Bare "build" is deliberately
# NOT included as its own entry: every roadmap build's own text constantly
# says things like "the next build" or "this roadmap build" — matching bare
# "build" would fire on almost every plan in this app and make the signal
# meaningless. "bench build"/"build command"/"rebuild" still catch the
# software-build-process sense the spec intends.
DEPLOYMENT_KEYWORDS = [
	"deploy",
	"install",
	"migrate",
	"bench build",
	"build command",
	"build process",
	"rebuild",
	"release",
	"runtime operation",
]

PLAN_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


def _p(text):
	return f"<p>{text}</p>"


def _h4(text):
	return f"<h4>{text}</h4>"


def _ul(items):
	return "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>"


_TAG_PATTERN = re.compile(r"<[^>]+>")


def _strip_html(html):
	if not html:
		return ""
	return _TAG_PATTERN.sub("", html).strip()


def _field(obj, name, default=None):
	"""obj may be a Document, frappe._dict, or plain dict — every caller in
	this module needs the same field regardless of which one it got."""
	if isinstance(obj, dict):
		return obj.get(name, default)
	return getattr(obj, name, default)


# ---------------------------------------------------------------------------
# Roadmap Build lookup / coercion
# ---------------------------------------------------------------------------


def _get_roadmap_build_by_version_in_roadmap(build_version, roadmap_name):
	matches = frappe.get_all(
		"AI Factory Roadmap Build",
		filters={"roadmap": roadmap_name, "build_version": build_version, "is_active": 1},
		fields=["name"],
		limit=1,
	)
	return frappe.get_doc("AI Factory Roadmap Build", matches[0].name) if matches else None


def _get_roadmap_build_by_identifier(value):
	"""value may be a Roadmap Build docname, a build_code, or a
	build_version. Returns the full Document, or None."""
	if frappe.db.exists("AI Factory Roadmap Build", value):
		return frappe.get_doc("AI Factory Roadmap Build", value)
	matches = frappe.get_all(
		"AI Factory Roadmap Build", filters={"build_version": value, "is_active": 1}, fields=["name"], limit=1
	)
	return frappe.get_doc("AI Factory Roadmap Build", matches[0].name) if matches else None


def _coerce_roadmap_build(value):
	"""Accepts a Document, dict, or a build identifier string (docname /
	build_code / build_version) and returns something _field() can read.
	Throws a friendly error only for a string that resolves to nothing —
	a Document/dict is trusted as-is (the caller already has it)."""
	if isinstance(value, str):
		build = _get_roadmap_build_by_identifier(value)
		if not build:
			frappe.throw(f"No AI Factory Roadmap Build found for '{value}'.")
		return build
	return value


# ---------------------------------------------------------------------------
# Dependency check
# ---------------------------------------------------------------------------


@frappe.whitelist()
def check_build_dependencies(roadmap_build):
	"""Whether every dependency_versions entry for roadmap_build is
	Completed within the same roadmap. roadmap_build may be a Document,
	dict, or a build identifier string. Returns {"satisfied": bool,
	"missing": [...], "reason": str|None}. Read-only; never writes
	anything."""
	build = _coerce_roadmap_build(roadmap_build)
	roadmap_name = _field(build, "roadmap")
	dependency_versions = _field(build, "dependency_versions")

	completed_versions = set(
		frappe.get_all(
			"AI Factory Roadmap Build",
			filters={"roadmap": roadmap_name, "is_active": 1, "status": "Completed"},
			pluck="build_version",
		)
	)
	missing = _unmet_dependencies(dependency_versions, completed_versions)
	if missing:
		return {"satisfied": False, "missing": missing, "reason": f"Waiting on: {', '.join(missing)}."}
	return {"satisfied": True, "missing": [], "reason": None}


# ---------------------------------------------------------------------------
# Agent selection
# ---------------------------------------------------------------------------


def _agent_selection_rank(agent_code):
	"""Lower is better. None means the agent doesn't exist / isn't active
	at all — never selectable, regardless of rank."""
	if not get_agent_by_code(agent_code):
		return None
	cert = get_agent_certification_status(agent_code)
	if not cert:
		return _RANK_UNCERTIFIED_ACTIVE
	status = cert.get("certification_status")
	if status in CERTIFIED_STATUSES:
		return _RANK_CERTIFIED
	if status in BLOCKING_STATUSES:
		return _RANK_BLOCKED
	return _RANK_UNCERTIFIED_ACTIVE


def _kpi_risk_note(agent_code):
	"""Best-effort KPI signal — 'Use Agent Skills and Specialization if
	available' from the spec is interpreted here via KPI performance_grade
	(the closest available per-agent quality signal in this release; no
	roadmap build currently maps to a specific required skill/specialization
	category, so that finer-grained check is left for a future build).
	Returns None when there's nothing worth flagging."""
	kpi = get_agent_kpi(agent_code)
	if not kpi:
		return None
	grade = kpi.get("performance_grade")
	if grade in ("D", "F"):
		return f"Agent '{agent_code}' has a {grade} performance grade — review before relying on it for this build."
	return None


def _select_best_candidate(candidate_codes):
	"""candidate_codes: ordered list of agent_codes to consider (best-guess
	first, but not necessarily best-ranked first). Returns (agent_code,
	rank, notes) — picks the LOWEST rank across every candidate that exists
	and is active (a certified 3rd choice beats an uncertified 1st choice),
	and only ever returns a Blocked (Failed/Revoked) agent when nothing
	else in the list is selectable at all. Returns (None, None, [note]) if
	no candidate exists/is active."""
	seen = set()
	scored = []
	for code in candidate_codes:
		if not code or code in seen:
			continue
		seen.add(code)
		rank = _agent_selection_rank(code)
		if rank is None:
			continue
		scored.append((rank, code))

	if not scored:
		return None, None, ["No active agent could be found for this role."]

	scored.sort(key=lambda pair: pair[0])
	best_rank, best_code = scored[0]

	notes = []
	if best_rank == _RANK_UNCERTIFIED_ACTIVE:
		notes.append(f"No certified agent available — selected active agent '{best_code}' without certification data.")
	elif best_rank == _RANK_BLOCKED:
		notes.append(f"Only a Failed/Revoked-certification agent ('{best_code}') was available — approval required before use.")

	kpi_note = _kpi_risk_note(best_code)
	if kpi_note:
		notes.append(kpi_note)

	return best_code, best_rank, notes


def _build_search_text(roadmap_build):
	return " ".join(
		filter(
			None,
			[
				_field(roadmap_build, "build_title"),
				_strip_html(_field(roadmap_build, "objective")),
				_strip_html(_field(roadmap_build, "description")),
			],
		)
	).lower()


def _primary_candidate_codes(roadmap_build, text):
	candidates = []

	seed_primary = _field(roadmap_build, "primary_agent")
	if seed_primary:
		candidates.append(seed_primary)

	division = _field(roadmap_build, "default_division")
	if division == "Engineering Division":
		# Sub-role refinement within Engineering, same keyword lists the
		# runtime already uses for live Claude Code agent selection — reused
		# rather than re-invented, so planning and execution never disagree
		# about what counts as "frontend/UI" or "report/dashboard" work.
		if _text_matches_keywords(text, FRONTEND_UI_KEYWORDS):
			candidates.append("frontend_ui_engineer")
		if _text_matches_keywords(text, REPORT_DASHBOARD_KEYWORDS):
			candidates.append("report_dashboard_engineer")
		candidates.append("frappe_backend_engineer")
	elif division in DIVISION_DEFAULT_AGENT:
		candidates.append(DIVISION_DEFAULT_AGENT[division])

	candidates.append("frappe_backend_engineer")  # universal last-resort
	return candidates


def _supporting_candidate_codes(roadmap_build, execution_scope, text):
	seed_supporting = [c.strip() for c in (_field(roadmap_build, "supporting_agents") or "").split(",") if c.strip()]
	codes = list(seed_supporting)

	# "Include Review & Test Agent for every Full Pipeline build."
	if execution_scope == "Full Pipeline" and "review_test_agent" not in codes:
		codes.append("review_test_agent")

	# "Include Knowledge Engineer for audit/knowledge capture if active."
	# Interpreted as: always include it when the agent itself is active —
	# audit/knowledge capture is a general concern of every build, not one
	# tied to specific build text.
	if get_agent_by_code("knowledge_engineer") and "knowledge_engineer" not in codes:
		codes.append("knowledge_engineer")

	if _text_matches_keywords(text, DEPLOYMENT_KEYWORDS) and "deployment_agent" not in codes:
		codes.append("deployment_agent")

	return codes


@frappe.whitelist()
def select_agents_for_roadmap_build(roadmap_build, execution_scope=None):
	"""Select a primary agent + supporting agents for a roadmap build,
	preferring certified/ready agents over uncertified-but-active ones, and
	only ever falling back to a Failed/Revoked-certification agent when
	nothing else is selectable — in which case approval_required is always
	set. roadmap_build may be a Document, dict, or build identifier string.
	Never writes anything; pure selection logic, read-only."""
	build = _coerce_roadmap_build(roadmap_build)
	execution_scope = execution_scope or DEFAULT_PLAN_EXECUTION_SCOPE
	text = _build_search_text(build)

	primary_agent, primary_rank, primary_notes = _select_best_candidate(_primary_candidate_codes(build, text))

	supporting_agents = [
		code
		for code in _supporting_candidate_codes(build, execution_scope, text)
		if code != primary_agent and get_agent_by_code(code)
	]

	approval_required = primary_agent is None or primary_rank == _RANK_BLOCKED
	approval_reason = None
	if primary_agent is None:
		approval_reason = "No active agent is available to assign to this build."
	elif primary_rank == _RANK_BLOCKED:
		approval_reason = f"Primary agent '{primary_agent}' has a Failed/Revoked certification — human approval required."

	return {
		"primary_agent": primary_agent,
		"primary_agent_rank": primary_rank,
		"supporting_agents": supporting_agents,
		"risk_notes": primary_notes,
		"approval_required": approval_required,
		"approval_reason": approval_reason,
	}


# ---------------------------------------------------------------------------
# Development plan composition (pure — no DB reads/writes)
# ---------------------------------------------------------------------------

STOP_CONDITIONS = [
	"Do not invoke Claude Code or any execution pipeline from this plan — planning only.",
	"Do not modify any file outside AI Factory Roadmap/Planning records.",
	"Stop if the build's dependencies are not all Completed.",
	"Stop if the selected primary agent is missing, inactive, or blocked.",
	"Stop and require explicit approval before execution if approval_required is set.",
]


def build_cto_development_plan(roadmap_build, selected_agents, dependency_result, approval_required, approval_reason):
	"""Assemble the structured plan text (HTML) for a roadmap build. Pure
	function — no DB reads/writes, never invokes Claude Code. roadmap_build
	may be a Document or dict; selected_agents is the dict returned by
	select_agents_for_roadmap_build; dependency_result is the dict returned
	by check_build_dependencies. approval_required/approval_reason are the
	SAME final values the caller is about to save onto the plan record —
	passed in rather than recomputed here, so the "Approval Requirement"
	section in the returned text can never disagree with the plan's own
	approval_required field. Returns the 5 Text Editor field values
	generate_cto_plan_for_build then saves onto the plan record."""
	build_version = _field(roadmap_build, "build_version")
	build_title = _field(roadmap_build, "build_title")
	objective = _strip_html(_field(roadmap_build, "objective")) or "Not specified."
	business_value = _strip_html(_field(roadmap_build, "business_value")) or "Not specified."
	description = _strip_html(_field(roadmap_build, "description")) or ""
	acceptance_criteria = _field(roadmap_build, "acceptance_criteria") or _ul(["Not specified."])
	validation_checklist = _field(roadmap_build, "validation_checklist") or _ul(["Not specified."])
	approval_policy = _field(roadmap_build, "approval_policy")

	primary_agent = selected_agents.get("primary_agent")
	supporting_agents = selected_agents.get("supporting_agents") or []

	dependency_status = "All dependencies satisfied." if dependency_result.get("satisfied") else (
		dependency_result.get("reason") or "Dependencies not satisfied."
	)

	technical_scope = _p(description or objective) + _ul(
		[
			f"Primary implementation area: {_field(roadmap_build, 'default_division') or 'Unspecified division'}",
			f"Estimated complexity: {_field(roadmap_build, 'estimated_complexity') or 'Unspecified'}",
			"Expected files/areas affected: determined by the assigned agent at implementation time — "
			"this planning engine does not inspect the codebase.",
		]
	)

	selected_agents_summary = _p(f"Primary Agent: {primary_agent or 'None available'}") + (
		_ul([f"Supporting: {agent}" for agent in supporting_agents]) if supporting_agents else _p("No supporting agents selected.")
	)

	risk_lines = list(selected_agents.get("risk_notes") or [])
	if not dependency_result.get("satisfied"):
		risk_lines.append(dependency_status)
	if approval_policy and approval_policy != "Auto":
		risk_lines.append(f"Approval policy: {approval_policy}.")
	risk_summary = _ul(risk_lines) if risk_lines else _p("No elevated risk identified.")

	stop_conditions = list(STOP_CONDITIONS)
	if approval_required:
		stop_conditions.append(f"Approval required before execution: {approval_reason or 'see risk summary'}.")

	development_plan = "".join(
		[
			_h4("Build"),
			_p(f"{build_version} — {build_title}"),
			_h4("Objective"),
			_p(objective),
			_h4("Business Value"),
			_p(business_value),
			_h4("Technical Scope"),
			technical_scope,
			_h4("Selected Primary Agent"),
			_p(primary_agent or "None available — no active agent could be selected."),
			_h4("Supporting Agents"),
			_ul(supporting_agents) if supporting_agents else _p("None"),
			_h4("Dependency Status"),
			_p(dependency_status),
			_h4("Risk Summary"),
			risk_summary,
			_h4("Approval Requirement"),
			_p(("Required — " + (approval_reason or "see risk summary")) if approval_required else "Not required."),
			_h4("Implementation Strategy"),
			_p(
				"Follow the build's acceptance criteria and validation checklist below using the selected "
				"primary agent's role-based prompt (compiled at execution time, not by this plan). No code "
				"is written and Claude Code is not invoked by generating this plan."
			),
			_h4("Acceptance Criteria"),
			acceptance_criteria,
			_h4("Validation Checklist"),
			validation_checklist,
			_h4("Expected Files/Areas Affected"),
			_p("Determined by the assigned agent at implementation time; this planning engine does not inspect the codebase."),
			_h4("Stop Conditions"),
			_ul(stop_conditions),
		]
	)

	return {
		"development_plan": development_plan,
		"technical_scope": technical_scope,
		"selected_agents_summary": selected_agents_summary,
		"dependencies_summary": _p(dependency_status),
		"risk_summary": risk_summary,
	}


# ---------------------------------------------------------------------------
# Plan lifecycle
# ---------------------------------------------------------------------------


def _next_plan_code(build_code):
	base = f"plan_{build_code[len('build_'):]}" if build_code.startswith("build_") else f"plan_{build_code}"
	if not frappe.db.exists("AI Factory CTO Plan", base):
		return base
	suffix = 2
	while frappe.db.exists("AI Factory CTO Plan", f"{base}_v{suffix}"):
		suffix += 1
	return f"{base}_v{suffix}"


def _get_active_plan_for_build(roadmap_build_name):
	matches = frappe.get_all(
		"AI Factory CTO Plan",
		filters={
			"roadmap_build": roadmap_build_name,
			"is_active": 1,
			"planning_status": ["not in", ("Superseded", "Rejected")],
		},
		fields=["name"],
		order_by="creation desc",
		limit=1,
	)
	return frappe.get_doc("AI Factory CTO Plan", matches[0].name) if matches else None


# 15.4.9 — Workspace Synchronization for New Features (Requirement 1): a
# build's build_impact_type classification, keyword-based and advisory only
# — same "predictive, human/Builder can correct it, never a gate" spirit as
# detect_workspace_impact_from_text. Order matters: checked top to bottom,
# first match wins, most specific/exclusionary terms first (Documentation/
# API Only) so a build that only touches those doesn't get mis-classified
# just because it happens to also mention an existing DocType in passing.
_BUILD_IMPACT_CLASSIFIERS = [
	("Documentation Only", re.compile(r"\b(documentation|readme|changelog only|docs?[\s-]only)\b", re.IGNORECASE)),
	("API Only", re.compile(r"\b(api[\s-]only|rest api|whitelisted method|api endpoint)\b", re.IGNORECASE)),
	("Settings", re.compile(r"\bsettings\b", re.IGNORECASE)),
	("Dashboard", re.compile(r"\bdashboard\b", re.IGNORECASE)),
	("Report", re.compile(r"\breport\b", re.IGNORECASE)),
	("Page", re.compile(r"\bpage\b", re.IGNORECASE)),
	("Workspace", re.compile(r"\bworkspace\b", re.IGNORECASE)),
	("DocType", re.compile(r"\bdoctype\b", re.IGNORECASE)),
]

# Classifications that require a Workspace Update section per the
# Definition of Done (Requirement 1) — mirrors WORKSPACE_SYNC_CATCHALL_CARD_LABEL's
# own module in spirit but is deliberately duplicated here rather than
# imported, since this is a CTO-planning-time classification concept, not a
# workspace_sync.py implementation detail.
WORKSPACE_UPDATE_REQUIRED_IMPACT_TYPES = {"DocType", "Report", "Page", "Dashboard", "Settings"}


def _classify_build_impact_type(text):
	"""Best-effort classification of a roadmap build's own planning text into
	one of the 9 Workspace Synchronization Definition of Done categories.
	Advisory only — a human or the Builder can always correct
	build_impact_type after the plan is generated; this never gates
	execution. Defaults to "Backend Only" when nothing matches."""
	for label, pattern in _BUILD_IMPACT_CLASSIFIERS:
		if pattern.search(text or ""):
			return label
	return "Backend Only"


def _create_draft_workspace_item(plan_name, build_impact_type, build_version):
	"""Auto-create ONE draft AI Factory CTO Plan Workspace Item placeholder
	whenever build_impact_type requires a Workspace Update — the real target
	DocType/Report/Page/Dashboard name isn't known until the Builder actually
	implements it, so this is a reminder row for the Builder to replace with
	the real label/link_target (see prompts.py's workspace completion rules),
	not a precise prediction. Same "advisory, predictive" spirit as
	workspace_impact_expected. Never raises; returns the new record's name or
	None if creation failed or wasn't required."""
	if build_impact_type not in WORKSPACE_UPDATE_REQUIRED_IMPACT_TYPES:
		return None

	try:
		workspace_name = "AI Factory" if frappe.db.exists("Workspace", "AI Factory") else ""
		item = frappe.new_doc("AI Factory CTO Plan Workspace Item")
		item.cto_plan = plan_name
		item.workspace_name = workspace_name
		item.item_action = "Card Link"
		item.label = f"(Builder: set the real {build_impact_type} name added by {build_version})"
		item.link_type = build_impact_type if build_impact_type in ("DocType", "Report", "Page", "Dashboard") else "DocType"
		item.link_target = "(pending implementation)"
		item.expected_ui_result = (
			f"The new {build_impact_type} added by {build_version} is reachable from the "
			f"'{workspace_name or '(workspace not yet resolved)'}' workspace without a manual reload, "
			"with no duplicate link and correct role visibility."
		)
		item.display_order = 0
		item.insert(ignore_permissions=True)
		frappe.db.commit()
		return item.name
	except Exception:
		frappe.log_error(title="AI Factory Workspace Item Draft Failed", message=traceback.format_exc()[:2000])
		return None


def _build_workspace_update_summary(build_impact_type, item_name):
	"""Human-readable rollup stored on AI Factory CTO Plan.workspace_update_summary
	— the AI Factory CTO Plan Workspace Item record(s) are the source of
	truth, this is just a quick-glance summary, same convention as
	selected_agents_summary."""
	if build_impact_type not in WORKSPACE_UPDATE_REQUIRED_IMPACT_TYPES:
		return ""
	return (
		f"<p>Build Impact Type: <strong>{build_impact_type}</strong> — a Workspace Update is required "
		"(Definition of Done, Roadmap Build 15.4.9): a user-facing feature is not complete until it is "
		"reachable from the Workspace.</p>"
		f"<p>Draft item created: <strong>{item_name or '(failed — see Error Log)'}</strong>. The Builder must "
		"replace the placeholder label/link target with the real DocType/Report/Page/Dashboard once "
		"implemented, then add the actual Workspace link/shortcut — Workspace Validation checks for it "
		"after Migration, and the build is not fully Complete until that check passes.</p>"
	)


def _generate_plan(roadmap, build, automation_mode):
	"""Shared body of generate_cto_plan_for_next_build/generate_cto_plan_for_build
	— both already checked System Manager and resolved roadmap/build before
	calling this. Idempotent: returns the existing active plan for `build`
	unchanged if one exists, never creating a duplicate."""
	if roadmap.status != "Active":
		frappe.throw(
			f"Roadmap '{roadmap.roadmap_code}' is not Active (status: {roadmap.status}) — "
			"planning is only available for an Active roadmap."
		)

	existing = _get_active_plan_for_build(build.name)
	if existing:
		return existing

	dependency_result = check_build_dependencies(build)
	execution_scope = DEFAULT_PLAN_EXECUTION_SCOPE
	selected_agents = select_agents_for_roadmap_build(build, execution_scope=execution_scope)

	if not dependency_result["satisfied"] or not selected_agents.get("primary_agent"):
		planning_status = "Blocked"
	else:
		planning_status = "Ready"

	approval_required = bool(
		selected_agents.get("approval_required")
		or not dependency_result["satisfied"]
		or (build.approval_policy and build.approval_policy != "Auto")
	)
	approval_reason = selected_agents.get("approval_reason")
	if not approval_reason and not dependency_result["satisfied"]:
		approval_reason = dependency_result["reason"]
	elif not approval_reason and build.approval_policy and build.approval_policy != "Auto":
		approval_reason = f"Approval policy: {build.approval_policy}."

	plan_sections = build_cto_development_plan(build, selected_agents, dependency_result, approval_required, approval_reason)

	# 15.4.6 — Workspace Synchronization (Requirement 1): advisory-only
	# prediction from this plan's own text, before Claude Code has run and
	# there's a real diff to inspect — see workspace_sync.py's module
	# docstring for why this must never be treated as an execution gate the
	# way approval_required genuinely is.
	workspace_planning_text = "\n".join(
		[
			_strip_html(build.objective) or "",
			plan_sections.get("development_plan") or "",
			plan_sections.get("technical_scope") or "",
		]
	)
	workspace_impact_expected, workspace_impact_notes = detect_workspace_impact_from_text(workspace_planning_text)

	# 15.4.9 — Workspace Synchronization for New Features (Requirement 1):
	# classify build_impact_type from the same planning text, and — if it's
	# one of the categories that requires a Workspace Update — create a
	# draft AI Factory CTO Plan Workspace Item placeholder once the plan
	# itself has a name (see below, after _insert()).
	build_impact_type = _classify_build_impact_type(workspace_planning_text)

	def _insert():
		plan = frappe.new_doc("AI Factory CTO Plan")
		plan.plan_title = f"CTO Plan — {build.build_version} {build.build_title}"
		plan.plan_code = _next_plan_code(build.build_code)
		plan.roadmap = roadmap.name
		plan.roadmap_build = build.name
		plan.build_version = build.build_version
		plan.build_title = build.build_title
		plan.planning_status = planning_status
		plan.automation_mode = automation_mode or roadmap.automation_mode or "Manual"
		plan.execution_scope = execution_scope
		plan.objective = build.objective
		plan.development_plan = plan_sections["development_plan"]
		plan.technical_scope = plan_sections["technical_scope"]
		plan.selected_agents_summary = plan_sections["selected_agents_summary"]
		plan.dependencies_summary = plan_sections["dependencies_summary"]
		plan.risk_summary = plan_sections["risk_summary"]
		plan.approval_required = 1 if approval_required else 0
		plan.approval_reason = approval_reason
		plan.build_impact_type = build_impact_type
		plan.workspace_impact_expected = 1 if workspace_impact_expected else 0
		plan.workspace_impact_notes = f"Matched keywords: {workspace_impact_notes}" if workspace_impact_notes else ""
		plan.acceptance_criteria = build.acceptance_criteria
		plan.validation_checklist = build.validation_checklist
		plan.primary_agent = selected_agents.get("primary_agent")
		plan.supporting_agents = ", ".join(selected_agents.get("supporting_agents") or [])
		plan.created_from_roadmap = 1
		plan.generated_at = now_datetime()
		plan.is_active = 1
		plan.insert(ignore_permissions=True)
		frappe.db.commit()
		return plan

	plan = run_with_deadlock_retry(_insert)

	# 15.4.9: now that plan.name exists, create the draft Workspace Update
	# item (if this build_impact_type requires one) and roll it up into the
	# plan's own workspace_update_summary. Best-effort — a failure here must
	# never fail plan generation itself (matches _create_draft_workspace_item's
	# own never-raises contract).
	if build_impact_type in WORKSPACE_UPDATE_REQUIRED_IMPACT_TYPES:
		item_name = _create_draft_workspace_item(plan.name, build_impact_type, build.build_version)
		try:
			plan.workspace_update_summary = _build_workspace_update_summary(build_impact_type, item_name)
			plan.save(ignore_permissions=True)
			frappe.db.commit()
		except Exception:
			frappe.log_error(title="AI Factory Workspace Update Summary Failed", message=traceback.format_exc()[:2000])
		_audit(
			"Workspace Update Required",
			f"{plan.plan_code}: {build.build_version} is {build_impact_type} — Workspace Update required",
		)

	event_type = "CTO Plan Blocked" if planning_status == "Blocked" else "CTO Plan Generated"
	_audit(event_type, f"{plan.plan_code}: {build.build_version} -> {planning_status}", details=_strip_html(plan.risk_summary))
	for note in selected_agents.get("risk_notes") or []:
		_audit("Agent Selection Warning", f"{build.build_version}: {note}")

	return plan


@frappe.whitelist()
def generate_cto_plan_for_next_build(roadmap_code=None, automation_mode=None):
	"""Generate (or return the existing active plan for) the roadmap's next
	eligible build. If the next build is itself dependency-blocked, a
	Blocked plan is generated for it instead of throwing — an incomplete
	roadmap is a normal, expected state to plan against, not an error.
	System Manager only."""
	frappe.only_for("System Manager")

	roadmap = _resolve_roadmap(roadmap_code)
	if not roadmap:
		frappe.throw("No active roadmap found to plan against.")

	next_info = get_next_roadmap_build(roadmap.roadmap_code)
	build_ref = next_info.get("build") or next_info.get("blocked_build")
	if not build_ref:
		frappe.throw(next_info.get("blocked_reason") or "No eligible build remains to plan for.")

	build = frappe.get_doc("AI Factory Roadmap Build", build_ref.name)
	return _generate_plan(roadmap, build, automation_mode)


@frappe.whitelist()
def generate_cto_plan_for_build(build_version, roadmap_code=None, automation_mode=None):
	"""Generate (or return the existing active plan for) one specific
	build_version — a System Manager override to plan out of roadmap order.
	Still subject to the same dependency check as any other build; a build
	whose dependencies aren't met yet gets a Blocked plan, not an error."""
	frappe.only_for("System Manager")

	roadmap = _resolve_roadmap(roadmap_code)
	if not roadmap:
		frappe.throw("No active roadmap found to plan against.")

	build = _get_roadmap_build_by_version_in_roadmap(build_version, roadmap.name)
	if not build:
		frappe.throw(f"No active Roadmap Build found for build_version={build_version} in {roadmap.roadmap_code}.")

	return _generate_plan(roadmap, build, automation_mode)


@frappe.whitelist()
def get_latest_cto_plan(build_version=None, roadmap_code=None):
	"""The latest active (non-Superseded/Rejected) CTO Plan — for a specific
	build_version if given, else the roadmap's overall most recently
	generated plan. Returns None if none exists yet. Read-only; usable by
	any user with the DocType's own All-role read access."""
	roadmap = _resolve_roadmap(roadmap_code)
	filters = {"is_active": 1, "planning_status": ["not in", ("Superseded", "Rejected")]}
	if roadmap:
		filters["roadmap"] = roadmap.name
	if build_version:
		filters["build_version"] = build_version

	matches = frappe.get_all("AI Factory CTO Plan", filters=filters, fields=PLAN_FIELDS, order_by="creation desc", limit=1)
	return matches[0] if matches else None


@frappe.whitelist()
def approve_cto_plan(plan_name):
	"""Mark a CTO Plan Approved. System Manager only. Records a human
	decision only — starting the actual build remains a separate, later
	action (Autonomous Build Controller, 15.2.2, not built yet)."""
	frappe.only_for("System Manager")

	def _write():
		plan = frappe.get_doc("AI Factory CTO Plan", plan_name)
		plan.planning_status = "Approved"
		plan.approved_by = frappe.session.user
		plan.approved_at = now_datetime()
		plan.save(ignore_permissions=True)
		frappe.db.commit()
		return plan

	plan = run_with_deadlock_retry(_write)
	_audit("CTO Plan Approved", f"{plan.plan_code} approved by {frappe.session.user}")
	return {"name": plan.name, "planning_status": plan.planning_status}


@frappe.whitelist()
def reject_cto_plan(plan_name, reason=None):
	"""Mark a CTO Plan Rejected. System Manager only. A rejected plan no
	longer counts as "active" for duplicate-prevention purposes, so a fresh
	plan can be generated for the same build afterward."""
	frappe.only_for("System Manager")

	def _write():
		plan = frappe.get_doc("AI Factory CTO Plan", plan_name)
		plan.planning_status = "Rejected"
		if reason:
			plan.approval_reason = reason
		plan.save(ignore_permissions=True)
		frappe.db.commit()
		return plan

	plan = run_with_deadlock_retry(_write)
	_audit("CTO Plan Rejected", f"{plan.plan_code} rejected by {frappe.session.user}" + (f": {reason}" if reason else ""))
	return {"name": plan.name, "planning_status": plan.planning_status}


@frappe.whitelist()
def supersede_old_cto_plans(roadmap_build):
	"""Mark every currently-active (non-Superseded/Rejected) CTO Plan for
	roadmap_build as Superseded, so a fresh plan can be generated without
	violating the one-active-plan-per-build rule. System Manager only.
	roadmap_build may be a docname, build_code, or build_version."""
	frappe.only_for("System Manager")

	build = _get_roadmap_build_by_identifier(roadmap_build)
	if not build:
		frappe.throw(f"No AI Factory Roadmap Build found for '{roadmap_build}'.")

	matches = frappe.get_all(
		"AI Factory CTO Plan",
		filters={"roadmap_build": build.name, "is_active": 1, "planning_status": ["not in", ("Superseded", "Rejected")]},
		fields=["name", "plan_code"],
	)

	def _write():
		for match in matches:
			frappe.db.set_value("AI Factory CTO Plan", match.name, "planning_status", "Superseded")
		frappe.db.commit()

	run_with_deadlock_retry(_write)
	for match in matches:
		_audit("CTO Plan Superseded", f"{match.plan_code} superseded")

	return {"superseded": [match.plan_code for match in matches]}


# ---------------------------------------------------------------------------
# Planning preview API
# ---------------------------------------------------------------------------


@frappe.whitelist()
def preview_next_cto_plan(roadmap_code=None, automation_mode=None):
	"""System-Manager-only preview of the roadmap's next-eligible-build CTO
	Plan — generates it if it doesn't exist yet (idempotent, see
	generate_cto_plan_for_next_build), then returns the full plan as a
	dict. Never executes Claude Code, never starts runtime execution.
	Friendly error if there's no active roadmap or nothing left to plan."""
	frappe.only_for("System Manager")
	plan = generate_cto_plan_for_next_build(roadmap_code=roadmap_code, automation_mode=automation_mode)
	return plan.as_dict()


@frappe.whitelist()
def preview_cto_plan_for_build(build_version, roadmap_code=None, automation_mode=None):
	"""System-Manager-only preview of one specific build's CTO Plan (see
	generate_cto_plan_for_build). Never executes Claude Code, never starts
	runtime execution."""
	frappe.only_for("System Manager")
	plan = generate_cto_plan_for_build(build_version, roadmap_code=roadmap_code, automation_mode=automation_mode)
	return plan.as_dict()
