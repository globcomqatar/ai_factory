# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Roadmap Runner Foundation (v15.2.0 / Phase 2.2).

Stores and tracks AI Factory's own internal development roadmap — phases
and builds, plus lightweight progress/next-build helpers. This module
deliberately does not execute Claude Code, generate prompts, or replace the
existing CEO Command pipeline (ai_factory.ai_factory.runtime); it is a
tracking foundation that future builds (15.2.1 AI CTO Planning Engine,
15.2.2 Autonomous Build Controller) will read from.

Every write goes through run_with_deadlock_retry (same convention as
runtime.py) and every meaningful lifecycle event is recorded in the AI
Runtime Audit Log via the shared create_audit_log helper — imported lazily
to avoid a circular import (runtime.py is the larger, older module; this
module depends on it, not the other way around)."""

import logging

import frappe
from frappe.utils import cint, flt, now_datetime

from ai_factory.utils.db_retry import run_with_deadlock_retry

ROADMAP_LOGGER = frappe.logger("ai_factory_roadmap", allow_site=True)
ROADMAP_LOGGER.setLevel(logging.INFO)

MASTER_ROADMAP_CODE = "ai_factory_v15_master_roadmap"

ROADMAP_FIELDS = [
	"name",
	"roadmap_name",
	"roadmap_code",
	"roadmap_type",
	"status",
	"automation_mode",
	"start_version",
	"target_version",
	"current_version",
	"active_phase",
	"active_build",
	"total_phases",
	"completed_phases",
	"total_builds",
	"completed_builds",
	"progress_percent",
	"is_active",
]

BUILD_FIELDS = [
	"name",
	"roadmap",
	"phase",
	"build_version",
	"build_title",
	"build_code",
	"status",
	"approval_policy",
	"automation_mode",
	"default_division",
	"primary_agent",
	"estimated_complexity",
	"dependency_versions",
	"sequence",
	"started_at",
	"completed_at",
	"last_execution_id",
	"is_active",
]


def _p(text):
	return f"<p>{text}</p>"


def _ul(items):
	return "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>"


def _audit(event_type, message, details=None):
	"""Never raises — audit logging must not be able to break roadmap
	tracking. ai_command is always None here (these are roadmap-level
	events, not tied to one AI Command execution)."""
	try:
		from ai_factory.ai_factory.runtime import create_audit_log

		create_audit_log(None, event_type, message, event_details=details)
	except Exception:
		ROADMAP_LOGGER.exception("Failed to write roadmap audit log: %s", message)


# ---------------------------------------------------------------------------
# Master roadmap seed data
# ---------------------------------------------------------------------------

MASTER_ROADMAP_SEED = {
	"roadmap_name": "AI Software Factory v15 Master Roadmap",
	"roadmap_code": MASTER_ROADMAP_CODE,
	"roadmap_type": "Factory Development",
	"official_description": _p(
		"AI Software Factory v15 is an autonomous software development platform specialized for "
		"building, testing, reviewing, and deploying Frappe/ERPNext and ERPCloud applications."
	),
	"description": _p(
		"Internal, trackable record of AI Factory's own remaining development roadmap — phases and "
		"builds, tracked from Phase 1 (Runtime MVP) through Phase 2.9 (Knowledge Engine & Factory OS "
		"Preparation). Storage and tracking only; this roadmap does not execute Claude Code, generate "
		"prompts, or replace the existing CEO Command pipeline."
	),
	"start_version": "15.0.1",
	"target_version": "15.9.5",
	"current_version": "15.2.0",
	"status": "Active",
	"automation_mode": "Manual",
	"is_active": 1,
}

# Each phase dict's "builds" list is flattened by _seed_master_roadmap() —
# phase_code links a build to its parent phase; roadmap/phase Link fields
# are resolved to real doc names at seed time, not stored here.
PHASE_SEED = [
	{
		"phase_code": "phase_1",
		"phase_title": "Phase 1 — Runtime MVP",
		"phase_number": "1",
		"status": "Completed",
		"objective": _p(
			"Stand up the baseline AI Factory runtime: CEO Command intake, AI CTO planning, "
			"controlled Claude Code execution, test/build/migrate pipeline, and the live dashboard."
		),
		"description": _p(
			"Delivered the AI Command / AI Execution Step data model, the full development pipeline "
			"(runtime.py), the frontend validation checklist, runtime health checks, and MVP "
			"acceptance tracking."
		),
		"start_version": "15.0.1",
		"end_version": "15.0.17",
		"depends_on_phase": "",
		"default_automation_mode": "Manual",
		"sequence": 1,
		"builds": [],
	},
	{
		"phase_code": "phase_2_1",
		"phase_title": "Phase 2.1 — Agent Architecture",
		"phase_number": "2.1",
		"status": "Completed",
		"objective": _p(
			"Build the AI Factory Agent org chart and everything needed to assign, prompt, remember, "
			"measure, and certify agents."
		),
		"description": _p(
			"Delivered Agent Architecture, Assignment, Prompt Compiler, Role-Based Execution, Memory, "
			"Skills/Tools, KPIs, Handoffs, Learning/Specialization, Certification, and Role Profiles."
		),
		"start_version": "15.1.0",
		"end_version": "15.1.12",
		"depends_on_phase": "phase_1",
		"default_automation_mode": "Manual",
		"sequence": 2,
		"builds": [
			{
				"build_version": "15.1.0",
				"build_code": "build_15_1_0",
				"build_title": "Agent Architecture Foundation",
				"status": "Completed",
				"objective": _p(
					"Establish the AI Factory Agent data model as the org-chart foundation for "
					"role-based execution."
				),
				"description": _p(
					"Introduced the AI Factory Agent DocType (identity, division, authority level, "
					"tool access, permissions, prompts) and seeded the default 9-agent org chart."
				),
				"business_value": _p(
					"Gives every later Phase 2 capability a stable, addressable set of roles to "
					"assign, prompt, and measure instead of ad hoc actors."
				),
				"approval_policy": "Auto",
				"default_division": "Architecture Division",
				"primary_agent": "solution_architect",
				"supporting_agents": "ai_cto_agent",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul([
					"AI Factory Agent DocType exists with identity/authority/tool/permission fields",
					"Default 9-agent org chart seeded idempotently",
				]),
				"validation_checklist": _ul([
					"bench migrate succeeds",
					"Agent list shows 9 seeded agents",
					"Re-running the seed patch does not duplicate agents",
				]),
				"dependency_versions": "",
				"sequence": 1,
			},
			{
				"build_version": "15.1.1",
				"build_code": "build_15_1_1",
				"build_title": "Agent Assignment Foundation",
				"status": "Completed",
				"objective": _p("Track which agent is assigned to which execution and in what role."),
				"description": _p(
					"Added AI Factory Agent Assignment, linking an AI Command execution to an agent, "
					"role_in_execution, and assignment_status."
				),
				"business_value": _p(
					"Makes agent involvement in a run auditable and visible on the dashboard instead "
					"of implicit in log text."
				),
				"approval_policy": "Auto",
				"default_division": "PMO Division",
				"primary_agent": "work_order_manager",
				"supporting_agents": "frappe_backend_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul([
					"AI Factory Agent Assignment DocType exists",
					"Assignments created per execution and shown on the dashboard",
				]),
				"validation_checklist": _ul([
					"Dashboard Agent Assignments card renders",
					"Assignment status updates as the pipeline progresses",
				]),
				"dependency_versions": "15.1.0",
				"sequence": 2,
			},
			{
				"build_version": "15.1.2",
				"build_code": "build_15_1_2",
				"build_title": "Agent Prompt Compiler Foundation",
				"status": "Completed",
				"objective": _p(
					"Compile an agent's identity, permissions, and guidelines into a single prompt "
					"Claude Code can execute against."
				),
				"description": _p(
					"Added AI Factory Prompt Template and compile_agent_prompt, merging an agent's "
					"system_prompt/frappe_guidelines/execution rules with a template for a given "
					"development task."
				),
				"business_value": _p(
					"Replaces one flat hardcoded prompt with role-specific prompts, so different "
					"agents can be held to different standards."
				),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul([
					"AI Factory Prompt Template DocType exists",
					"compile_agent_prompt produces a merged prompt for a given agent_code",
				]),
				"validation_checklist": _ul([
					"Preview Compiled Prompt button on the Agent form returns a non-empty prompt",
					"Runtime's strict safety rules are still always appended",
				]),
				"dependency_versions": "15.1.1",
				"sequence": 3,
			},
			{
				"build_version": "15.1.3",
				"build_code": "build_15_1_3",
				"build_title": "Role-Based Claude Code Execution",
				"status": "Completed",
				"objective": _p(
					"Have the runtime actually select and prompt a real agent instead of a flat "
					"template."
				),
				"description": _p(
					"run_controlled_development now selects a Builder agent via "
					"select_claude_code_agent_code and sends Claude the role-based compiled prompt "
					"from 15.1.2."
				),
				"business_value": _p(
					"Execution quality and behavior are now tied to a specific, auditable agent "
					"identity, not an anonymous template."
				),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"supporting_agents": "frontend_ui_engineer,report_dashboard_engineer",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul([
					"Claude Code Agent step uses compile_agent_prompt output",
					"A prompt-compilation failure fails the step with a friendly message, never a "
					"raw traceback",
				]),
				"validation_checklist": _ul([
					"Full Pipeline execution completes using a role-based prompt",
					"No change to execution modes or other pipeline stages",
				]),
				"dependency_versions": "15.1.2",
				"sequence": 4,
			},
			{
				"build_version": "15.1.4",
				"build_code": "build_15_1_4",
				"build_title": "Agent Memory & Runtime Context",
				"status": "Completed",
				"objective": _p("Let an execution leave a durable memory of what happened for future context."),
				"description": _p(
					"Added AI Factory Agent Memory; every execution (re)creates its own memory record "
					"at the finish line."
				),
				"business_value": _p(
					"Future planning/orchestration can draw on real execution history instead of "
					"starting from zero every time."
				),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul([
					"AI Factory Agent Memory DocType exists",
					"A memory record is created/refreshed at the end of every execution",
				]),
				"validation_checklist": _ul([
					"Dashboard Agent Memory card shows the 5 latest active memories",
					"Re-running an execution refreshes rather than duplicates its memory record",
				]),
				"dependency_versions": "15.1.3",
				"sequence": 5,
			},
			{
				"build_version": "15.1.5",
				"build_code": "build_15_1_5",
				"build_title": "Agent Skills & Tool Registry",
				"status": "Completed",
				"objective": _p(
					"Give agents an explicit, queryable registry of skills and tools instead of "
					"free-text allowed_tools/blocked_tools only."
				),
				"description": _p(
					"Added AI Factory Skill and AI Factory Tool, plus per-agent skill/tool assignment "
					"and a rolled-up summary."
				),
				"business_value": _p(
					"Makes 'what can this agent actually do' answerable by a query instead of reading "
					"prose fields."
				),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"supporting_agents": "knowledge_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul([
					"AI Factory Skill and AI Factory Tool DocTypes exist",
					"Default skills/tools seeded and assignable to agents",
				]),
				"validation_checklist": _ul([
					"Dashboard Agent Skills & Tools card shows non-zero counts",
					"High-risk tools are flagged as requiring approval",
				]),
				"dependency_versions": "15.1.4",
				"sequence": 6,
			},
			{
				"build_version": "15.1.6",
				"build_code": "build_15_1_6",
				"build_title": "Agent Performance & KPIs",
				"status": "Completed",
				"objective": _p("Measure agent reliability over time instead of only showing the current execution."),
				"description": _p(
					"Added AI Factory Agent KPI with success-rate/reliability tracking and a "
					"rolled-up performance summary."
				),
				"business_value": _p(
					"Surfaces which agents are dependable and which need attention before they're "
					"trusted with more autonomy."
				),
				"approval_policy": "Auto",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul([
					"AI Factory Agent KPI DocType exists",
					"get_agent_performance_summary returns top performers and agents needing attention",
				]),
				"validation_checklist": _ul([
					"Dashboard Agent Performance card renders success rate and completed/failed counts",
					"KPI updates after each execution",
				]),
				"dependency_versions": "15.1.5",
				"sequence": 7,
			},
			{
				"build_version": "15.1.7",
				"build_code": "build_15_1_7",
				"build_title": "Agent Collaboration & Handoffs",
				"status": "Completed",
				"objective": _p("Let one agent hand work off to another with a recorded, trackable handoff."),
				"description": _p(
					"Added AI Factory Agent Handoff (Draft/Sent/Accepted/Rejected/Completed/Blocked/"
					"Cancelled lifecycle)."
				),
				"business_value": _p(
					"Lays the groundwork for multi-agent collaboration instead of every execution "
					"being handled by one agent alone."
				),
				"approval_policy": "Auto",
				"default_division": "PMO Division",
				"primary_agent": "work_order_manager",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul([
					"AI Factory Agent Handoff DocType exists with a defined status lifecycle",
					"get_recent_handoffs returns the latest active handoffs",
				]),
				"validation_checklist": _ul([
					"Dashboard Agent Handoffs card renders",
					"View Handoff Inbox button on the Agent form returns a per-agent summary",
				]),
				"dependency_versions": "15.1.6",
				"sequence": 8,
			},
			{
				"build_version": "15.1.8",
				"build_code": "build_15_1_8",
				"build_title": "Agent Learning & Specialization",
				"status": "Completed",
				"objective": _p("Track what an agent is getting better (or worse) at over repeated executions."),
				"description": _p(
					"Added AI Factory Agent Specialization and AI Factory Agent Learning Event, plus "
					"a specialization dashboard summary."
				),
				"business_value": _p(
					"Moves agents from static role definitions toward measurable, evolving "
					"specialization."
				),
				"approval_policy": "Auto",
				"default_division": "Knowledge Division",
				"primary_agent": "knowledge_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul([
					"AI Factory Agent Specialization and Learning Event DocTypes exist",
					"get_specialization_dashboard_summary returns top/improved/low-confidence agents",
				]),
				"validation_checklist": _ul([
					"Dashboard Agent Learning & Specialization card renders",
					"View Specialization Summary button returns per-agent detail",
				]),
				"dependency_versions": "15.1.7",
				"sequence": 9,
			},
			{
				"build_version": "15.1.9",
				"build_code": "build_15_1_9",
				"build_title": "Agent Certification & Readiness",
				"status": "Completed",
				"objective": _p(
					"Formally certify that an agent is ready for its assigned authority level before "
					"it's trusted with real work."
				),
				"description": _p(
					"Added AI Factory Agent Certification and AI Factory Agent Readiness Check, plus "
					"an hourly expiry sweep for lapsed certifications."
				),
				"business_value": _p(
					"Turns 'is this agent safe to use' into an explicit, auditable gate instead of an "
					"assumption."
				),
				"approval_policy": "Auto",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul([
					"AI Factory Agent Certification and Readiness Check DocTypes exist",
					"expire_old_certifications runs hourly and only ever moves expired records to "
					"Expired",
				]),
				"validation_checklist": _ul([
					"Run Readiness Check / Certify Agent buttons work end-to-end",
					"Dashboard Agent Certification & Readiness card renders certification counts",
				]),
				"dependency_versions": "15.1.8",
				"sequence": 10,
			},
			{
				"build_version": "15.1.10",
				"build_code": "build_15_1_10",
				"build_title": "Agent Role Profiles & Professional Identity",
				"status": "Completed",
				"objective": _p("Give every agent a complete, presentable professional identity, not just a functional record."),
				"description": _p(
					"Added default role-profile application (apply_default_agent_role_profiles) "
					"filling in job_title/description/responsibilities/guidelines for the seeded org "
					"chart, plus a completeness summary."
				),
				"business_value": _p(
					"Makes the Agent org chart legible to a human reviewer (e.g. the CEO) at a glance, "
					"not just to the runtime."
				),
				"approval_policy": "Auto",
				"default_division": "Architecture Division",
				"primary_agent": "solution_architect",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul([
					"Default role profiles applied to all seeded agents without overwriting manual "
					"edits",
					"get_role_profile_dashboard_summary reports completeness",
				]),
				"validation_checklist": _ul([
					"Apply Default Role Profile / Force Refresh Role Profile buttons work",
					"Dashboard Agent Role Profiles card renders",
				]),
				"dependency_versions": "15.1.9",
				"sequence": 11,
			},
			{
				"build_version": "15.1.11",
				"build_code": "build_15_1_11",
				"build_title": "Agent Certification Dashboard Cleanup",
				"status": "Completed",
				"objective": _p("Fix misleading zeros in the Agent Certification & Readiness dashboard summary."),
				"description": _p(
					"certified_count now counts both Certified and Certified with Conditions; added "
					"active_agents_count and agents_needing_attention_count; agents_with_skills added "
					"alongside agents_with_verified_skills."
				),
				"business_value": _p(
					"Prevents the dashboard from looking broken (0/0/3) when the underlying "
					"certification data is actually fine."
				),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "report_dashboard_engineer",
				"estimated_complexity": "Low",
				"acceptance_criteria": _ul([
					"Certified count reflects real seed data (6, not 0)",
					"No dashboard layout change, only corrected metrics",
				]),
				"validation_checklist": _ul([
					"Dashboard Agent Certification & Readiness card shows a non-zero certified count",
					"No regression in the Agent Skills & Tools card",
				]),
				"dependency_versions": "15.1.10",
				"sequence": 12,
			},
			{
				"build_version": "15.1.12",
				"build_code": "build_15_1_12",
				"build_title": "Agent Form Button Cleanup",
				"status": "Completed",
				"objective": _p("Make the AI Factory Agent form's 8 header actions usable instead of a flat wall of buttons."),
				"description": _p(
					"Grouped the 8 existing form actions into 5 dropdown menus (Prompt/Performance/"
					"Workflow/Certification/Admin); Certification/Admin gated to System Manager "
					"client-side; fixed duplicate buttons on refresh."
				),
				"business_value": _p(
					"Improves day-to-day usability of Agent Management without touching any backend "
					"method or DocType."
				),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "frontend_ui_engineer",
				"estimated_complexity": "Low",
				"acceptance_criteria": _ul([
					"All 8 existing actions still call the same whitelisted methods with the same "
					"arguments",
					"No duplicate buttons appear after repeated refresh/save",
				]),
				"validation_checklist": _ul([
					"Every grouped button opens its existing dialog correctly",
					"Certification/Admin groups hidden for non-System-Manager users",
				]),
				"dependency_versions": "15.1.11",
				"sequence": 13,
			},
		],
	},
	{
		"phase_code": "phase_2_2",
		"phase_title": "Phase 2.2 — Minimum Viable Automation",
		"phase_number": "2.2",
		"status": "Completed",
		"objective": _p(
			"Give AI Factory an internal, trackable roadmap and the foundation for AI CTO automatic "
			"planning and a future autonomous build controller."
		),
		"description": _p(
			"Starts with the Roadmap Runner (storage/tracking only), followed by the AI CTO Planning "
			"Engine and Autonomous Build Controller foundations."
		),
		"start_version": "15.2.0",
		"end_version": "15.2.2",
		"depends_on_phase": "phase_2_1",
		"default_automation_mode": "Manual",
		"sequence": 3,
		"builds": [
			{
				"build_version": "15.2.0",
				"build_code": "build_15_2_0",
				"build_title": "Roadmap Runner",
				"status": "Completed",
				"objective": _p("Give AI Factory an internal, trackable record of its own remaining roadmap."),
				"description": _p(
					"Added AI Factory Roadmap / Roadmap Phase / Roadmap Build DocTypes, tracking/"
					"progress helpers, master roadmap seed, and an Automation Mode field foundation "
					"in the Command Center."
				),
				"business_value": _p(
					"Lets the factory (and its CEO) see what's built, what's next, and what's blocked "
					"without reading changelog files."
				),
				"approval_policy": "CEO Approval Required",
				"default_division": "Architecture Division",
				"primary_agent": "solution_architect",
				"supporting_agents": "ai_cto_agent",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul([
					"AI Factory Roadmap/Phase/Build DocTypes exist",
					"Master roadmap seeded idempotently with Phase 1/2.1 marked Completed",
					"Helpers never execute Claude Code",
				]),
				"validation_checklist": _ul([
					"bench migrate succeeds",
					"get_next_roadmap_build returns 15.2.1 after this build completes",
					"Existing Command Center/Dashboard/execution pipeline unchanged",
				]),
				"dependency_versions": "15.1.12",
				"sequence": 14,
			},
			{
				"build_version": "15.2.1",
				"build_code": "build_15_2_1",
				"build_title": "AI CTO Planning Engine",
				"status": "Completed",
				"objective": _p(
					"Let the AI CTO agent read the roadmap and draft a plan for the next build, "
					"instead of planning only from a freehand CEO Command."
				),
				"description": _p(
					"Planned scope: generate an AI CTO Plan seeded from the next roadmap build's "
					"objective/acceptance criteria, still requiring a human to trigger execution."
				),
				"business_value": _p(
					"Moves planning from purely reactive (CEO types a command) to roadmap-aware, "
					"without removing human control over what actually runs."
				),
				"approval_policy": "CEO Approval Required",
				"default_division": "Executive Office",
				"primary_agent": "ai_cto_agent",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul([
					"AI CTO plan generation can read from AI Factory Roadmap Build",
					"No automatic execution introduced",
				]),
				"validation_checklist": _ul([
					"Plan generation references the correct next build",
					"Existing CEO Command flow keeps working unmodified",
				]),
				"dependency_versions": "15.2.0",
				"sequence": 15,
			},
			{
				"build_version": "15.2.2",
				"build_code": "build_15_2_2",
				"build_title": "Autonomous Build Controller",
				"status": "Completed",
				"objective": _p(
					"Provide the controller that will eventually run a roadmap build end-to-end "
					"under Semi-Autonomous/Autonomous mode."
				),
				"description": _p(
					"Planned scope: a controller that reads get_next_roadmap_build, respects "
					"approval_policy/automation_mode, and calls the existing execution pipeline — "
					"gated off by default."
				),
				"business_value": _p(
					"The last foundation piece before AI Factory can safely run its own roadmap "
					"builds under supervision."
				),
				"approval_policy": "CEO Approval Required",
				"default_division": "Operations Division",
				"primary_agent": "deployment_agent",
				"estimated_complexity": "Critical",
				"acceptance_criteria": _ul([
					"Controller never runs unless automation_mode explicitly allows it",
					"Every controller-triggered run still passes through the existing "
					"approval/audit trail",
				]),
				"validation_checklist": _ul([
					"Manual mode behavior is provably unchanged",
					"Dry-run of the controller logic against a completed build is inert",
				]),
				"dependency_versions": "15.2.1",
				"sequence": 16,
			},
		],
	},
	{
		"phase_code": "phase_2_3",
		"phase_title": "Phase 2.3 — Project Registry",
		"phase_number": "2.3",
		"status": "Pending",
		"objective": _p("Track every project/app AI Factory builds or operates against as a first-class registry record."),
		"description": _p(
			"Suggested scope: registry foundation, lifecycle/status, environment & app mapping, "
			"settings/runtime configuration, and health summary."
		),
		"start_version": "15.3.0",
		"end_version": "15.3.4",
		"depends_on_phase": "phase_2_2",
		"default_automation_mode": "Manual",
		"sequence": 4,
		"builds": [
			{
				"build_version": "15.3.0",
				"build_code": "build_15_3_0",
				"build_title": "Project Registry Foundation",
				"status": "Pending",
				"objective": _p(
					"Track every project/app AI Factory builds or operates against as a first-class "
					"registry record instead of a free-text project_app string."
				),
				"description": _p("Planned scope: an AI Factory Project Registry DocType recording app identity, repo, environment, and status."),
				"business_value": _p("Removes the current reliance on a free-text app name for every AI Command, enabling per-project settings and history."),
				"approval_policy": "CEO Approval Required",
				"default_division": "Architecture Division",
				"primary_agent": "solution_architect",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Project Registry DocType exists", "Existing AI Command project_app values map cleanly onto registry records"]),
				"validation_checklist": _ul(["bench migrate succeeds", "No change to existing AI Command records"]),
				"dependency_versions": "15.2.2",
				"sequence": 17,
			},
			{
				"build_version": "15.3.1",
				"build_code": "build_15_3_1",
				"build_title": "Project Lifecycle & Status",
				"status": "Pending",
				"objective": _p("Give each registered project an explicit lifecycle (e.g. Planning/Active/Paused/Retired)."),
				"description": _p("Planned scope: status field + transition rules on the Project Registry record."),
				"business_value": _p("Makes it clear which projects AI Factory should currently be building against versus dormant ones."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "PMO Division",
				"primary_agent": "work_order_manager",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Status field with a defined set of transitions", "Retired projects excluded from active project selectors"]),
				"validation_checklist": _ul(["Status transitions validated in the controller", "Command Center project selector respects status"]),
				"dependency_versions": "15.3.0",
				"sequence": 18,
			},
			{
				"build_version": "15.3.2",
				"build_code": "build_15_3_2",
				"build_title": "Project Environment & App Mapping",
				"status": "Pending",
				"objective": _p("Map a registered project to its concrete bench app(s) and environment."),
				"description": _p("Planned scope: link Project Registry records to installed apps and site/bench paths."),
				"business_value": _p("Lets the runtime resolve 'which app/site does this project mean' from the registry instead of guessing."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Project Registry links to one or more apps", "Resolution helper returns a concrete app/site for a given project"]),
				"validation_checklist": _ul(["Mapping resolves correctly for at least one seeded/test project", "No change to ensure_project_app's existing behavior"]),
				"dependency_versions": "15.3.1",
				"sequence": 19,
			},
			{
				"build_version": "15.3.3",
				"build_code": "build_15_3_3",
				"build_title": "Project Settings & Runtime Configuration",
				"status": "Pending",
				"objective": _p("Allow per-project overrides of runtime settings instead of one global AI Factory Settings for every project."),
				"description": _p("Planned scope: per-project override fields layered on top of AI Factory Settings' global defaults."),
				"business_value": _p("Different projects (e.g. a customer project vs. internal factory development) can have different safety/execution defaults."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Per-project settings override global defaults when present", "Falls back to AI Factory Settings when not overridden"]),
				"validation_checklist": _ul(["Override resolution order documented and tested", "No regression to existing global settings behavior"]),
				"dependency_versions": "15.3.2",
				"sequence": 20,
			},
			{
				"build_version": "15.3.4",
				"build_code": "build_15_3_4",
				"build_title": "Project Health Summary",
				"status": "Pending",
				"objective": _p("Give each project a rolled-up health indicator (last execution result, open issues, staleness)."),
				"description": _p("Planned scope: a summary helper + dashboard card, following the same rolled-up-counts-only convention as existing summary cards."),
				"business_value": _p("Lets the CEO see project health at a glance instead of digging through AI Command history per project."),
				"approval_policy": "Auto",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "Low",
				"acceptance_criteria": _ul(["Health summary helper returns a rolled-up status per project", "No raw per-execution listing exposed beyond existing permissions"]),
				"validation_checklist": _ul(["Dashboard card renders without error for zero and non-zero projects", "No change to existing dashboard cards"]),
				"dependency_versions": "15.3.3",
				"sequence": 21,
			},
		],
	},
	{
		"phase_code": "phase_2_4",
		"phase_title": "Phase 2.4 — Work Order Engine",
		"phase_number": "2.4",
		"status": "Pending",
		"objective": _p("Break a CEO Command down into individually trackable, assignable units of work."),
		"description": _p(
			"Suggested scope: work order foundation, types & templates, assignment, status lifecycle, "
			"dashboard, and audit integration."
		),
		"start_version": "15.4.0",
		"end_version": "15.4.5",
		"depends_on_phase": "phase_2_3",
		"default_automation_mode": "Manual",
		"sequence": 5,
		"builds": [
			{
				"build_version": "15.4.0",
				"build_code": "build_15_4_0",
				"build_title": "Work Order Foundation",
				"status": "Pending",
				"objective": _p("Break a CEO Command down into individually trackable units of work instead of one monolithic execution."),
				"description": _p("Planned scope: an AI Factory Work Order DocType representing one discrete unit of work under an execution."),
				"business_value": _p("Enables partial progress, retries, and reporting at the work-item level instead of only at the whole-command level."),
				"approval_policy": "CEO Approval Required",
				"default_division": "Architecture Division",
				"primary_agent": "solution_architect",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Work Order DocType exists and links to AI Command", "No change to how AI Command itself executes today"]),
				"validation_checklist": _ul(["bench migrate succeeds", "Work Orders are creatable without affecting existing executions"]),
				"dependency_versions": "15.3.4",
				"sequence": 22,
			},
			{
				"build_version": "15.4.1",
				"build_code": "build_15_4_1",
				"build_title": "Work Order Types & Templates",
				"status": "Pending",
				"objective": _p("Classify Work Orders by type (feature/bugfix/review/deployment/etc.) with reusable templates."),
				"description": _p("Planned scope: Work Order Type + Template DocTypes, mirroring the AI Factory Prompt Template pattern."),
				"business_value": _p("Consistent structure across similar work instead of every Work Order being freeform."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "PMO Division",
				"primary_agent": "work_order_manager",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Work Order Type/Template DocTypes exist", "A template can pre-fill a new Work Order's fields"]),
				"validation_checklist": _ul(["Template application is idempotent", "No required field left unpopulated by a template"]),
				"dependency_versions": "15.4.0",
				"sequence": 23,
			},
			{
				"build_version": "15.4.2",
				"build_code": "build_15_4_2",
				"build_title": "Work Order Assignment",
				"status": "Pending",
				"objective": _p("Assign a Work Order to a specific agent, reusing the Agent Assignment pattern from Phase 2.1."),
				"description": _p("Planned scope: link Work Order to AI Factory Agent Assignment records."),
				"business_value": _p("Extends the existing, already-built assignment tracking down to the work-order level."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "PMO Division",
				"primary_agent": "work_order_manager",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Work Order can carry one or more agent assignments", "Reuses AI Factory Agent Assignment rather than duplicating it"]),
				"validation_checklist": _ul(["Assignment status visible from the Work Order", "No duplicate assignment records created"]),
				"dependency_versions": "15.4.1",
				"sequence": 24,
			},
			{
				"build_version": "15.4.3",
				"build_code": "build_15_4_3",
				"build_title": "Work Order Status Lifecycle",
				"status": "Pending",
				"objective": _p("Give Work Orders an explicit, validated status lifecycle."),
				"description": _p(
					"Planned scope: status field (Draft/Ready/In Progress/Blocked/Completed/Failed/"
					"Cancelled) with transition validation in the controller."
				),
				"business_value": _p("Prevents Work Orders from silently sitting in an ambiguous state."),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Status transitions are validated, not freeform", "Invalid transitions raise a friendly error"]),
				"validation_checklist": _ul(["Every documented transition tested", "No orphaned Work Orders left without a terminal state after execution"]),
				"dependency_versions": "15.4.2",
				"sequence": 25,
			},
			{
				"build_version": "15.4.4",
				"build_code": "build_15_4_4",
				"build_title": "Work Order Dashboard",
				"status": "Pending",
				"objective": _p("Show Work Order progress on the existing AI Factory Dashboard."),
				"description": _p("Planned scope: a new dashboard card following the existing af-card convention — no dashboard redesign."),
				"business_value": _p("Makes Work Order-level progress visible without requiring a separate page."),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "report_dashboard_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["New card follows existing af-card markup/CSS conventions", "No existing card removed or restructured"]),
				"validation_checklist": _ul(["Card renders for zero and non-zero Work Orders", "No regression to existing dashboard cards or polling"]),
				"dependency_versions": "15.4.3",
				"sequence": 26,
			},
			{
				"build_version": "15.4.5",
				"build_code": "build_15_4_5",
				"build_title": "Work Order Audit Integration",
				"status": "Pending",
				"objective": _p("Record Work Order lifecycle events in the existing AI Runtime Audit Log."),
				"description": _p("Planned scope: reuse create_audit_log with new Work Order-specific event_type values, same dedup/never-raise convention."),
				"business_value": _p("Keeps a single, consistent audit trail instead of a second parallel logging mechanism."),
				"approval_policy": "Auto",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "Low",
				"acceptance_criteria": _ul(["New event_type values added without removing existing ones", "Audit writes never block or fail a Work Order transition"]),
				"validation_checklist": _ul(["Audit entries appear for create/status-change/complete", "Existing audit log dedup window still applies"]),
				"dependency_versions": "15.4.4",
				"sequence": 27,
			},
		],
	},
	{
		"phase_code": "phase_2_5",
		"phase_title": "Phase 2.5 — Multi-Agent Orchestrator",
		"phase_number": "2.5",
		"status": "Pending",
		"objective": _p("Coordinate more than one agent working on the same execution."),
		"description": _p(
			"Suggested scope: orchestrator foundation, agent routing, sequential execution, parallel "
			"execution foundation, retry & recovery, and dashboard summary."
		),
		"start_version": "15.5.0",
		"end_version": "15.5.10",
		"depends_on_phase": "phase_2_4",
		"default_automation_mode": "Manual",
		"sequence": 6,
		"builds": [
			{
				"build_version": "15.5.0",
				"build_code": "build_15_5_0",
				"build_title": "Orchestrator Foundation",
				"status": "Pending",
				"objective": _p("Coordinate more than one agent working on the same execution."),
				"description": _p("Planned scope: an Orchestrator module that reads Work Orders/assignments and decides what runs next."),
				"business_value": _p("First step toward true multi-agent collaboration instead of one agent per execution."),
				"approval_policy": "CEO Approval Required",
				"default_division": "Architecture Division",
				"primary_agent": "solution_architect",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Orchestrator module exists and is inert unless explicitly invoked", "No change to the single-agent Full Pipeline default"]),
				"validation_checklist": _ul(["Existing Full Pipeline executions unaffected", "Orchestrator invocation is opt-in only"]),
				"dependency_versions": "15.4.5",
				"sequence": 28,
			},
			{
				"build_version": "15.5.1",
				"build_code": "build_15_5_1",
				"build_title": "Agent Routing",
				"status": "Pending",
				"objective": _p("Pick the right agent for a given Work Order automatically, generalizing select_claude_code_agent_code."),
				"description": _p("Planned scope: a routing function that considers agent_type, division, authority_level, and current load."),
				"business_value": _p("Reduces manual agent selection as the number of concurrent Work Orders grows."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Routing function returns a valid, active agent for a given Work Order", "Falls back to existing selection behavior when ambiguous"]),
				"validation_checklist": _ul(["Routing tested against each seeded agent_type", "No regression to the existing single-agent selection path"]),
				"dependency_versions": "15.5.0",
				"sequence": 29,
			},
			{
				"build_version": "15.5.2",
				"build_code": "build_15_5_2",
				"build_title": "Sequential Execution",
				"status": "Pending",
				"objective": _p("Run a chain of dependent Work Orders in order, waiting for each to complete before starting the next."),
				"description": _p("Planned scope: sequential execution driver built on the existing pipeline stages, one Work Order at a time."),
				"business_value": _p("Enables multi-step builds that need to happen in a specific order without manual re-triggering."),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["A chain of 2+ dependent Work Orders runs to completion unattended", "A failure stops the chain rather than silently continuing"]),
				"validation_checklist": _ul(["Chain respects dependency order", "Failure handling matches existing retry_failed_step conventions"]),
				"dependency_versions": "15.5.1",
				"sequence": 30,
			},
			{
				"build_version": "15.5.3",
				"build_code": "build_15_5_3",
				"build_title": "Parallel Execution Foundation",
				"status": "Pending",
				"objective": _p("Allow independent Work Orders to run concurrently instead of strictly one-at-a-time."),
				"description": _p("Planned scope: extends allow_parallel_executions to Work Order-level concurrency with its own safety limits."),
				"business_value": _p("Improves throughput for genuinely independent work without weakening the existing single-execution safety default."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Parallelism is opt-in and bounded by a configurable max, mirroring max_parallel_executions", "Independent Work Orders don't block each other"]),
				"validation_checklist": _ul(["Concurrency limit enforced under load", "Sequential mode remains the unaffected default"]),
				"dependency_versions": "15.5.2",
				"sequence": 31,
			},
			{
				"build_version": "15.5.4",
				"build_code": "build_15_5_4",
				"build_title": "Retry & Recovery",
				"status": "Pending",
				"objective": _p("Recover an orchestrated multi-Work-Order run from a partial failure without restarting everything."),
				"description": _p("Planned scope: generalizes retry_failed_step to the orchestrator level — resume from the failed Work Order, not from the beginning."),
				"business_value": _p("Avoids wasted work and repeated side effects when only one step of a larger run failed."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "Operations Division",
				"primary_agent": "deployment_agent",
				"estimated_complexity": "Critical",
				"acceptance_criteria": _ul(["Resuming a failed orchestrated run only re-runs the failed and downstream Work Orders", "Never re-runs an already-Completed Work Order"]),
				"validation_checklist": _ul(["Resume tested against a simulated mid-chain failure", "No duplicate side effects on resume"]),
				"dependency_versions": "15.5.3",
				"sequence": 32,
			},
			{
				"build_version": "15.5.5",
				"build_code": "build_15_5_5",
				"build_title": "Orchestrator Dashboard Summary",
				"status": "Pending",
				"objective": _p("Show orchestrated multi-agent runs on the dashboard."),
				"description": _p("Planned scope: a rolled-up summary card, same permission-agnostic convention as existing summary cards."),
				"business_value": _p("Makes multi-agent runs observable without requiring a separate orchestrator UI."),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "report_dashboard_engineer",
				"estimated_complexity": "Low",
				"acceptance_criteria": _ul(["Summary card shows active/queued/completed orchestrated runs", "No raw Work Order listing beyond existing permissions"]),
				"validation_checklist": _ul(["Card renders for zero and non-zero orchestrated runs", "No regression to existing dashboard cards"]),
				"dependency_versions": "15.5.4",
				"sequence": 33,
			},
			{
				"build_version": "15.5.6",
				"build_code": "build_15_5_6",
				"build_title": "Release Baseline and Repository Integrity",
				"status": "Pending",
				"objective": _p(
					"Establish 15.5.5 as a verified, integrity-checked release baseline before any "
					"further Phase 2.5 stabilization work builds on top of it."
				),
				"description": _p(
					"Planned scope: a baseline verification pass confirming the repository state "
					"matches what 15.5.5's Build Controller actually shipped, with no untracked drift."
				),
				"business_value": _p(
					"Gives every subsequent stabilization build (15.5.7-15.5.10) a confirmed-clean "
					"starting point instead of assuming the orchestrator's last reported state is "
					"accurate."
				),
				"approval_policy": "CEO Approval Required",
				"default_division": "Operations Division",
				"primary_agent": "deployment_agent",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul([
					"Repository state at 15.5.5 is verified against the Build Controller's recorded result",
					"Any drift between recorded and actual state is reported, never silently reconciled",
				]),
				"validation_checklist": _ul([
					"Baseline verification runs without modifying any existing build's status",
					"No change to the Build Controller's existing execution logic",
				]),
				"dependency_versions": "15.5.5",
				"sequence": 34,
			},
			{
				"build_version": "15.5.7",
				"build_code": "build_15_5_7",
				"build_title": "Workspace Live Reconciliation and Certification",
				"status": "Pending",
				"objective": _p(
					"Confirm every Phase 2.5 feature is genuinely reachable from the live Workspace, "
					"not just reported Completed by its Build Controller."
				),
				"description": _p(
					"Planned scope: a reconciliation pass cross-checking workspace_update_required/"
					"workspace_validation_status on every Phase 2.5 Build Controller against the actual "
					"current Workspace contents."
				),
				"business_value": _p(
					"Closes any gap between 'the pipeline said Completed' and 'a human can actually find "
					"and use the feature', before Phase 2.5 is called done."
				),
				"approval_policy": "System Manager Approval Required",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"supporting_agents": "review_test_agent",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul([
					"Every Phase 2.5 build's workspace_validation_status is re-verified against live "
					"Workspace contents",
					"Discrepancies are reported, never auto-corrected",
				]),
				"validation_checklist": _ul([
					"Reconciliation reads only existing workspace_sync helpers, no new pipeline behavior",
					"No existing Build Controller record is modified by this check",
				]),
				"dependency_versions": "15.5.6",
				"sequence": 35,
			},
			{
				"build_version": "15.5.8",
				"build_code": "build_15_5_8",
				"build_title": "Orchestrator Automated Test Foundation",
				"status": "Pending",
				"objective": _p(
					"Give the Phase 2.5 Orchestrator/Build Controller pipeline an automated regression "
					"test suite instead of relying on manual validation checklists alone."
				),
				"description": _p(
					"Planned scope: a test foundation covering agent routing, sequential/parallel "
					"execution, and retry & recovery against known-good fixtures."
				),
				"business_value": _p(
					"Protects the now-Completed Phase 2.5 functionality from silent regressions as later "
					"phases build on top of it."
				),
				"approval_policy": "CEO Approval Required",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul([
					"Automated tests exist for agent routing, sequential execution, parallel execution, "
					"and retry & recovery",
					"Test suite runs without executing real Claude Code against a live project",
				]),
				"validation_checklist": _ul([
					"Test suite passes against the current Phase 2.5 implementation",
					"No change to Orchestrator/Build Controller runtime behavior",
				]),
				"dependency_versions": "15.5.7",
				"sequence": 36,
			},
			{
				"build_version": "15.5.9",
				"build_code": "build_15_5_9",
				"build_title": "API Authorization and Security Review",
				"status": "Pending",
				"objective": _p(
					"Review every whitelisted method the Orchestrator/Build Controller pipeline added "
					"in Phase 2.5 for correct System Manager gating and permission checks."
				),
				"description": _p(
					"Planned scope: a security review pass over frappe.whitelist() endpoints introduced "
					"in 15.5.0-15.5.5, following the same review approach planned for Phase 2.6's "
					"Security Review build."
				),
				"business_value": _p(
					"Confirms Phase 2.5's automation surface can't be triggered or escalated by a user "
					"without the right role, before Autonomous mode sees wider use."
				),
				"approval_policy": "System Manager Approval Required",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul([
					"Every Phase 2.5 whitelisted method's permission gating is reviewed and confirmed correct",
					"Any finding is reported, never silently patched by this build",
				]),
				"validation_checklist": _ul([
					"Review covers every frappe.whitelist() entry point added in 15.5.0-15.5.5",
					"No change to existing authorization logic itself",
				]),
				"dependency_versions": "15.5.8",
				"sequence": 37,
			},
			{
				"build_version": "15.5.10",
				"build_code": "build_15_5_10",
				"build_title": "Phase 2.5 Operational Certification",
				"status": "Pending",
				"objective": _p(
					"Formally certify Phase 2.5 (Multi-Agent Orchestrator) as operationally stable and "
					"ready, before Phase 2.6 begins."
				),
				"description": _p(
					"Planned scope: a closing readiness checklist covering 15.5.0-15.5.9, modeled on the "
					"existing Phase 2 Final Readiness Review pattern."
				),
				"business_value": _p(
					"Gives the CEO an explicit, auditable go/no-go for Phase 2.5 instead of an implied "
					"'it's done because the last build finished'."
				),
				"approval_policy": "CEO Approval Required",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul([
					"Certification checklist covers every 15.5.0-15.5.9 deliverable",
					"Sign-off is an explicit recorded action, not implied by silence",
				]),
				"validation_checklist": _ul([
					"Checklist reflects the true completion state of 15.5.6-15.5.9",
					"Sign-off recorded in the audit trail",
				]),
				"dependency_versions": "15.5.9",
				"sequence": 38,
			},
		],
	},
	{
		"phase_code": "phase_2_6",
		"phase_title": "Phase 2.6 — Review Center",
		"phase_number": "2.6",
		"status": "Pending",
		"objective": _p("Give code review its own first-class, queryable record instead of only the pass/fail Test Runner step."),
		"description": _p(
			"Suggested scope: review center foundation, code review rules, Frappe best-practice "
			"review, security review, frontend/UI review, and review result workflow."
		),
		"start_version": "15.6.0",
		"end_version": "15.6.5",
		"depends_on_phase": "phase_2_5",
		"default_automation_mode": "Manual",
		"sequence": 7,
		"builds": [
			{
				"build_version": "15.6.0",
				"build_code": "build_15_6_0",
				"build_title": "Review Center Foundation",
				"status": "Pending",
				"objective": _p("Give code review its own first-class record instead of only the pass/fail Test Runner step."),
				"description": _p("Planned scope: an AI Factory Review DocType capturing what was reviewed, by which rules, and the outcome."),
				"business_value": _p("Creates a durable, queryable review history instead of transient log output."),
				"approval_policy": "CEO Approval Required",
				"default_division": "Architecture Division",
				"primary_agent": "solution_architect",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Review DocType exists and links to an AI Command/Work Order", "No change to the existing Test Runner step"]),
				"validation_checklist": _ul(["bench migrate succeeds", "Reviews creatable independently of test execution"]),
				"dependency_versions": "15.5.10",
				"sequence": 39,
			},
			{
				"build_version": "15.6.1",
				"build_code": "build_15_6_1",
				"build_title": "Code Review Rules",
				"status": "Pending",
				"objective": _p("Define a reusable, versioned rule set that a review checks code against."),
				"description": _p("Planned scope: AI Factory Review Rule DocType — reusable rule definitions, not one-off free text per review."),
				"business_value": _p("Makes review standards explicit, versioned, and reusable across projects."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Review Rule DocType exists", "A Review can reference one or more Rules"]),
				"validation_checklist": _ul(["Rule set is versionable without breaking existing reviews", "Default rule set seeded idempotently"]),
				"dependency_versions": "15.6.0",
				"sequence": 40,
			},
			{
				"build_version": "15.6.2",
				"build_code": "build_15_6_2",
				"build_title": "Frappe Best Practice Review",
				"status": "Pending",
				"objective": _p("Check generated code against Frappe framework conventions specifically."),
				"description": _p("Planned scope: a rule pack covering doctype/controller/whitelist conventions already used throughout this app."),
				"business_value": _p("Keeps AI-generated Frappe code consistent with the patterns this app itself follows."),
				"approval_policy": "Auto",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Frappe-specific rule pack seeded", "Violations are reported, never silently auto-fixed"]),
				"validation_checklist": _ul(["Rule pack flags at least one known anti-pattern in a test fixture", "No false positive on this app's own existing code"]),
				"dependency_versions": "15.6.1",
				"sequence": 41,
			},
			{
				"build_version": "15.6.3",
				"build_code": "build_15_6_3",
				"build_title": "Security Review",
				"status": "Pending",
				"objective": _p("Check generated code for common security issues before it's accepted."),
				"description": _p("Planned scope: a rule pack covering injection, unsafe eval/exec, missing permission checks, and secrets in code."),
				"business_value": _p("Adds a defensive layer before AI-generated code reaches a real deployment."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Security rule pack seeded", "A flagged security issue blocks Auto approval_policy builds"]),
				"validation_checklist": _ul(["Rule pack flags at least one known vulnerable pattern in a test fixture", "Findings are never silently suppressed"]),
				"dependency_versions": "15.6.2",
				"sequence": 42,
			},
			{
				"build_version": "15.6.4",
				"build_code": "build_15_6_4",
				"build_title": "Frontend/UI Review",
				"status": "Pending",
				"objective": _p("Extend review coverage to frontend/UI changes, complementing the existing Frontend Validation Checklist."),
				"description": _p("Planned scope: a rule pack covering escaping, accessibility basics, and existing UI conventions (af-card, escape_html usage)."),
				"business_value": _p("Reduces frontend regressions and XSS-style mistakes reaching manual review."),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "frontend_ui_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Frontend rule pack seeded", "Complements rather than duplicates the existing Frontend Validation Checklist"]),
				"validation_checklist": _ul(["Rule pack flags a missing escape_html usage in a test fixture", "No conflict with the existing AI Frontend Validation Item flow"]),
				"dependency_versions": "15.6.3",
				"sequence": 43,
			},
			{
				"build_version": "15.6.5",
				"build_code": "build_15_6_5",
				"build_title": "Review Result Workflow",
				"status": "Pending",
				"objective": _p("Turn a review outcome into a clear next action (approve/request changes/block)."),
				"description": _p("Planned scope: a review result status lifecycle feeding into the future Approval Center (Phase 2.7)."),
				"business_value": _p("Closes the loop from 'review ran' to 'someone knows what to do next'."),
				"approval_policy": "Auto",
				"default_division": "PMO Division",
				"primary_agent": "work_order_manager",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Review result status drives a clear next action", "Feeds the Phase 2.7 Approval Center without requiring rework there"]),
				"validation_checklist": _ul(["Every review terminates in a defined result state", "No review left permanently 'in progress'"]),
				"dependency_versions": "15.6.4",
				"sequence": 44,
			},
		],
	},
	{
		"phase_code": "phase_2_7",
		"phase_title": "Phase 2.7 — Approval Center",
		"phase_number": "2.7",
		"status": "Pending",
		"objective": _p("Centralize every approval decision AI Factory needs, instead of scattering approval checks across doctypes."),
		"description": _p(
			"Suggested scope: approval center foundation, policy engine, risk-based approval, CEO "
			"approval actions, and approval audit trail."
		),
		"start_version": "15.7.0",
		"end_version": "15.7.4",
		"depends_on_phase": "phase_2_6",
		"default_automation_mode": "Manual",
		"sequence": 8,
		"builds": [
			{
				"build_version": "15.7.0",
				"build_code": "build_15_7_0",
				"build_title": "Approval Center Foundation",
				"status": "Pending",
				"objective": _p("Centralize every approval decision AI Factory needs, instead of scattering approval checks across doctypes."),
				"description": _p("Planned scope: an AI Factory Approval Request DocType, generalizing the CEO-approval concept already used ad hoc (e.g. requires_manual_review)."),
				"business_value": _p("One place to see everything waiting on a human decision."),
				"approval_policy": "CEO Approval Required",
				"default_division": "Architecture Division",
				"primary_agent": "solution_architect",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Approval Request DocType exists", "Existing requires_manual_review-style gates can route through it"]),
				"validation_checklist": _ul(["bench migrate succeeds", "No existing approval gate silently bypassed during the transition"]),
				"dependency_versions": "15.6.5",
				"sequence": 45,
			},
			{
				"build_version": "15.7.1",
				"build_code": "build_15_7_1",
				"build_title": "Approval Policy Engine",
				"status": "Pending",
				"objective": _p("Decide which approval_policy applies to a given build/Work Order/review automatically."),
				"description": _p("Planned scope: a policy engine reading approval_policy fields (like the one added on AI Factory Roadmap Build in 15.2.0) to route to the right approver."),
				"business_value": _p("Makes approval routing consistent and rule-driven instead of manually decided each time."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Policy engine resolves the correct approver type for a given approval_policy value", "Auto-approval never applies to a Critical-complexity item without an explicit rule allowing it"]),
				"validation_checklist": _ul(["Each approval_policy value routes correctly in a test case", "No policy silently defaults to Auto"]),
				"dependency_versions": "15.7.0",
				"sequence": 46,
			},
			{
				"build_version": "15.7.2",
				"build_code": "build_15_7_2",
				"build_title": "Risk-Based Approval",
				"status": "Pending",
				"objective": _p("Escalate approval requirements automatically based on assessed risk (matching the existing risk_level field on AI Command)."),
				"description": _p("Planned scope: risk scoring feeding into the Approval Policy Engine — higher risk always requires a stricter approval tier."),
				"business_value": _p("Ensures higher-risk changes get more scrutiny automatically, without relying on someone remembering to ask for it."),
				"approval_policy": "CEO Approval Required",
				"default_division": "Executive Office",
				"primary_agent": "ai_cto_agent",
				"estimated_complexity": "Critical",
				"acceptance_criteria": _ul(["Risk scoring produces a consistent tier for a given change", "High/Blocked risk always requires at least System Manager approval"]),
				"validation_checklist": _ul(["Risk tiers tested against representative examples", "No High/Blocked risk item reaches Auto approval"]),
				"dependency_versions": "15.7.1",
				"sequence": 47,
			},
			{
				"build_version": "15.7.3",
				"build_code": "build_15_7_3",
				"build_title": "CEO Approval Actions",
				"status": "Pending",
				"objective": _p("Let the CEO approve/reject/request-changes directly from the dashboard or Command Center."),
				"description": _p("Planned scope: whitelisted approve/reject actions on AI Factory Approval Request, System-Manager/CEO-gated."),
				"business_value": _p("Turns approval from an implicit assumption into an explicit, recorded human action."),
				"approval_policy": "CEO Approval Required",
				"default_division": "Executive Office",
				"primary_agent": "ai_cto_agent",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Approve/Reject actions exist and are permission-gated", "Every action is recorded with actor and timestamp"]),
				"validation_checklist": _ul(["Approve/Reject buttons work end-to-end from a real record", "Rejected items never proceed to execution"]),
				"dependency_versions": "15.7.2",
				"sequence": 48,
			},
			{
				"build_version": "15.7.4",
				"build_code": "build_15_7_4",
				"build_title": "Approval Audit Trail",
				"status": "Pending",
				"objective": _p("Record every approval decision in the existing AI Runtime Audit Log."),
				"description": _p("Planned scope: reuse create_audit_log with new Approval-specific event_type values."),
				"business_value": _p("Keeps approval history in the same single audit trail as every other lifecycle event."),
				"approval_policy": "Auto",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "Low",
				"acceptance_criteria": _ul(["New event_type values added without removing existing ones", "Every approve/reject action produces exactly one audit entry"]),
				"validation_checklist": _ul(["Audit entries appear for approve/reject/escalate", "Existing audit dedup window still applies"]),
				"dependency_versions": "15.7.3",
				"sequence": 49,
			},
		],
	},
	{
		"phase_code": "phase_2_8",
		"phase_title": "Phase 2.8 — Git Integration",
		"phase_number": "2.8",
		"status": "Pending",
		"objective": _p("Let AI Factory understand and safely act on git state for a project."),
		"description": _p(
			"Suggested scope: git integration foundation, status & change summary, safe commit "
			"engine, branch strategy support, and release tag foundation."
		),
		"start_version": "15.8.0",
		"end_version": "15.8.4",
		"depends_on_phase": "phase_2_7",
		"default_automation_mode": "Manual",
		"sequence": 9,
		"builds": [
			{
				"build_version": "15.8.0",
				"build_code": "build_15_8_0",
				"build_title": "Git Integration Foundation",
				"status": "Pending",
				"objective": _p("Let AI Factory understand git state for a project instead of only running git_status_command as a text blob."),
				"description": _p("Planned scope: structured git status/diff parsing, building on the existing git_status_command/git_diff_command settings."),
				"business_value": _p("Turns raw git output into structured data other builds (Safe Commit Engine, Release Tag) can act on."),
				"approval_policy": "CEO Approval Required",
				"default_division": "Architecture Division",
				"primary_agent": "solution_architect",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Structured git status/diff parser exists", "No change to existing git_status_command/git_diff_command settings"]),
				"validation_checklist": _ul(["Parser tested against a real git repo's status/diff output", "Falls back gracefully when git is unavailable"]),
				"dependency_versions": "15.7.4",
				"sequence": 50,
			},
			{
				"build_version": "15.8.1",
				"build_code": "build_15_8_1",
				"build_title": "Git Status & Change Summary",
				"status": "Pending",
				"objective": _p("Summarize what changed in a run in git terms (files added/modified/deleted) on the dashboard."),
				"description": _p("Planned scope: a change-summary card built on the Git Integration Foundation parser."),
				"business_value": _p("Gives a reviewer a git-native view of a run's impact instead of only the existing files_changed text field."),
				"approval_policy": "Auto",
				"default_division": "Engineering Division",
				"primary_agent": "frappe_backend_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Change summary derived from structured git status/diff, not free text", "No existing files_changed/git_diff_summary field removed"]),
				"validation_checklist": _ul(["Summary matches actual git status for a test run", "Dashboard card renders without error when there are no changes"]),
				"dependency_versions": "15.8.0",
				"sequence": 51,
			},
			{
				"build_version": "15.8.2",
				"build_code": "build_15_8_2",
				"build_title": "Safe Commit Engine",
				"status": "Pending",
				"objective": _p("Allow AI Factory to create a git commit under tightly controlled conditions — never push, never force, never on a protected branch by default."),
				"description": _p("Planned scope: a commit engine that only ever stages and commits already-reviewed, already-approved changes."),
				"business_value": _p("First step toward real git-integrated delivery, without giving up manual control over what gets pushed."),
				"approval_policy": "CEO Approval Required",
				"default_division": "Operations Division",
				"primary_agent": "deployment_agent",
				"estimated_complexity": "Critical",
				"acceptance_criteria": _ul(["Commit engine never pushes and never runs on main/master without an explicit override", "A commit only happens after Review + Approval have both passed"]),
				"validation_checklist": _ul(["Blocked-command safety list (git push --force, etc.) still applies unchanged", "Dry-run mode proven safe before any real commit is allowed"]),
				"dependency_versions": "15.8.1",
				"sequence": 52,
			},
			{
				"build_version": "15.8.3",
				"build_code": "build_15_8_3",
				"build_title": "Branch Strategy Support",
				"status": "Pending",
				"objective": _p("Let AI Factory work on a dedicated feature branch per Work Order/build instead of always the current checkout."),
				"description": _p("Planned scope: branch creation/naming convention tied to build_code/Work Order, layered on the Safe Commit Engine."),
				"business_value": _p("Isolates AI-generated changes from the main branch until they're reviewed and approved."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "Operations Division",
				"primary_agent": "deployment_agent",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Branch naming convention is deterministic and collision-free", "Never commits directly to main/master by default"]),
				"validation_checklist": _ul(["Branch created/reused correctly across repeated runs of the same build", "No orphaned branches left behind on failure"]),
				"dependency_versions": "15.8.2",
				"sequence": 53,
			},
			{
				"build_version": "15.8.4",
				"build_code": "build_15_8_4",
				"build_title": "Release Tag Foundation",
				"status": "Pending",
				"objective": _p("Tag a release consistently with the AI Factory version policy once a build is fully accepted."),
				"description": _p("Planned scope: a tagging helper following the version_policy already exposed by get_ai_factory_release_info."),
				"business_value": _p("Keeps git tags and AI Factory's own version tracking (this roadmap) in sync."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "Operations Division",
				"primary_agent": "deployment_agent",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Tag format matches the existing release_family/version_policy convention", "Tagging only happens after MVP acceptance, never automatically"]),
				"validation_checklist": _ul(["Tag created matches ai_factory.__version__ for a test release", "No tag created for an unaccepted/failed build"]),
				"dependency_versions": "15.8.3",
				"sequence": 54,
			},
		],
	},
	{
		"phase_code": "phase_2_9",
		"phase_title": "Phase 2.9 — Knowledge Engine & Factory OS Preparation",
		"phase_number": "2.9",
		"status": "Pending",
		"objective": _p("Give AI Factory a durable, reusable knowledge base and a unified view of its own state, then formally confirm Phase 2 readiness."),
		"description": _p(
			"Suggested scope: knowledge engine foundation, knowledge capture automation, reusable "
			"pattern library, Factory OS dashboard foundation, executive progress reporting, and the "
			"Phase 2 final readiness review."
		),
		"start_version": "15.9.0",
		"end_version": "15.9.5",
		"depends_on_phase": "phase_2_8",
		"default_automation_mode": "Manual",
		"sequence": 10,
		"builds": [
			{
				"build_version": "15.9.0",
				"build_code": "build_15_9_0",
				"build_title": "Knowledge Engine Foundation",
				"status": "Pending",
				"objective": _p("Give AI Factory a durable knowledge base beyond per-execution Agent Memory."),
				"description": _p("Planned scope: an AI Factory Knowledge Entry DocType generalizing the existing Agent Memory pattern into a searchable, reusable knowledge base."),
				"business_value": _p("Lets lessons learned on one project benefit every future project instead of staying siloed per execution."),
				"approval_policy": "CEO Approval Required",
				"default_division": "Knowledge Division",
				"primary_agent": "knowledge_engineer",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Knowledge Entry DocType exists", "Existing Agent Memory records remain readable and unaffected"]),
				"validation_checklist": _ul(["bench migrate succeeds", "Knowledge entries queryable by project/agent/topic"]),
				"dependency_versions": "15.8.4",
				"sequence": 55,
			},
			{
				"build_version": "15.9.1",
				"build_code": "build_15_9_1",
				"build_title": "Knowledge Capture Automation",
				"status": "Pending",
				"objective": _p("Automatically capture a Knowledge Entry from a completed execution instead of requiring a manual write-up."),
				"description": _p("Planned scope: extends the existing _safe_create_memory_from_execution pattern to also populate the Knowledge Engine."),
				"business_value": _p("Knowledge accumulates as a byproduct of normal work rather than needing dedicated effort."),
				"approval_policy": "Auto",
				"default_division": "Knowledge Division",
				"primary_agent": "knowledge_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Knowledge capture never blocks or fails an execution (same never-raise convention as audit logging)", "Captured entries are traceable back to their source execution"]),
				"validation_checklist": _ul(["Capture verified against a real completed execution", "Failure of capture does not fail the execution itself"]),
				"dependency_versions": "15.9.0",
				"sequence": 56,
			},
			{
				"build_version": "15.9.2",
				"build_code": "build_15_9_2",
				"build_title": "Reusable Pattern Library",
				"status": "Pending",
				"objective": _p("Let recurring solutions become reusable, citable patterns instead of being rediscovered every time."),
				"description": _p("Planned scope: a curated subset of Knowledge Entries promoted to 'pattern' status, referenceable from future prompts."),
				"business_value": _p("Improves consistency and speed for problems AI Factory has already solved before."),
				"approval_policy": "Auto",
				"default_division": "Knowledge Division",
				"primary_agent": "knowledge_engineer",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Patterns are a curated, explicitly-promoted subset of Knowledge Entries, not automatic", "Prompt compiler can optionally reference relevant patterns"]),
				"validation_checklist": _ul(["Promotion to pattern status requires an explicit action", "No pattern silently injected into a prompt without being surfaced to the reviewer"]),
				"dependency_versions": "15.9.1",
				"sequence": 57,
			},
			{
				"build_version": "15.9.3",
				"build_code": "build_15_9_3",
				"build_title": "Factory OS Dashboard Foundation",
				"status": "Pending",
				"objective": _p("Lay the groundwork for a single 'Factory OS' view spanning roadmap, projects, work orders, and review/approval state."),
				"description": _p("Planned scope: a foundation view composing existing summary helpers (roadmap progress, project health, work order/orchestrator/review/approval summaries) — no new backend logic, just composition."),
				"business_value": _p("One screen answering 'what is the whole factory doing right now', built from data every earlier build already produces."),
				"approval_policy": "System Manager Approval Required",
				"default_division": "Engineering Division",
				"primary_agent": "report_dashboard_engineer",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Composes existing summary helpers rather than duplicating their logic", "No existing dashboard/Command Center page removed or redesigned"]),
				"validation_checklist": _ul(["Renders correctly with a mix of empty and populated summaries", "No new backend field required from any earlier build to render"]),
				"dependency_versions": "15.9.2",
				"sequence": 58,
			},
			{
				"build_version": "15.9.4",
				"build_code": "build_15_9_4",
				"build_title": "Executive Progress Reporting",
				"status": "Pending",
				"objective": _p("Produce a CEO-readable progress report from the roadmap and Factory OS data, on demand."),
				"description": _p("Planned scope: a report generator built on get_roadmap_progress and the Factory OS Dashboard Foundation's composed summaries."),
				"business_value": _p("Saves the CEO from manually piecing together status across multiple dashboard cards."),
				"approval_policy": "Auto",
				"default_division": "Executive Office",
				"primary_agent": "ai_cto_agent",
				"estimated_complexity": "Medium",
				"acceptance_criteria": _ul(["Report generation reads only existing summary data, no new tracking fields required", "Report is human-readable, not just a raw JSON dump"]),
				"validation_checklist": _ul(["Report generated successfully for the current roadmap state", "Report content matches the underlying summary data exactly"]),
				"dependency_versions": "15.9.3",
				"sequence": 59,
			},
			{
				"build_version": "15.9.5",
				"build_code": "build_15_9_5",
				"build_title": "Phase 2 Final Readiness Review",
				"status": "Pending",
				"objective": _p("Formally confirm Phase 2 is complete and AI Factory is ready to plan Phase 3."),
				"description": _p("Planned scope: a readiness checklist covering every Phase 2 sub-phase (2.1 through 2.9), modeled on the existing MVP readiness checklist from Phase 1."),
				"business_value": _p("Gives the CEO a clear, auditable go/no-go before committing to the next major phase of investment."),
				"approval_policy": "CEO Approval Required",
				"default_division": "QA Division",
				"primary_agent": "review_test_agent",
				"estimated_complexity": "High",
				"acceptance_criteria": _ul(["Checklist covers every Phase 2.1-2.9 deliverable", "Sign-off is an explicit recorded action, not implied by silence"]),
				"validation_checklist": _ul(["Checklist reflects the true completion state of every Phase 2 sub-phase", "Sign-off recorded in the audit trail"]),
				"dependency_versions": "15.9.4",
				"sequence": 60,
			},
		],
	},
]


# ---------------------------------------------------------------------------
# Lookup / read helpers
# ---------------------------------------------------------------------------


def _resolve_roadmap(roadmap_code=None):
	code = (roadmap_code or MASTER_ROADMAP_CODE).strip()
	if not frappe.db.exists("AI Factory Roadmap", code):
		return None
	return frappe.get_doc("AI Factory Roadmap", code)


@frappe.whitelist()
def get_active_factory_roadmap():
	"""The current is_active=1, status=Active AI Factory Roadmap, or None.
	There is normally exactly one — if more than one is ever marked Active,
	the most recently modified one wins."""
	matches = frappe.get_all(
		"AI Factory Roadmap",
		filters={"is_active": 1, "status": "Active"},
		fields=ROADMAP_FIELDS,
		order_by="modified desc",
		limit=1,
	)
	return matches[0] if matches else None


def _empty_roadmap_progress(blocked_reason="No active roadmap found."):
	return {
		"roadmap_code": None,
		"roadmap_name": None,
		"status": None,
		"automation_mode": None,
		"current_version": None,
		"target_version": None,
		"active_phase": None,
		"active_build": None,
		"total_phases": 0,
		"completed_phases": 0,
		"total_builds": 0,
		"completed_builds": 0,
		"progress_percent": 0,
		"next_build": None,
		"blocked_reason": blocked_reason,
	}


@frappe.whitelist()
def get_roadmap_progress(roadmap_code=None):
	"""Progress snapshot for one roadmap (default: the master roadmap) — the
	same shape used by both the Command Center summary panel and the
	Dashboard's Development Roadmap card. Never raises; returns a friendly
	empty shape if no active roadmap exists yet, so a caller can render
	straight from it without a try/except of its own."""
	try:
		roadmap = _resolve_roadmap(roadmap_code)
		if not roadmap:
			return _empty_roadmap_progress()

		next_build_info = get_next_roadmap_build(roadmap_code)

		return {
			"roadmap_code": roadmap.roadmap_code,
			"roadmap_name": roadmap.roadmap_name,
			"status": roadmap.status,
			"automation_mode": roadmap.automation_mode,
			"current_version": roadmap.current_version,
			"target_version": roadmap.target_version,
			"active_phase": roadmap.active_phase,
			"active_build": roadmap.active_build,
			"total_phases": cint(roadmap.total_phases),
			"completed_phases": cint(roadmap.completed_phases),
			"total_builds": cint(roadmap.total_builds),
			"completed_builds": cint(roadmap.completed_builds),
			"progress_percent": flt(roadmap.progress_percent),
			"next_build": next_build_info.get("build"),
			"blocked_reason": next_build_info.get("blocked_reason"),
		}
	except Exception:
		ROADMAP_LOGGER.exception("get_roadmap_progress failed for roadmap_code=%s", roadmap_code)
		return _empty_roadmap_progress("Roadmap progress temporarily unavailable.")


def _unmet_dependencies(dependency_versions, completed_versions):
	if not dependency_versions:
		return []
	required = [v.strip() for v in dependency_versions.split(",") if v.strip()]
	return [v for v in required if v not in completed_versions]


@frappe.whitelist()
def get_next_roadmap_build(roadmap_code=None):
	"""The first Pending/Ready build (roadmap-wide, in sequence order) whose
	dependency_versions are all Completed. If that build's own dependencies
	aren't satisfied yet, it — not some later, dependency-free build — is
	reported back as blocked, with a friendly reason: roadmap execution is
	meant to proceed strictly in order, never skip-ahead. Returns
	{"build": None, "blocked_reason": ...} when there's nothing left to run,
	or no active roadmap."""
	roadmap = _resolve_roadmap(roadmap_code)
	if not roadmap:
		return {"build": None, "blocked_reason": "No active roadmap found."}

	builds = frappe.get_all(
		"AI Factory Roadmap Build",
		filters={"roadmap": roadmap.name, "is_active": 1},
		fields=BUILD_FIELDS,
		order_by="sequence asc, creation asc",
	)
	completed_versions = {b.build_version for b in builds if b.status == "Completed"}

	for build in builds:
		if build.status not in ("Pending", "Ready"):
			continue
		missing = _unmet_dependencies(build.dependency_versions, completed_versions)
		if missing:
			return {
				"build": None,
				"blocked_build": build,
				"blocked_reason": (
					f"Build {build.build_version} ({build.build_title}) is blocked — waiting on: "
					f"{', '.join(missing)}."
				),
			}
		return {"build": build, "blocked_reason": None}

	return {"build": None, "blocked_reason": "No Pending or Ready builds remain."}


@frappe.whitelist()
def get_remaining_roadmap_builds(roadmap_code=None, limit=10):
	"""Every not-yet-finished build (status not in Completed/Skipped) for a
	roadmap, in sequence order, capped at limit."""
	roadmap = _resolve_roadmap(roadmap_code)
	if not roadmap:
		return []
	return frappe.get_all(
		"AI Factory Roadmap Build",
		filters={
			"roadmap": roadmap.name,
			"is_active": 1,
			"status": ["not in", ("Completed", "Skipped")],
		},
		fields=BUILD_FIELDS,
		order_by="sequence asc, creation asc",
		limit=cint(limit) or 10,
	)


# ---------------------------------------------------------------------------
# Phase Certification (v15.5.10 / Phase 2.5 Operational Certification)
#
# A closing readiness checklist + explicit Go/No-Go sign-off for a phase,
# modeled on the MVP readiness checklist (runtime._compute_mvp_readiness /
# check_mvp_readiness): _compute_phase_certification_checklist is a static,
# read-only, side-effect-free query of the *actually recorded* status of
# every other build in the phase — never an assumption that "the last build
# finished" means everything before it did too. certify_phase_completion is
# the one explicit, auditable action that records a decision; nothing marks
# a phase certified as a side effect of a build merely completing, so
# sign-off is never implied by silence.
# ---------------------------------------------------------------------------


def _get_phase_doc(phase_code, roadmap_code=None):
	roadmap = _resolve_roadmap(roadmap_code)
	filters = {"phase_code": phase_code, "is_active": 1}
	if roadmap:
		filters["roadmap"] = roadmap.name

	matches = frappe.get_all(
		"AI Factory Roadmap Phase", filters=filters, fields=["name"], order_by="creation desc", limit=1
	)
	if not matches:
		frappe.throw(f"No active Roadmap Phase found for phase_code={phase_code}")
	return frappe.get_doc("AI Factory Roadmap Phase", matches[0].name)


def _compute_phase_certification_checklist(phase_code, exclude_build_code=None, roadmap_code=None):
	"""Checklist covering every active build in phase_code except
	exclude_build_code (the certification build itself — always excluded by
	callers, since it's never Completed while it's the one running this
	check). Reads AI Factory Roadmap Build.status directly rather than
	trusting any cached rollup, so the result always reflects the true
	completion state at the moment it's computed."""
	phase = _get_phase_doc(phase_code, roadmap_code)

	builds = frappe.get_all(
		"AI Factory Roadmap Build",
		filters={"phase": phase.name, "is_active": 1},
		fields=BUILD_FIELDS,
		order_by="sequence asc, creation asc",
	)

	checklist = [
		{
			"build_version": build.build_version,
			"build_code": build.build_code,
			"build_title": build.build_title,
			"status": build.status,
			"ok": build.status == "Completed",
			"completed_at": build.completed_at,
		}
		for build in builds
		if build.build_code != exclude_build_code
	]

	completed_builds = sum(1 for item in checklist if item["ok"])

	return {
		"phase_code": phase.phase_code,
		"phase_title": phase.phase_title,
		"checklist": checklist,
		"total_builds": len(checklist),
		"completed_builds": completed_builds,
		"all_complete": bool(checklist) and completed_builds == len(checklist),
	}


@frappe.whitelist()
def get_phase_certification_checklist(phase_code, exclude_build_code=None, roadmap_code=None):
	"""Preview a phase's certification checklist without recording anything —
	same never-raises-a-decision, side-effect-free convention as
	runtime.check_mvp_readiness. Safe to call repeatedly (e.g. from a
	dashboard) while builds are still in progress."""
	return _compute_phase_certification_checklist(phase_code, exclude_build_code=exclude_build_code, roadmap_code=roadmap_code)


# ---------------------------------------------------------------------------
# Status-changing helpers — System Manager only
# ---------------------------------------------------------------------------


def _get_build_doc(build_version, roadmap_code=None):
	roadmap = _resolve_roadmap(roadmap_code)
	filters = {"build_version": build_version, "is_active": 1}
	if roadmap:
		filters["roadmap"] = roadmap.name

	matches = frappe.get_all(
		"AI Factory Roadmap Build", filters=filters, fields=["name"], order_by="creation desc", limit=1
	)
	if not matches:
		frappe.throw(f"No active Roadmap Build found for build_version={build_version}")
	return frappe.get_doc("AI Factory Roadmap Build", matches[0].name)


def _maybe_complete_phase(phase_name):
	"""Marks a phase Completed once every one of its active builds is
	Completed. Never touches a phase that has no builds at all (nothing to
	infer completion from), and never un-completes a phase."""
	if not phase_name:
		return

	total = frappe.db.count("AI Factory Roadmap Build", filters={"phase": phase_name, "is_active": 1})
	if not total:
		return

	remaining = frappe.db.count(
		"AI Factory Roadmap Build",
		filters={"phase": phase_name, "is_active": 1, "status": ["!=", "Completed"]},
	)
	if remaining:
		return

	frappe.db.set_value(
		"AI Factory Roadmap Phase",
		phase_name,
		{"status": "Completed", "progress_percent": 100},
		update_modified=False,
	)


@frappe.whitelist()
def mark_roadmap_build_running(build_version, execution_id=None, roadmap_code=None):
	"""Move a build to Running and stamp started_at if not already set.
	System Manager only."""
	frappe.only_for("System Manager")

	def _write():
		build = _get_build_doc(build_version, roadmap_code)
		build.status = "Running"
		if not build.started_at:
			build.started_at = now_datetime()
		if execution_id:
			build.last_execution_id = execution_id
		build.save(ignore_permissions=True)
		frappe.db.commit()
		return build

	build = run_with_deadlock_retry(_write)
	_audit("Roadmap Build Status Changed", f"Build {build_version} -> Running", details=execution_id)
	refresh_roadmap_progress(build.roadmap)
	return {"name": build.name, "status": build.status}


@frappe.whitelist()
def mark_roadmap_build_completed(build_version, execution_id=None, roadmap_code=None):
	"""Move a build to Completed and stamp completed_at. If every other
	active build in its phase is also Completed, the phase itself is marked
	Completed too. System Manager only."""
	frappe.only_for("System Manager")

	def _write():
		build = _get_build_doc(build_version, roadmap_code)
		build.status = "Completed"
		build.completed_at = now_datetime()
		if execution_id:
			build.last_execution_id = execution_id
		build.save(ignore_permissions=True)
		frappe.db.commit()
		return build

	build = run_with_deadlock_retry(_write)
	_audit("Roadmap Build Status Changed", f"Build {build_version} -> Completed", details=execution_id)
	_maybe_complete_phase(build.phase)
	refresh_roadmap_progress(build.roadmap)
	return {"name": build.name, "status": build.status}


@frappe.whitelist()
def mark_roadmap_build_failed(build_version, execution_id=None, reason=None, roadmap_code=None):
	"""Move a build to Failed, appending reason (if given) to its Risk Notes
	rather than overwriting any existing notes. System Manager only."""
	frappe.only_for("System Manager")

	def _write():
		build = _get_build_doc(build_version, roadmap_code)
		build.status = "Failed"
		if execution_id:
			build.last_execution_id = execution_id
		if reason:
			build.risk_notes = f"{build.risk_notes}\n{reason}" if build.risk_notes else reason
		build.save(ignore_permissions=True)
		frappe.db.commit()
		return build

	build = run_with_deadlock_retry(_write)
	_audit(
		"Roadmap Build Status Changed",
		f"Build {build_version} -> Failed ({reason or 'no reason given'})",
		details=execution_id,
	)
	refresh_roadmap_progress(build.roadmap)
	return {"name": build.name, "status": build.status}


@frappe.whitelist()
def certify_phase_completion(phase_code, decision, exclude_build_code=None, notes=None, roadmap_code=None):
	"""Record an explicit Go/No-Go certification decision for a phase. System
	Manager only — mirrors approve_cto_plan/reject_cto_plan's "record a human
	decision, never imply one" convention.

	Always recomputes the checklist fresh (never trusts a stale prior
	snapshot) and refuses to certify "Go" if any other build in the phase
	isn't actually Completed yet, so a certification can never misrepresent
	the state it claims to certify — "No-Go" is always available to record
	the true, current state instead of silently skipping certification."""
	frappe.only_for("System Manager")

	if decision not in ("Go", "No-Go"):
		frappe.throw('decision must be "Go" or "No-Go".')

	result = _compute_phase_certification_checklist(phase_code, exclude_build_code=exclude_build_code, roadmap_code=roadmap_code)

	if decision == "Go" and not result["all_complete"]:
		incomplete = ", ".join(item["build_version"] for item in result["checklist"] if not item["ok"])
		frappe.throw(f'Cannot certify "Go" — the following builds are not yet Completed: {incomplete}.')

	snapshot = frappe.as_json(result)

	def _write():
		phase = _get_phase_doc(phase_code, roadmap_code)
		phase.certification_status = decision
		phase.certified_by = frappe.session.user
		phase.certified_at = now_datetime()
		phase.certification_notes = notes
		phase.certification_checklist_snapshot = snapshot
		phase.save(ignore_permissions=True)
		frappe.db.commit()
		return phase

	phase = run_with_deadlock_retry(_write)
	_audit(
		"Phase Certification Recorded",
		f"{phase.phase_title} certified {decision} by {frappe.session.user} "
		f"({result['completed_builds']}/{result['total_builds']} builds Completed)",
		details=snapshot,
	)
	return {
		"phase_code": phase.phase_code,
		"certification_status": phase.certification_status,
		"certified_by": phase.certified_by,
		"certified_at": phase.certified_at,
		"checklist": result["checklist"],
	}


@frappe.whitelist()
def refresh_roadmap_progress(roadmap_code=None):
	"""Recompute total/completed phase and build counts, progress_percent,
	active_phase, and active_build on the roadmap (and each phase's own
	build rollup) from the current Phase/Build records — these fields are a
	cached rollup, this is what keeps them honest. System Manager only;
	called automatically after initialize/mark_*, so callers rarely need to
	invoke it directly."""
	frappe.only_for("System Manager")

	roadmap = _resolve_roadmap(roadmap_code)
	if not roadmap:
		frappe.throw("No active roadmap found to refresh.")

	phases = frappe.get_all(
		"AI Factory Roadmap Phase",
		filters={"roadmap": roadmap.name, "is_active": 1},
		fields=["name", "phase_code", "status"],
		order_by="sequence asc",
	)
	builds = frappe.get_all(
		"AI Factory Roadmap Build",
		filters={"roadmap": roadmap.name, "is_active": 1},
		fields=["name", "phase", "status", "build_version", "sequence"],
	)

	total_phases = len(phases)
	completed_phases = len([p for p in phases if p.status == "Completed"])
	total_builds = len(builds)
	completed_builds_list = [b for b in builds if b.status == "Completed"]
	completed_builds = len(completed_builds_list)
	progress_percent = round((completed_builds / total_builds) * 100, 2) if total_builds else 0

	# current_version tracks the highest-sequence Completed build — recomputed
	# here (rather than left as a static seed value) so it can never go stale
	# the way it did before this build: falls back to the roadmap's own
	# start_version if nothing is Completed yet.
	current_version = (
		max(completed_builds_list, key=lambda b: cint(b.sequence)).build_version
		if completed_builds_list
		else roadmap.start_version
	)

	builds_by_phase = {}
	for b in builds:
		builds_by_phase.setdefault(b.phase, []).append(b)

	def _write_phase_rollups():
		for phase in phases:
			phase_builds = builds_by_phase.get(phase.name, [])
			phase_total = len(phase_builds)
			phase_completed = len([b for b in phase_builds if b.status == "Completed"])
			phase_progress = round((phase_completed / phase_total) * 100, 2) if phase_total else 0
			frappe.db.set_value(
				"AI Factory Roadmap Phase",
				phase.name,
				{
					"total_builds": phase_total,
					"completed_builds": phase_completed,
					"progress_percent": phase_progress,
				},
				update_modified=False,
			)
		frappe.db.commit()

	run_with_deadlock_retry(_write_phase_rollups)

	next_build_info = get_next_roadmap_build(roadmap.roadmap_code)
	next_build = next_build_info.get("build")
	blocked_build = next_build_info.get("blocked_build")
	active_build_code = next_build.build_code if next_build else (blocked_build.build_code if blocked_build else None)

	active_phase_code = None
	for phase in phases:
		if phase.status in ("Running", "Pending", "Blocked"):
			active_phase_code = phase.phase_code
			break

	def _write_roadmap():
		frappe.db.set_value(
			"AI Factory Roadmap",
			roadmap.name,
			{
				"total_phases": total_phases,
				"completed_phases": completed_phases,
				"total_builds": total_builds,
				"completed_builds": completed_builds,
				"progress_percent": progress_percent,
				"active_phase": active_phase_code,
				"active_build": active_build_code,
				"current_version": current_version,
			},
			update_modified=False,
		)
		frappe.db.commit()

	run_with_deadlock_retry(_write_roadmap)

	_audit(
		"Roadmap Progress Refreshed",
		f"{roadmap.roadmap_code}: {completed_builds}/{total_builds} builds ({progress_percent}%)",
	)
	_audit(
		"Roadmap Next Build Calculated",
		f"{roadmap.roadmap_code}: next build = {active_build_code or 'none'}",
	)

	return get_roadmap_progress(roadmap.roadmap_code)


# ---------------------------------------------------------------------------
# Seeding
# ---------------------------------------------------------------------------


_ROADMAP_DESCRIPTIVE_FIELDS = ("roadmap_name", "roadmap_type", "official_description", "description", "target_version")
_PHASE_DESCRIPTIVE_FIELDS = (
	"phase_title",
	"phase_number",
	"objective",
	"description",
	"start_version",
	"end_version",
	"depends_on_phase",
	"default_automation_mode",
	"sequence",
)
_BUILD_DESCRIPTIVE_FIELDS = (
	"build_title",
	"objective",
	"description",
	"business_value",
	"approval_policy",
	"automation_mode",
	"default_division",
	"primary_agent",
	"supporting_agents",
	"estimated_complexity",
	"acceptance_criteria",
	"validation_checklist",
	"dependency_versions",
	"sequence",
)


def _seed_master_roadmap(force=False):
	"""Create the master roadmap + its seed phases/builds if missing.
	Idempotent — an existing roadmap/phase/build (matched by roadmap_code /
	roadmap+phase_code / build_code) is never re-created. force=True
	additionally refreshes each record's descriptive seed fields back to
	the current seed source — status, progress counters, started_at/
	completed_at, and last_execution_id are never touched by force, so an
	already Completed/Running/Failed build stays exactly as it is."""
	created_roadmap = False
	created_phases = []
	created_builds = []
	updated_descriptive = False

	roadmap_code = MASTER_ROADMAP_SEED["roadmap_code"]

	if not frappe.db.exists("AI Factory Roadmap", roadmap_code):
		roadmap = frappe.new_doc("AI Factory Roadmap")
		roadmap.update(MASTER_ROADMAP_SEED)
		roadmap.insert(ignore_permissions=True)
		created_roadmap = True
	else:
		roadmap = frappe.get_doc("AI Factory Roadmap", roadmap_code)
		if force:
			for field in _ROADMAP_DESCRIPTIVE_FIELDS:
				roadmap.set(field, MASTER_ROADMAP_SEED.get(field))
			roadmap.save(ignore_permissions=True)
			updated_descriptive = True

	phase_names_by_code = {}

	for phase_seed in PHASE_SEED:
		phase_fields = {k: v for k, v in phase_seed.items() if k != "builds"}

		existing_phase = frappe.get_all(
			"AI Factory Roadmap Phase",
			filters={"roadmap": roadmap.name, "phase_code": phase_seed["phase_code"], "is_active": 1},
			fields=["name"],
			limit=1,
		)
		if existing_phase:
			phase_name = existing_phase[0].name
			phase_names_by_code[phase_seed["phase_code"]] = phase_name
			if force:
				phase_doc = frappe.get_doc("AI Factory Roadmap Phase", phase_name)
				for field in _PHASE_DESCRIPTIVE_FIELDS:
					phase_doc.set(field, phase_fields.get(field))
				phase_doc.save(ignore_permissions=True)
				updated_descriptive = True
		else:
			phase_doc = frappe.new_doc("AI Factory Roadmap Phase")
			phase_doc.roadmap = roadmap.name
			phase_doc.update(phase_fields)
			phase_doc.insert(ignore_permissions=True)
			phase_name = phase_doc.name
			phase_names_by_code[phase_seed["phase_code"]] = phase_name
			created_phases.append(phase_seed["phase_code"])

		for build_seed in phase_seed.get("builds", []):
			build_code = build_seed["build_code"]

			if frappe.db.exists("AI Factory Roadmap Build", build_code):
				if force:
					build_doc = frappe.get_doc("AI Factory Roadmap Build", build_code)
					for field in _BUILD_DESCRIPTIVE_FIELDS:
						if field in build_seed:
							build_doc.set(field, build_seed.get(field))
					build_doc.save(ignore_permissions=True)
					updated_descriptive = True
				continue

			build_doc = frappe.new_doc("AI Factory Roadmap Build")
			build_doc.roadmap = roadmap.name
			build_doc.phase = phase_name
			build_doc.update(build_seed)
			build_doc.insert(ignore_permissions=True)
			created_builds.append(build_code)

	frappe.db.commit()

	if created_roadmap or created_phases or created_builds or updated_descriptive:
		ROADMAP_LOGGER.info(
			"Roadmap seed: created_roadmap=%s created_phases=%s created_builds=%s updated_descriptive=%s",
			created_roadmap,
			len(created_phases),
			len(created_builds),
			updated_descriptive,
		)
	else:
		ROADMAP_LOGGER.info("Master roadmap already fully seeded — nothing to do.")

	return {
		"created_roadmap": created_roadmap,
		"created_phases": created_phases,
		"created_builds": created_builds,
		"updated_descriptive": updated_descriptive,
	}


@frappe.whitelist()
def initialize_factory_roadmap(force=False):
	"""Create the master AI Factory Roadmap (+ its seed phases/builds) if
	missing. Idempotent — safe to call from a patch, the console, or by
	hand more than once; nothing that already exists is ever re-created.
	System Manager only (patches run as Administrator, which always has
	the role, so `bench migrate` is unaffected).

	force=False (default): if the roadmap already exists, it — and every
	existing phase/build — is left completely untouched, including any
	manual edits a System Manager has made. Only genuinely missing
	phases/builds (e.g. from a future seed update) are added.

	force=True: additionally refreshes descriptive seed fields (titles,
	objectives, descriptions, business value, criteria, agent/division
	defaults) on already-existing records back to the current seed
	source. Never touches status, progress counters, started_at/
	completed_at, or last_execution_id."""
	frappe.only_for("System Manager")

	force = cint(force)
	result = _seed_master_roadmap(force=bool(force))
	refresh_roadmap_progress(MASTER_ROADMAP_CODE)

	_audit(
		"Roadmap Initialized",
		f"Roadmap {MASTER_ROADMAP_CODE} initialized (force={bool(force)})",
		details=str(result),
	)

	return result
