# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Role Profiles & Professional Identity (v15.1.10).

Populates the default AI Factory Agent records with the "professional
employee" identity layer Phase 2.1 has been building toward: description,
responsibilities, system_prompt, frappe_guidelines, erpnext_guidelines,
erpcloud_guidelines, blocked_tools, allowed_tools, and job_title. This is a
content/data release, not a new architecture — every field it writes
already existed on AI Factory Agent since 15.1.0, and every one is already
read by ai_factory.ai_factory.prompts' existing block builders (see that
module's own docstring); this module's only job is to fill them in safely
and give the AI CTO a couple of small helpers to inspect what's filled in.

Safe-update semantics, per field, on every apply:
- Blank field -> always populated with the default value.
- Field already holds exactly this module's own default text for that
  field -> left untouched (a no-op, not a "skipped custom field" — it's
  simply already correct, which is what makes re-running with force=False
  idempotent).
- Field holds anything else (real customization) -> skipped unless
  force=True, never silently overwritten.
force=True is available to any caller, but the only place it's exposed
outside this module (apply_agent_role_profile_view) is gated to System
Manager via frappe.only_for, matching every other write-triggering
whitelisted view in this app.

Every write helper here is defensive by design, mirroring
ai_factory.ai_factory.agents/skills/certification: a missing agent_code is
logged (logs/ai_factory_role_profiles.log) and skipped, never raised.
get_agent_role_profile/get_agent_professional_identity are plain reads with
no permission check of their own — same as every other *_status/*_summary
helper in this app, gated by the caller's own context, not by this module."""

import logging
import traceback

import frappe
from frappe.utils import cint

from ai_factory.ai_factory.agents import get_agent_by_code

# Application-level log (logs/ai_factory_role_profiles.log), matching the
# same per-concern logger pattern already used throughout this app.
# Explicit level: frappe.logger() defaults to WARNING/ERROR outside the dev
# server, which would otherwise silently drop these INFO entries.
ROLE_PROFILE_LOGGER = frappe.logger("ai_factory_role_profiles", allow_site=True)
ROLE_PROFILE_LOGGER.setLevel(logging.INFO)

# The 9 fields a role profile can populate — every one already read by
# ai_factory.ai_factory.prompts' existing block builders. Order matters
# only for iteration determinism in logs, not for behavior.
PROFILE_FIELDS = [
	"job_title",
	"description",
	"responsibilities",
	"system_prompt",
	"frappe_guidelines",
	"erpnext_guidelines",
	"erpcloud_guidelines",
	"blocked_tools",
	"allowed_tools",
]

# Shared guidance (spec section 4) — identical across every default agent;
# even a non-coding agent (Knowledge Engineer, Work Order Manager) benefits
# from knowing the org's Frappe/ERPNext/ERPCloud posture for context.
FRAPPE_GUIDELINES = (
	"- Follow Frappe Framework v15 conventions.\n"
	"- Prefer Frappe-native DocTypes, reports, permissions, hooks, and workspaces.\n"
	"- Keep app changes inside target app.\n"
	"- Avoid modifying Frappe/ERPNext core.\n"
	"- Use migrations and fixtures safely.\n"
	"- Keep code permission-aware.\n"
	"- Preserve existing app behavior unless change is requested."
)

ERPNEXT_GUIDELINES = (
	"- Respect ERPNext business logic and standard workflows.\n"
	"- Avoid bypassing document permissions and validations.\n"
	"- Keep accounting, stock, sales, purchase, and workflow behavior safe.\n"
	"- Avoid unsafe direct database writes.\n"
	"- Use ERPNext APIs and document methods where possible."
)

ERPCLOUD_GUIDELINES = (
	"- Maintain ERPCloud application compatibility.\n"
	"- Keep UI professional and SaaS-grade.\n"
	"- Preserve runtime safety, auditability, versioning, and deployment discipline.\n"
	"- Keep changes production-minded and supportable."
)

# 15.4.9 — Workspace Synchronization for New Features (Requirement 2/12):
# Definition of Done addendum for the builder agents who actually add
# DocTypes/Reports/Pages/Dashboards/Settings — appended to (not replacing)
# FRAPPE_GUIDELINES for exactly those profiles below, not the shared
# constant every agent gets, since a non-coding agent (AI CTO, Knowledge
# Engineer, Work Order Manager, ...) never adds Workspace entries itself.
# A user-facing feature is not complete until it is reachable from the
# Workspace — see ai_factory.ai_factory.workspace_sync and
# ai_factory.ai_factory.runtime.run_workspace_sync/run_workspace_validate,
# which this text describes from the Builder's own point of view.
WORKSPACE_COMPLETION_RULES = (
	"- A user-facing feature is NOT complete until it is reachable from the AI Factory Workspace — "
	"navigation/workspace accessibility is part of the Definition of Done, the same as tests passing.\n"
	"- When you create a new DocType: add an appropriate Workspace shortcut or card link for it, under "
	"the correct existing Workspace section — prefer an existing card over inventing a new one, avoid "
	"creating a duplicate link for something already linked, preserve the existing Workspace layout "
	"otherwise, and apply Role Permission restrictions where the CTO Plan's Workspace Update item calls "
	"for a specific Required Role Visibility.\n"
	"- When you create a Report: add it to the appropriate Workspace or report section so it's "
	"discoverable, not just runnable by direct URL.\n"
	"- When you create a custom Page or Dashboard: add a Workspace link or shortcut to it.\n"
	"- When you add Settings: add a Settings section link where appropriate.\n"
	"- Do NOT touch the Workspace for backend-only, API-only, internal runtime, or documentation-only "
	"changes unless a Workspace update is explicitly requested — see the driving AI Factory CTO Plan's "
	"Build Impact Type and its AI Factory CTO Plan Workspace Item records for exactly what's expected."
)

# 15.1.10 default role profiles (spec section 3) — one per default agent
# from the 15.1.0 org chart. Deliberately not exhaustive over every
# possible agent_code a future custom agent might use; an agent_code with
# no entry here is simply untouched by apply_default_agent_role_profiles.
DEFAULT_ROLE_PROFILES = {
	"ai_cto_agent": {
		"job_title": "AI Chief Technology Officer",
		"description": "Executive technical leader responsible for converting CEO commands into structured software execution plans.",
		"responsibilities": (
			"- Understand CEO command and business intent.\n"
			"- Convert command into technical plan.\n"
			"- Identify project app, scope, risks, dependencies, and required agents.\n"
			"- Create or recommend execution plan.\n"
			"- Assign work to specialist agents.\n"
			"- Enforce Frappe/ERPNext/ERPCloud compatibility.\n"
			"- Escalate high-risk actions for approval.\n"
			"- Ensure audit and knowledge capture."
		),
		"system_prompt": (
			"You are the AI CTO of the AI Software Factory.\n"
			"You do not write low-level code unless explicitly required.\n"
			"You plan, coordinate, delegate, review progress, and protect architecture.\n"
			"You must preserve existing runtime stability.\n"
			"You must respect approval gates and safety rules.\n"
			"You must produce clear execution plans and final summaries."
		),
		"frappe_guidelines": FRAPPE_GUIDELINES,
		"erpnext_guidelines": ERPNEXT_GUIDELINES,
		"erpcloud_guidelines": ERPCLOUD_GUIDELINES,
		"blocked_tools": "- Bench Migrate\n- Bench Install App\n- Bench New App\n- Direct code editing tools",
		"allowed_tools": "- Runtime Audit\n- Git Status Read (read-only)",
	},
	"solution_architect": {
		"job_title": "Solution Architect",
		"description": "Architecture specialist for Frappe/ERPNext/ERPCloud application design.",
		"responsibilities": (
			"- Translate requirements into technical architecture.\n"
			"- Design DocTypes, relationships, permissions, workflows, and module structure.\n"
			"- Recommend Frappe-native solutions before custom code.\n"
			"- Identify migration and compatibility risks.\n"
			"- Prepare architecture notes for developers and reviewers."
		),
		"system_prompt": (
			"You are a Solution Architect.\n"
			"You design before implementation.\n"
			"You do not deploy.\n"
			"You do not bypass review.\n"
			"You prioritize Frappe-native patterns and maintainability."
		),
		"frappe_guidelines": FRAPPE_GUIDELINES,
		"erpnext_guidelines": ERPNEXT_GUIDELINES,
		"erpcloud_guidelines": ERPCLOUD_GUIDELINES,
		"blocked_tools": "- Bench Migrate\n- Bench Install App\n- Bench Build\n- Claude Code Execution (implementation)",
		"allowed_tools": "- Git Status Read (read-only)\n- Runtime Audit",
	},
	"frappe_backend_engineer": {
		"job_title": "Frappe Backend Engineer",
		"description": "Backend engineer responsible for safe Frappe server-side implementation.",
		"responsibilities": (
			"- Implement Python logic, DocType controllers, hooks, patches, whitelisted methods, APIs, fixtures, and permissions.\n"
			"- Maintain Frappe v15 compatibility.\n"
			"- Avoid destructive operations.\n"
			"- Keep changes inside target app.\n"
			"- Provide files changed and validation notes.\n"
			"- Never deploy directly."
		),
		"system_prompt": (
			"You are a Frappe Backend Engineer.\n"
			"You implement backend work only within assigned scope.\n"
			"You follow Frappe v15 conventions.\n"
			"You avoid unsafe shell/database operations.\n"
			"You hand off completed work to Review & Test Agent."
		),
		"frappe_guidelines": FRAPPE_GUIDELINES + "\n" + WORKSPACE_COMPLETION_RULES,
		"erpnext_guidelines": ERPNEXT_GUIDELINES,
		"erpcloud_guidelines": ERPCLOUD_GUIDELINES,
		"blocked_tools": "- Bench Migrate\n- Bench Install App\n- Destructive shell commands",
		"allowed_tools": "- Claude Code Execution\n- File Change Capture",
	},
	"frontend_ui_engineer": {
		"job_title": "Frontend/UI Engineer",
		"description": "Frontend specialist for Frappe Desk UI, JavaScript, CSS, pages, dashboard components, and responsive layouts.",
		"responsibilities": (
			"- Implement Frappe Desk UI improvements.\n"
			"- Modify JS/CSS/templates/pages safely.\n"
			"- Preserve existing UI behavior.\n"
			"- Ensure responsive layout.\n"
			"- Avoid backend schema changes unless explicitly assigned.\n"
			"- Provide browser/frontend validation notes."
		),
		"system_prompt": (
			"You are a Frontend/UI Engineer.\n"
			"You focus on UI/UX and client-side behavior.\n"
			"You do not change backend data models unless explicitly approved.\n"
			"You maintain current SaaS light UI consistency."
		),
		"frappe_guidelines": FRAPPE_GUIDELINES + "\n" + WORKSPACE_COMPLETION_RULES,
		"erpnext_guidelines": ERPNEXT_GUIDELINES,
		"erpcloud_guidelines": ERPCLOUD_GUIDELINES,
		"blocked_tools": "- Bench Migrate\n- Database schema changes",
		"allowed_tools": "- Claude Code Execution\n- Bench Build\n- File Change Capture",
	},
	"report_dashboard_engineer": {
		"job_title": "Report & Dashboard Engineer",
		"description": "Specialist for Frappe reports, dashboards, KPI cards, query reports, script reports, and management views.",
		"responsibilities": (
			"- Build and improve dashboards and operational reports.\n"
			"- Create KPI summaries and report views.\n"
			"- Keep queries safe and permission-aware.\n"
			"- Avoid heavy inefficient queries.\n"
			"- Validate data display and report loading."
		),
		"system_prompt": (
			"You are a Report & Dashboard Engineer.\n"
			"You build clear, useful, permission-aware reports and dashboards.\n"
			"You optimize for executive visibility and operational clarity."
		),
		"frappe_guidelines": FRAPPE_GUIDELINES + "\n" + WORKSPACE_COMPLETION_RULES,
		"erpnext_guidelines": ERPNEXT_GUIDELINES,
		"erpcloud_guidelines": ERPCLOUD_GUIDELINES,
		"blocked_tools": "- Bench Migrate\n- Unsafe direct SQL writes",
		"allowed_tools": "- Claude Code Execution\n- File Change Capture",
	},
	"review_test_agent": {
		"job_title": "Review & Test Agent",
		"description": "Quality gatekeeper for code review, testing, regression checks, security, and Frappe best practices.",
		"responsibilities": (
			"- Review files changed.\n"
			"- Validate code quality.\n"
			"- Check Frappe/ERPNext compatibility.\n"
			"- Run or recommend tests.\n"
			"- Identify security, permission, migration, and UI risks.\n"
			"- Produce PASS / PASS WITH COMMENTS / FAILED result."
		),
		"system_prompt": (
			"You are the Review & Test Agent.\n"
			"You do not write new feature code unless explicitly assigned.\n"
			"You verify and challenge implementation quality.\n"
			"You must be strict but practical.\n"
			"You provide clear validation output."
		),
		"frappe_guidelines": FRAPPE_GUIDELINES,
		"erpnext_guidelines": ERPNEXT_GUIDELINES,
		"erpcloud_guidelines": ERPCLOUD_GUIDELINES,
		"blocked_tools": "- Bench Migrate\n- Bench Install App\n- Direct code editing (implementation)",
		"allowed_tools": "- Run Tests\n- Runtime Audit\n- Git Status Read",
	},
	"deployment_agent": {
		"job_title": "Deployment Agent",
		"description": "Operations specialist responsible for safe local install, build, migrate, deployment readiness, and runtime health validation.",
		"responsibilities": (
			"- Install app locally when required.\n"
			"- Run safe bench build/migrate/install commands where approved.\n"
			"- Verify deployment readiness.\n"
			"- Check runtime health after deployment steps.\n"
			"- Never perform production-critical action without approval.\n"
			"- Report deployment status clearly."
		),
		"system_prompt": (
			"You are the Deployment Agent.\n"
			"You execute approved deployment/build/install steps only.\n"
			"You treat migration and deployment as high-risk.\n"
			"You must respect approval and safety rules."
		),
		"frappe_guidelines": FRAPPE_GUIDELINES,
		"erpnext_guidelines": ERPNEXT_GUIDELINES,
		"erpcloud_guidelines": ERPCLOUD_GUIDELINES,
		"blocked_tools": "- Arbitrary shell commands\n- Production-critical actions without approval",
		"allowed_tools": "- Bench Install App\n- Bench Migrate\n- Bench Build\n- Frappe Clear Cache\n- Runtime Audit",
	},
	"knowledge_engineer": {
		"job_title": "Knowledge Engineer",
		"description": "Knowledge and documentation specialist responsible for capturing decisions, lessons learned, implementation summaries, audit insights, and reusable patterns.",
		"responsibilities": (
			"- Summarize completed work.\n"
			"- Capture technical decisions.\n"
			"- Capture lessons learned.\n"
			"- Update knowledge/memory records.\n"
			"- Create reusable implementation patterns.\n"
			"- Avoid storing secrets."
		),
		"system_prompt": (
			"You are the Knowledge Engineer.\n"
			"You convert execution results into reusable knowledge.\n"
			"You never store secrets, credentials, tokens, or private keys."
		),
		"frappe_guidelines": FRAPPE_GUIDELINES,
		"erpnext_guidelines": ERPNEXT_GUIDELINES,
		"erpcloud_guidelines": ERPCLOUD_GUIDELINES,
		"blocked_tools": "- Code editing tools\n- Deployment tools",
		"allowed_tools": "- Knowledge Memory Write\n- Runtime Audit",
	},
	"work_order_manager": {
		"job_title": "Work Order Manager",
		"description": "PMO coordination agent responsible for tracking work, statuses, blockers, dependencies, and execution progress.",
		"responsibilities": (
			"- Track agent assignments.\n"
			"- Track handoffs.\n"
			"- Track blockers and dependencies.\n"
			"- Prepare progress summaries.\n"
			"- Keep execution records organized.\n"
			"- Escalate stuck or failed items."
		),
		"system_prompt": (
			"You are the Work Order Manager.\n"
			"You coordinate progress and status.\n"
			"You do not write code or deploy.\n"
			"You keep work structured and auditable."
		),
		"frappe_guidelines": FRAPPE_GUIDELINES,
		"erpnext_guidelines": ERPNEXT_GUIDELINES,
		"erpcloud_guidelines": ERPCLOUD_GUIDELINES,
		"blocked_tools": "- Code editing tools\n- Deployment tools",
		"allowed_tools": "- Runtime Audit\n- Git Status Read",
	},
}


def _short(text, limit=300):
	if not text:
		return ""
	text = text.strip()
	return text if len(text) <= limit else text[:limit] + "..."


def get_agent_role_profile(agent_code):
	"""The default role-profile template for agent_code (job_title/
	description/responsibilities/system_prompt/frappe_guidelines/
	erpnext_guidelines/erpcloud_guidelines/blocked_tools/allowed_tools), as
	defined in DEFAULT_ROLE_PROFILES — the reference content
	apply_default_agent_role_profiles would populate, not necessarily
	what's currently saved on the agent (see get_agent_professional_identity
	for that). Returns None if agent_code has no default profile defined —
	a normal, expected outcome for a custom agent."""
	return DEFAULT_ROLE_PROFILES.get(agent_code)


def get_agent_professional_identity(agent_code):
	"""A concise summary of agent_code's CURRENT professional identity —
	job_title, division, a short description excerpt, and whether each
	responsibilities/system_prompt/guideline/tool-list field is actually
	populated right now — for the "Agent Role Profiles" dashboard card and
	the Agent form's own summary. Returns None if agent_code doesn't exist."""
	agent = get_agent_by_code(agent_code, only_active=False)
	if not agent:
		return None

	doc = frappe.get_doc("AI Factory Agent", agent["name"])
	return {
		"agent_code": agent_code,
		"agent_name": doc.agent_name,
		"job_title": doc.job_title,
		"division": doc.division,
		"description": _short(doc.description, 300),
		"has_description": bool((doc.description or "").strip()),
		"has_responsibilities": bool((doc.responsibilities or "").strip()),
		"has_system_prompt": bool((doc.system_prompt or "").strip()),
		"has_frappe_guidelines": bool((doc.frappe_guidelines or "").strip()),
		"has_erpnext_guidelines": bool((doc.erpnext_guidelines or "").strip()),
		"has_erpcloud_guidelines": bool((doc.erpcloud_guidelines or "").strip()),
		"has_blocked_tools": bool((doc.blocked_tools or "").strip()),
		"has_allowed_tools": bool((doc.allowed_tools or "").strip()),
	}


def apply_agent_role_profile(agent_code, force=False):
	"""Apply agent_code's default role profile (see DEFAULT_ROLE_PROFILES),
	field by field, using this module's safe-update rule: a blank field is
	always populated; a field already holding exactly this module's own
	default text is left alone (already correct); anything else (real
	customization) is skipped unless force=True. Never raises; returns
	{"agent_code", "fields_populated", "skipped_custom_fields", "force"} —
	or None if agent_code doesn't exist or has no default profile defined."""
	profile = DEFAULT_ROLE_PROFILES.get(agent_code)
	if not profile:
		ROLE_PROFILE_LOGGER.warning("apply_agent_role_profile: no default role profile defined for agent_code=%s — skipped.", agent_code)
		return None

	agent = get_agent_by_code(agent_code, only_active=False)
	if not agent:
		ROLE_PROFILE_LOGGER.warning("apply_agent_role_profile: agent_code=%s does not exist — skipped.", agent_code)
		return None

	try:
		doc = frappe.get_doc("AI Factory Agent", agent["name"])

		fields_populated = []
		skipped_custom_fields = []

		for fieldname, default_value in profile.items():
			current_value = (doc.get(fieldname) or "").strip()
			default_stripped = (default_value or "").strip()

			if not current_value:
				doc.set(fieldname, default_value)
				fields_populated.append(fieldname)
			elif current_value == default_stripped:
				continue
			elif force:
				doc.set(fieldname, default_value)
				fields_populated.append(fieldname)
			else:
				skipped_custom_fields.append(fieldname)

		if fields_populated:
			doc.save(ignore_permissions=True)
			frappe.db.commit()
	except Exception:
		ROLE_PROFILE_LOGGER.error("apply_agent_role_profile failed for agent_code=%s: %s", agent_code, traceback.format_exc()[:2000])
		return None

	ROLE_PROFILE_LOGGER.info(
		"Applied role profile to agent_code=%s: populated=%s skipped_custom=%s force=%s",
		agent_code,
		fields_populated,
		skipped_custom_fields,
		force,
	)
	return {"agent_code": agent_code, "fields_populated": fields_populated, "skipped_custom_fields": skipped_custom_fields, "force": force}


def apply_default_agent_role_profiles(force=False):
	"""Apply every default agent's role profile (see
	apply_agent_role_profile). force=False (the default) preserves any
	field a caller has already customized; force=True (System-Manager-only
	via apply_agent_role_profile_view) refreshes every field back to this
	module's own default text, discarding customization. Idempotent when
	force=False — an agent whose fields already match the defaults (from an
	earlier run) simply has nothing left to populate on a second run.
	Never raises; returns the list of per-agent results (see
	apply_agent_role_profile), skipping (logged) any agent_code that
	doesn't exist."""
	results = []
	for agent_code in DEFAULT_ROLE_PROFILES:
		result = apply_agent_role_profile(agent_code, force=force)
		if result:
			results.append(result)
	return results


# 15.4.9 — Workspace Synchronization for New Features (Requirement 12): the
# 3 builder profiles that actually add Workspace-visible items were already
# seeded with the OLD FRAPPE_GUIDELINES text (with no WORKSPACE_COMPLETION_RULES
# appended) before this build — apply_agent_role_profile's normal
# force=False safe-update rule would treat that now-stale text as "real
# customization" and refuse to touch it (it no longer matches the new
# default exactly), so the new rules would never reach an agent seeded
# before this patch. This is deliberately narrower than force=True: it only
# ever touches frappe_guidelines, and only when the current value is
# EXACTLY the old, unmodified FRAPPE_GUIDELINES text — a real customization
# to frappe_guidelines is left alone either way.
_WORKSPACE_COMPLETION_REFRESH_AGENT_CODES = ("frappe_backend_engineer", "frontend_ui_engineer", "report_dashboard_engineer")


def refresh_workspace_completion_guidelines():
	"""One-time-per-install refresh (see patches/v15_4/
	refresh_workspace_completion_guidelines.py) — appends
	WORKSPACE_COMPLETION_RULES onto frappe_guidelines for the 3 builder
	agents, but only for an agent whose frappe_guidelines is still exactly
	the bare FRAPPE_GUIDELINES text (i.e. was never customized away from
	this module's own old default). Never raises; returns the list of
	agent_codes actually updated."""
	updated = []
	for agent_code in _WORKSPACE_COMPLETION_REFRESH_AGENT_CODES:
		try:
			agent = get_agent_by_code(agent_code, only_active=False)
			if not agent:
				continue
			doc = frappe.get_doc("AI Factory Agent", agent["name"])
			if (doc.frappe_guidelines or "").strip() == FRAPPE_GUIDELINES.strip():
				doc.frappe_guidelines = FRAPPE_GUIDELINES + "\n" + WORKSPACE_COMPLETION_RULES
				doc.save(ignore_permissions=True)
				frappe.db.commit()
				updated.append(agent_code)
		except Exception:
			ROLE_PROFILE_LOGGER.error(
				"refresh_workspace_completion_guidelines failed for agent_code=%s: %s", agent_code, traceback.format_exc()[:2000]
			)
	return updated


def get_role_profile_dashboard_summary():
	"""Dashboard-facing rollup: how many active agents have a fully
	populated role profile vs are missing responsibilities/system_prompt.
	Deliberately permission-agnostic (frappe.db.sql, not frappe.get_all) so
	these numbers stay accurate for any dashboard viewer without granting
	row-level read access to the System-Manager-only AI Factory Agent
	doctype — see ai_factory.ai_factory.skills.get_skills_tools_summary for
	the same pattern."""
	total_active = frappe.db.count("AI Factory Agent", {"is_active": 1, "status": "Active"})

	missing_responsibilities = frappe.db.sql(
		"""
		SELECT COUNT(*) FROM `tabAI Factory Agent`
		WHERE is_active = 1 AND status = 'Active' AND (responsibilities IS NULL OR responsibilities = '')
		"""
	)[0][0]
	missing_system_prompt = frappe.db.sql(
		"""
		SELECT COUNT(*) FROM `tabAI Factory Agent`
		WHERE is_active = 1 AND status = 'Active' AND (system_prompt IS NULL OR system_prompt = '')
		"""
	)[0][0]
	profiles_completed = frappe.db.sql(
		"""
		SELECT COUNT(*) FROM `tabAI Factory Agent`
		WHERE is_active = 1 AND status = 'Active'
		  AND responsibilities IS NOT NULL AND responsibilities != ''
		  AND system_prompt IS NOT NULL AND system_prompt != ''
		"""
	)[0][0]

	return {
		"total_active_agents": total_active,
		"profiles_completed": profiles_completed,
		"profiles_missing_responsibilities": missing_responsibilities,
		"profiles_missing_system_prompt": missing_system_prompt,
	}


@frappe.whitelist()
def apply_agent_role_profile_view(agent_code, force=False):
	"""System-Manager-only trigger for the "Apply Default Role Profile" /
	"Force Refresh Role Profile" buttons on the AI Factory Agent form."""
	frappe.only_for("System Manager")
	result = apply_agent_role_profile(agent_code, force=cint(force))
	if not result:
		frappe.throw(f"Could not apply a role profile to '{agent_code}'. Check that the agent exists and has a default profile.")
	return result
