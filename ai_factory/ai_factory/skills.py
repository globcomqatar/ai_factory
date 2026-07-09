# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Skills & Tool Registry (v15.1.5).

Gives every AI Factory Agent a controlled, auditable registry of skills
(what it's good at) and tools (what it's allowed to touch), so the AI CTO
can later assign work based on verified capabilities. This is a registry
foundation — not the Work Order Engine, not the Multi-Agent Orchestrator,
not the Roadmap Runner or Autonomous Build Controller: nothing here
schedules, gates, or drives execution. It only records who has what, and
hands back a small, filtered view of it on request (to the prompt compiler,
to the dashboard summary, or to any future caller).

Every write helper here is defensive by design, mirroring
ai_factory.ai_factory.assignments/memory: a missing/inactive agent/skill/tool
is logged (logs/ai_factory_skills.log) and skipped (returns None), never
raised — registry bookkeeping must never be able to break anything it's
observing. Every read helper uses plain frappe.get_all (no
ignore_permissions), so the DocTypes' own permission rule (System Manager
only — see ai_factory_skill.json / ai_factory_tool.json / etc.) is what
actually gates a caller; get_skills_tools_summary is the one exception,
deliberately using permission-agnostic frappe.db.count/frappe.db.sql so the
Dashboard's rolled-up numbers stay accurate for any viewer without handing
out row-level read access to the underlying registry.

Audit trail: skill/tool create-or-update and skill/tool-assigned-to-agent
events are logged here the same way ai_factory.ai_factory.agents already
logs agent lifecycle events (create/disable/retire) — via this module's own
per-concern application logger, not AI Runtime Audit Log (which is
exclusively for per-execution timelines; skills/tools are config/registry
data with no execution to attach to, exactly like AI Factory Agent itself)."""

import logging
import traceback

import frappe
from frappe.utils import cint

from ai_factory.ai_factory.agents import get_agent_by_code

# Application-level log (logs/ai_factory_skills.log), matching the same
# per-concern logger pattern already used for agents/assignments/prompts/
# memory. Explicit level: frappe.logger() defaults to WARNING/ERROR outside
# the dev server, which would otherwise silently drop these INFO entries.
SKILLS_LOGGER = frappe.logger("ai_factory_skills", allow_site=True)
SKILLS_LOGGER.setLevel(logging.INFO)

AGENT_SKILL_FIELDS = [
	"name",
	"agent",
	"agent_code",
	"skill",
	"skill_code",
	"proficiency_level",
	"is_primary_skill",
	"is_verified",
	"verified_by",
	"verified_at",
	"notes",
	"is_active",
]

AGENT_TOOL_FIELDS = [
	"name",
	"agent",
	"agent_code",
	"tool",
	"tool_code",
	"access_level",
	"requires_runtime_approval",
	"is_default_tool",
	"is_active",
	"notes",
]

# Reasonable cap so a compiled prompt (or this module's own callers) can
# never be handed an unbounded list — see build_agent_skills_block /
# build_agent_tools_block in ai_factory.ai_factory.prompts.
MAX_SKILLS_PER_AGENT = 20
MAX_TOOLS_PER_AGENT = 20


# ---------------------------------------------------------------------------
# Read helpers
# ---------------------------------------------------------------------------


def get_agent_skills(agent_code, verified_only=False):
	"""Active skills assigned to agent_code, each enriched with the skill's
	own name/category/level. Returns [] — never raises — if agent_code is
	missing, Disabled, Retired, or otherwise inactive (per spec: such agents
	have no assignable skills), or if it has no active assignments. A skill
	that's since been deactivated is silently excluded even if its
	assignment row is still marked active."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		return []

	filters = {"agent": agent["name"], "is_active": 1}
	if cint(verified_only):
		filters["is_verified"] = 1

	assignments = frappe.get_all(
		"AI Factory Agent Skill", filters=filters, fields=AGENT_SKILL_FIELDS, order_by="creation asc", limit=MAX_SKILLS_PER_AGENT
	)
	if not assignments:
		return assignments

	skills = {
		s.name: s
		for s in frappe.get_all(
			"AI Factory Skill",
			filters={"name": ["in", list({a.skill for a in assignments if a.skill})], "is_active": 1},
			fields=["name", "skill_name", "skill_category", "skill_level", "applies_to_agent_type"],
		)
	}

	enriched = []
	for a in assignments:
		skill = skills.get(a.skill)
		if not skill:
			continue
		a["skill_name"] = skill.skill_name
		a["skill_category"] = skill.skill_category
		a["skill_level"] = skill.skill_level
		a["applies_to_agent_type"] = skill.applies_to_agent_type
		enriched.append(a)
	return enriched


def get_agent_tools(agent_code, safe_only=True):
	"""Active tools assigned to agent_code, each enriched with the tool's own
	name/category/risk fields. safe_only=True (the default) excludes any
	tool that's destructive or not flagged runtime-safe — "Do not expose
	destructive tools as safe tools" — pass False to see the agent's full
	assigned toolset regardless (e.g. for the prompt compiler, which must
	show a destructive-but-assigned tool honestly, clearly labeled as
	approval-gated, rather than hiding it). Returns [] if agent_code is
	missing/inactive or has no active assignments; never raises."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		return []

	assignments = frappe.get_all(
		"AI Factory Agent Tool",
		filters={"agent": agent["name"], "is_active": 1},
		fields=AGENT_TOOL_FIELDS,
		order_by="creation asc",
		limit=MAX_TOOLS_PER_AGENT,
	)
	if not assignments:
		return assignments

	tool_filters = {"name": ["in", list({a.tool for a in assignments if a.tool})], "is_active": 1}
	if cint(safe_only):
		tool_filters["is_destructive"] = 0
		tool_filters["is_runtime_safe"] = 1

	tools = {
		t.name: t
		for t in frappe.get_all(
			"AI Factory Tool",
			filters=tool_filters,
			fields=["name", "tool_name", "tool_category", "risk_level", "requires_approval", "is_destructive", "is_runtime_safe"],
		)
	}

	enriched = []
	for a in assignments:
		tool = tools.get(a.tool)
		if not tool:
			continue
		a["tool_name"] = tool.tool_name
		a["tool_category"] = tool.tool_category
		a["risk_level"] = tool.risk_level
		a["requires_approval"] = tool.requires_approval
		a["is_destructive"] = tool.is_destructive
		a["is_runtime_safe"] = tool.is_runtime_safe
		enriched.append(a)
	return enriched


def agent_has_skill(agent_code, skill_code):
	"""True if agent_code has an active, active-skill assignment for
	skill_code. False for any missing/inactive agent or skill — never
	raises."""
	if not agent_code or not skill_code:
		return False
	return any(s.skill_code == skill_code for s in get_agent_skills(agent_code))


def agent_can_use_tool(agent_code, tool_code):
	"""True only if agent_code has an active assignment for tool_code AND
	that tool is active, non-destructive, and runtime-safe (i.e. it shows up
	in get_agent_tools(safe_only=True)) — the strict yes/no gate a caller
	should use before letting the runtime actually invoke something. Use
	get_agent_tools(agent_code, safe_only=False) instead if you need the
	agent's full assigned toolset (e.g. to display it, approval-gating
	clearly labeled, rather than to decide whether to run it)."""
	if not agent_code or not tool_code:
		return False
	return any(t.tool_code == tool_code for t in get_agent_tools(agent_code, safe_only=True))


def get_skills_tools_summary():
	"""Dashboard-facing rollup: total active skills/tools, how many distinct
	agents have at least one active skill assignment (agents_with_skills —
	what the main dashboard shows, since is_verified is never set by the
	default seed and a main-dashboard metric that's always 0 is actively
	misleading), how many distinct agents have at least one *verified*
	skill assignment (agents_with_verified_skills — kept for any future
	Agent-Management-specific view, not rendered on the main dashboard as
	of 15.1.11), and how many active high-risk tools require approval.
	Deliberately permission-agnostic (frappe.db.count/frappe.db.sql, not
	frappe.get_all) so these numbers stay accurate for any dashboard viewer
	without granting row-level read access to the underlying
	System-Manager-only registry doctypes — see module docstring."""
	agents_with_skills = frappe.db.sql(
		"""
		SELECT COUNT(DISTINCT agent) FROM `tabAI Factory Agent Skill`
		WHERE is_active = 1
		"""
	)[0][0]
	agents_with_verified_skills = frappe.db.sql(
		"""
		SELECT COUNT(DISTINCT agent) FROM `tabAI Factory Agent Skill`
		WHERE is_verified = 1 AND is_active = 1
		"""
	)[0][0]

	return {
		"total_active_skills": frappe.db.count("AI Factory Skill", {"is_active": 1}),
		"total_active_tools": frappe.db.count("AI Factory Tool", {"is_active": 1}),
		"agents_with_skills": agents_with_skills or 0,
		"agents_with_verified_skills": agents_with_verified_skills or 0,
		"high_risk_tools_requiring_approval": frappe.db.count(
			"AI Factory Tool", {"is_active": 1, "risk_level": ["in", ["High", "Critical"]], "requires_approval": 1}
		),
	}


# ---------------------------------------------------------------------------
# Write helpers
# ---------------------------------------------------------------------------


def assign_skill_to_agent(agent_code, skill_code, proficiency_level="Intermediate", is_primary_skill=False):
	"""Create (or reuse) agent_code's active assignment of skill_code. Only
	an active agent and an active skill can be assigned — either missing is
	logged (logs/ai_factory_skills.log) and skipped, returning None, never
	raised. Never creates a duplicate active assignment for the same
	(agent, skill) — returns the existing one's name instead."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		SKILLS_LOGGER.warning(
			"assign_skill_to_agent: agent_code=%s is missing, Disabled/Retired, or inactive — skipped.", agent_code
		)
		return None

	skill = frappe.db.get_value("AI Factory Skill", {"skill_code": skill_code, "is_active": 1}, "name")
	if not skill:
		SKILLS_LOGGER.warning("assign_skill_to_agent: skill_code=%s is missing or inactive — skipped.", skill_code)
		return None

	existing = frappe.db.exists("AI Factory Agent Skill", {"agent": agent["name"], "skill": skill, "is_active": 1})
	if existing:
		return existing

	try:
		doc = frappe.new_doc("AI Factory Agent Skill")
		doc.agent = agent["name"]
		doc.skill = skill
		doc.proficiency_level = proficiency_level
		doc.is_primary_skill = cint(is_primary_skill)
		doc.is_active = 1
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		SKILLS_LOGGER.error("assign_skill_to_agent failed for agent_code=%s, skill_code=%s: %s", agent_code, skill_code, traceback.format_exc()[:2000])
		return None

	SKILLS_LOGGER.info("Skill assigned: '%s' -> agent '%s' (proficiency=%s)", skill_code, agent_code, proficiency_level)
	return doc.name


def assign_tool_to_agent(agent_code, tool_code, access_level="Use", requires_runtime_approval=None):
	"""Create (or reuse) agent_code's active assignment of tool_code.
	requires_runtime_approval, if not explicitly given, is derived from the
	tool's own risk_level/is_destructive (High/Critical risk or a destructive
	tool always requires runtime approval — the same rule AI Factory Agent
	Tool's own validate() enforces, applied here too so a caller can't
	silently bypass it by omitting the flag). Only an active agent and an
	active tool can be assigned; either missing is logged and skipped,
	returning None, never raised. Never creates a duplicate active
	assignment for the same (agent, tool)."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		SKILLS_LOGGER.warning(
			"assign_tool_to_agent: agent_code=%s is missing, Disabled/Retired, or inactive — skipped.", agent_code
		)
		return None

	tool = frappe.db.get_value(
		"AI Factory Tool", {"tool_code": tool_code, "is_active": 1}, ["name", "risk_level", "is_destructive"], as_dict=True
	)
	if not tool:
		SKILLS_LOGGER.warning("assign_tool_to_agent: tool_code=%s is missing or inactive — skipped.", tool_code)
		return None

	if requires_runtime_approval is None:
		requires_runtime_approval = 1 if (tool.risk_level in ("High", "Critical") or cint(tool.is_destructive)) else 0

	existing = frappe.db.exists("AI Factory Agent Tool", {"agent": agent["name"], "tool": tool.name, "is_active": 1})
	if existing:
		return existing

	try:
		doc = frappe.new_doc("AI Factory Agent Tool")
		doc.agent = agent["name"]
		doc.tool = tool.name
		doc.access_level = access_level
		doc.requires_runtime_approval = cint(requires_runtime_approval)
		doc.is_active = 1
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		SKILLS_LOGGER.error("assign_tool_to_agent failed for agent_code=%s, tool_code=%s: %s", agent_code, tool_code, traceback.format_exc()[:2000])
		return None

	SKILLS_LOGGER.info("Tool assigned: '%s' -> agent '%s' (access_level=%s)", tool_code, agent_code, access_level)
	return doc.name


# ---------------------------------------------------------------------------
# 15.1.5 default skill/tool registry + agent assignments — created once by
# the seed_default_skills/seed_default_tools/seed_default_agent_skills_and_tools
# patches, never duplicated.
# ---------------------------------------------------------------------------

DEFAULT_SKILLS = [
	{
		"skill_code": "frappe_doctype_design",
		"skill_name": "Frappe DocType Design",
		"skill_category": "Frappe Framework",
		"skill_level": "Advanced",
		"applies_to_agent_type": "Engineering",
		"description": "Designing DocTypes, fields, links, and validation rules that fit Frappe's data model.",
	},
	{
		"skill_code": "frappe_python_backend",
		"skill_name": "Frappe Python Backend Development",
		"skill_category": "Backend Development",
		"skill_level": "Advanced",
		"applies_to_agent_type": "Engineering",
		"description": "Controller logic, hooks, patches, and whitelisted APIs in Frappe's Python layer.",
	},
	{
		"skill_code": "frappe_client_script",
		"skill_name": "Frappe Client Script & UI Scripting",
		"skill_category": "Frontend Development",
		"skill_level": "Intermediate",
		"applies_to_agent_type": "Engineering",
		"description": "Desk-side JS: client scripts, form events, and Frappe UI extension points.",
	},
	{
		"skill_code": "frappe_workspace_ui",
		"skill_name": "Frappe Workspace & Desk UI",
		"skill_category": "Frontend Development",
		"skill_level": "Intermediate",
		"applies_to_agent_type": "Engineering",
		"description": "Workspaces, pages, and other Desk UI surfaces.",
	},
	{
		"skill_code": "frappe_dashboard_report",
		"skill_name": "Frappe Dashboards & Reports",
		"skill_category": "Reporting",
		"skill_level": "Intermediate",
		"applies_to_agent_type": "Engineering",
		"description": "Query/script reports, dashboards, and charts built on Frappe's reporting tools.",
	},
	{
		"skill_code": "frappe_permission_model",
		"skill_name": "Frappe Permission Model",
		"skill_category": "Security",
		"skill_level": "Advanced",
		"applies_to_agent_type": "Engineering",
		"description": "Role/permission design, DocType-level access rules, and permission-safe query patterns.",
	},
	{
		"skill_code": "bench_migrate",
		"skill_name": "Bench Migrate Operations",
		"skill_category": "Deployment",
		"skill_level": "Intermediate",
		"applies_to_agent_type": "Operations",
		"description": "Running and troubleshooting bench migrate across sites/apps.",
	},
	{
		"skill_code": "bench_build",
		"skill_name": "Bench Build Operations",
		"skill_category": "Deployment",
		"skill_level": "Intermediate",
		"applies_to_agent_type": "Operations",
		"description": "Running and troubleshooting bench build asset compilation.",
	},
	{
		"skill_code": "app_installation",
		"skill_name": "App Installation & Setup",
		"skill_category": "Deployment",
		"skill_level": "Intermediate",
		"applies_to_agent_type": "Operations",
		"description": "Installing/provisioning Frappe apps onto a site safely.",
	},
	{
		"skill_code": "runtime_testing",
		"skill_name": "Runtime Testing",
		"skill_category": "Testing",
		"skill_level": "Advanced",
		"applies_to_agent_type": "QA",
		"description": "Writing and running tests against a live bench/site.",
	},
	{
		"skill_code": "code_review",
		"skill_name": "Code Review",
		"skill_category": "Review",
		"skill_level": "Advanced",
		"applies_to_agent_type": "QA",
		"description": "Reviewing code changes for correctness, style, and Frappe best practices.",
	},
	{
		"skill_code": "security_review",
		"skill_name": "Security Review",
		"skill_category": "Security",
		"skill_level": "Advanced",
		"applies_to_agent_type": "QA",
		"description": "Reviewing changes for security issues — permissions, injection risks, unsafe commands.",
	},
	{
		"skill_code": "deployment_readiness",
		"skill_name": "Deployment Readiness Assessment",
		"skill_category": "Deployment",
		"skill_level": "Advanced",
		"applies_to_agent_type": "Operations",
		"description": "Judging whether an execution is actually ready to deploy/install.",
	},
	{
		"skill_code": "audit_reporting",
		"skill_name": "Audit Reporting",
		"skill_category": "Knowledge",
		"skill_level": "Intermediate",
		"applies_to_agent_type": "Any",
		"description": "Producing and interpreting runtime audit reports and execution timelines.",
	},
	{
		"skill_code": "knowledge_capture",
		"skill_name": "Knowledge Capture",
		"skill_category": "Knowledge",
		"skill_level": "Intermediate",
		"applies_to_agent_type": "Knowledge",
		"description": "Capturing decisions, lessons, and reusable knowledge from an execution.",
	},
	{
		"skill_code": "project_coordination",
		"skill_name": "Project Coordination",
		"skill_category": "Project Management",
		"skill_level": "Intermediate",
		"applies_to_agent_type": "Any",
		"description": "Coordinating work across agents/roles for a project or execution.",
	},
]

# tool_code -> (tool_name, tool_category, description, command_pattern,
# risk_level, requires_approval, is_destructive). is_runtime_safe defaults to
# 1 for every one of these — they're all operations the existing Phase 1
# runtime already performs today (see ai_factory.ai_factory.runtime), none
# of them destructive.
DEFAULT_TOOLS = [
	{
		"tool_code": "claude_code_execution",
		"tool_name": "Claude Code Execution",
		"tool_category": "Claude Code",
		"description": "Invoke Claude Code to implement the requested changes inside the target app path.",
		"command_pattern": "claude --print <compiled prompt>",
		"risk_level": "Medium",
		"requires_approval": 0,
		"is_destructive": 0,
	},
	{
		"tool_code": "bench_new_app",
		"tool_name": "Bench New App",
		"tool_category": "Bench Command",
		"description": "Create a new Frappe app via bench new-app.",
		"command_pattern": "bench new-app <app_name>",
		"risk_level": "Medium",
		"requires_approval": 1,
		"is_destructive": 0,
	},
	{
		"tool_code": "bench_install_app",
		"tool_name": "Bench Install App",
		"tool_category": "Bench Command",
		"description": "Install an app onto a site via bench install-app.",
		"command_pattern": "bench --site <site> install-app <app_name>",
		"risk_level": "Medium",
		"requires_approval": 1,
		"is_destructive": 0,
	},
	{
		"tool_code": "bench_migrate",
		"tool_name": "Bench Migrate",
		"tool_category": "Migration",
		"description": "Run schema/data migrations for a site via bench migrate.",
		"command_pattern": "bench --site <site> migrate",
		"risk_level": "High",
		"requires_approval": 1,
		"is_destructive": 0,
	},
	{
		"tool_code": "bench_build",
		"tool_name": "Bench Build",
		"tool_category": "Build",
		"description": "Rebuild frontend assets via bench build.",
		"command_pattern": "bench build",
		"risk_level": "Medium",
		"requires_approval": 0,
		"is_destructive": 0,
	},
	{
		"tool_code": "frappe_clear_cache",
		"tool_name": "Frappe Clear Cache",
		"tool_category": "Bench Command",
		"description": "Clear a site's cache via bench clear-cache.",
		"command_pattern": "bench --site <site> clear-cache",
		"risk_level": "Low",
		"requires_approval": 0,
		"is_destructive": 0,
	},
	{
		"tool_code": "run_tests",
		"tool_name": "Run Tests",
		"tool_category": "Testing",
		"description": "Run the configured test command against the target app.",
		"command_pattern": "<configured test_command>",
		"risk_level": "Low",
		"requires_approval": 0,
		"is_destructive": 0,
	},
	{
		"tool_code": "file_change_capture",
		"tool_name": "File Change Capture",
		"tool_category": "Audit",
		"description": "Read-only git status/diff --stat capture of what changed in the target app.",
		"command_pattern": "git status / git diff --stat (read-only)",
		"risk_level": "Low",
		"requires_approval": 0,
		"is_destructive": 0,
	},
	{
		"tool_code": "runtime_audit",
		"tool_name": "Runtime Audit",
		"tool_category": "Audit",
		"description": "Generate/refresh the runtime audit report for an execution.",
		"command_pattern": "(no shell command — reads AI Runtime Audit Log / AI Execution Step records)",
		"risk_level": "Low",
		"requires_approval": 0,
		"is_destructive": 0,
	},
	{
		"tool_code": "git_status_read",
		"tool_name": "Git Status Read",
		"tool_category": "Git",
		"description": "Read-only git status check of the target app path.",
		"command_pattern": "git status (read-only)",
		"risk_level": "Low",
		"requires_approval": 0,
		"is_destructive": 0,
	},
	{
		"tool_code": "knowledge_memory_write",
		"tool_name": "Knowledge Memory Write",
		"tool_category": "Knowledge",
		"description": "Create AI Factory Agent Memory records capturing execution lessons.",
		"command_pattern": "(no shell command — writes AI Factory Agent Memory records)",
		"risk_level": "Low",
		"requires_approval": 0,
		"is_destructive": 0,
	},
]

# agent_code -> [skill_code, ...] / [tool_code, ...] — see spec section 10.
# Deliberately not exhaustive over every 15.1.0 default agent (e.g.
# solution_architect isn't listed there) — only what was actually specified.
DEFAULT_AGENT_SKILLS = {
	"ai_cto_agent": ["project_coordination", "audit_reporting"],
	"frappe_backend_engineer": ["frappe_doctype_design", "frappe_python_backend", "frappe_permission_model"],
	"frontend_ui_engineer": ["frappe_client_script", "frappe_workspace_ui"],
	"report_dashboard_engineer": ["frappe_dashboard_report"],
	"review_test_agent": ["runtime_testing", "code_review", "security_review"],
	"deployment_agent": ["bench_migrate", "bench_build", "app_installation", "deployment_readiness"],
	"knowledge_engineer": ["knowledge_capture", "audit_reporting"],
	"work_order_manager": ["project_coordination", "audit_reporting"],
}

DEFAULT_AGENT_TOOLS = {
	"ai_cto_agent": ["runtime_audit", "git_status_read"],
	"frappe_backend_engineer": ["claude_code_execution", "file_change_capture"],
	"frontend_ui_engineer": ["claude_code_execution", "bench_build", "file_change_capture"],
	"report_dashboard_engineer": ["claude_code_execution", "file_change_capture"],
	"review_test_agent": ["run_tests", "runtime_audit", "git_status_read"],
	"deployment_agent": ["bench_install_app", "bench_migrate", "bench_build", "frappe_clear_cache", "runtime_audit"],
	"knowledge_engineer": ["knowledge_memory_write", "runtime_audit"],
	"work_order_manager": ["runtime_audit", "git_status_read"],
}


def seed_default_skills():
	"""Create the default AI Factory Skill records if missing. Idempotent —
	a skill_code that already exists is left completely untouched (never
	re-created, never overwritten)."""
	created = []

	for skill in DEFAULT_SKILLS:
		if frappe.db.exists("AI Factory Skill", skill["skill_code"]):
			continue

		doc = frappe.new_doc("AI Factory Skill")
		doc.update(skill)
		doc.is_active = 1
		doc.insert(ignore_permissions=True)
		created.append(skill["skill_code"])

	if created:
		frappe.db.commit()
		SKILLS_LOGGER.info("Seeded default AI Factory Skills: %s", ", ".join(created))
	else:
		SKILLS_LOGGER.info("Default AI Factory Skills already present — nothing to seed.")

	return created


def seed_default_tools():
	"""Create the default AI Factory Tool records if missing. Idempotent —
	a tool_code that already exists is left completely untouched (never
	re-created, never overwritten)."""
	created = []

	for tool in DEFAULT_TOOLS:
		if frappe.db.exists("AI Factory Tool", tool["tool_code"]):
			continue

		doc = frappe.new_doc("AI Factory Tool")
		doc.update(tool)
		doc.is_runtime_safe = 1
		doc.is_active = 1
		doc.insert(ignore_permissions=True)
		created.append(tool["tool_code"])

	if created:
		frappe.db.commit()
		SKILLS_LOGGER.info("Seeded default AI Factory Tools: %s", ", ".join(created))
	else:
		SKILLS_LOGGER.info("Default AI Factory Tools already present — nothing to seed.")

	return created


def seed_default_agent_skills():
	"""Assign the default skills to the default agents (spec section 10).
	Idempotent — delegates to assign_skill_to_agent, which never creates a
	duplicate active assignment. Skips (logs, doesn't fail the migrate) any
	agent_code/skill_code that isn't there yet."""
	created = []
	for agent_code, skill_codes in DEFAULT_AGENT_SKILLS.items():
		for skill_code in skill_codes:
			name = assign_skill_to_agent(agent_code, skill_code)
			if name:
				created.append(name)
	return created


def seed_default_agent_tools():
	"""Assign the default tools to the default agents (spec section 10).
	Idempotent — delegates to assign_tool_to_agent, which never creates a
	duplicate active assignment. Skips (logs, doesn't fail the migrate) any
	agent_code/tool_code that isn't there yet."""
	created = []
	for agent_code, tool_codes in DEFAULT_AGENT_TOOLS.items():
		for tool_code in tool_codes:
			name = assign_tool_to_agent(agent_code, tool_code)
			if name:
				created.append(name)
	return created
