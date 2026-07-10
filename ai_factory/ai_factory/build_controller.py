# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Autonomous Build Controller Foundation (v15.2.2 / Phase 2.2).

Connects the roadmap/planning system (15.2.0 Roadmap Runner, 15.2.1 AI CTO
Planning Engine) to the existing Phase 1 runtime execution pipeline for the
first time: Roadmap Runner -> AI CTO Planning Engine -> Prompt Compiler ->
existing Claude Code runtime pipeline -> Review/Test -> Deployment ->
Audit -> Roadmap update.

This module deliberately reuses the existing runtime pipeline rather than
reimplementing any part of it — it creates a normal AI Command and starts
it through the exact same `ai_factory.api.create_ai_command` /
`ai_factory.ai_factory.runtime.start_development_execution` entry points
every CEO Command already goes through, so preflight validation, the
Claude Code connector, file change capture, tests, deployment, audit
logging, and execution locking are never bypassed. The one addition to
runtime.py itself is a single, backward-compatible branch in
`_build_cto_plan` that uses `build_roadmap_execution_plan` (this module)
instead of the generic CEO-command-based plan text when an AI Command
carries a `roadmap_build` reference — every other AI Command (freehand
CEO Commands, unaffected) takes the exact same path as before.

Safety posture: Manual mode runs one build and stops. Semi-Autonomous
mode runs one build, updates the roadmap, and waits for a human to
approve continuing. Autonomous mode may continue on its own, but only
while every gate in `_autonomous_stop_reason` passes — a failed
execution, incomplete dependencies, a human-approval-required policy,
Critical complexity, a runtime conflict, an unready/blocked agent, or
`max_auto_steps` being reached all stop it immediately. Default
`max_auto_steps` is 1; nothing here starts an execution outside the
existing execution lock, and nothing here invents a new safety rule the
existing runtime doesn't already enforce (enable_real_development,
enable_claude_execution, blocked-command list, etc. all still apply
exactly as before, since every execution still goes through
start_development_execution)."""

import logging
import re
from json import dumps as json_dumps

import frappe
from frappe.utils import cint, now_datetime

from ai_factory.ai_factory.cto_planning import (
	WORKSPACE_UPDATE_REQUIRED_IMPACT_TYPES,
	_strip_html,
	check_build_dependencies,
	generate_cto_plan_for_next_build,
	select_agents_for_roadmap_build,
)
from ai_factory.ai_factory.roadmap import _resolve_roadmap, get_next_roadmap_build
from ai_factory.utils.db_retry import run_with_deadlock_retry

BUILD_CONTROLLER_LOGGER = frappe.logger("ai_factory_build_controller", allow_site=True)
BUILD_CONTROLLER_LOGGER.setLevel(logging.INFO)

CONTROLLER_FIELDS = [
	"name",
	"controller_name",
	"controller_code",
	"roadmap",
	"cto_plan",
	"roadmap_build",
	"build_version",
	"build_title",
	"controller_status",
	"automation_mode",
	"execution_scope",
	"approval_required",
	"approval_status",
	"approval_reason",
	"approved_by",
	"approved_at",
	"execution_id",
	"runtime_status",
	"started_at",
	"completed_at",
	"selected_primary_agent",
	"continue_after_success",
	"max_auto_steps",
	"current_step_number",
	"is_active",
	"result_summary",
	"failure_reason",
	"workspace_impact",
	"workspace_update_required",
	"workspace_update_status",
	"workspace_validation_status",
	"workspace_validation_error",
]

# NON-TERMINAL controller states — a controller in one of these still
# "owns" its roadmap_build, so create_build_controller_for_plan returns it
# instead of creating a duplicate.
_ACTIVE_CONTROLLER_STATUSES = ("Draft", "Ready", "Running", "Waiting Approval", "Paused", "Blocked")

# "Never continue if approval_policy is CEO Approval Required or System
# Manager Approval Required" (spec section 8).
APPROVAL_POLICIES_REQUIRING_HUMAN = {"CEO Approval Required", "System Manager Approval Required"}

CONTROLLER_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

_AUDIT_DETAIL_TRUNCATE = 1500


def _truncate(text, limit=_AUDIT_DETAIL_TRUNCATE):
	if not text:
		return text
	return text if len(text) <= limit else text[:limit] + "…"


def _audit_controller(controller, event_type, message, details=None):
	"""Never raises — audit logging must not be able to break the build
	controller. Tagged against the controller's linked execution_id once
	one exists, so the entry also shows up on that AI Command's own audit
	timeline; untagged (ai_command=None) before an execution exists yet."""
	try:
		from ai_factory.ai_factory.runtime import create_audit_log

		ai_command = getattr(controller, "execution_id", None) or None
		create_audit_log(ai_command, event_type, message, event_details=_truncate(details) if details else None)
	except Exception:
		BUILD_CONTROLLER_LOGGER.exception("Failed to write build controller audit log: %s", message)


def _field(obj, name, default=None):
	if isinstance(obj, dict):
		return obj.get(name, default)
	return getattr(obj, name, default)


# ---------------------------------------------------------------------------
# Roadmap-to-prompt plan generation
# ---------------------------------------------------------------------------


def build_roadmap_execution_plan(roadmap_build, cto_plan, automation_mode=None):
	"""Compose the full Claude-facing development plan text for a
	roadmap-launched execution, from the roadmap build + its CTO plan. Pure
	function — no DB writes, never invokes Claude Code. roadmap_build/
	cto_plan may be Documents or dicts; cto_plan may be None (falls back to
	the roadmap build's own fields only).

	This is what ai_factory.ai_factory.runtime._build_cto_plan calls (via a
	small branch added there) instead of its generic CEO-command-based plan
	text, whenever the AI Command carries a roadmap_build reference — see
	that function's docstring. The returned text becomes the AI Command's
	`ai_cto_plan`, which the existing runtime pipeline already concatenates
	verbatim into the final Claude Code prompt — no other change to prompt
	compilation was needed to get roadmap/plan content in front of Claude."""
	from ai_factory.utils.release import get_ai_factory_release_info

	release_info = get_ai_factory_release_info()

	build_version = _field(roadmap_build, "build_version")
	build_title = _field(roadmap_build, "build_title")
	objective = _strip_html(_field(roadmap_build, "objective")) or "Not specified."
	acceptance_criteria = _strip_html(_field(roadmap_build, "acceptance_criteria")) or "Not specified."
	validation_checklist = _strip_html(_field(roadmap_build, "validation_checklist")) or "Not specified."

	if cto_plan:
		development_plan = _strip_html(_field(cto_plan, "development_plan")) or "Not specified."
		technical_scope = _strip_html(_field(cto_plan, "technical_scope")) or "Not specified."
		selected_agents_summary = _strip_html(_field(cto_plan, "selected_agents_summary")) or "Not specified."
		dependencies_summary = _strip_html(_field(cto_plan, "dependencies_summary")) or "Not specified."
		risk_summary = _strip_html(_field(cto_plan, "risk_summary")) or "Not specified."
	else:
		development_plan = "No AI Factory CTO Plan is linked to this execution — proceed using the objective and acceptance criteria below only."
		technical_scope = "Not specified."
		selected_agents_summary = "Not specified."
		dependencies_summary = "Not specified."
		risk_summary = "Not specified."

	primary_agent = _field(roadmap_build, "primary_agent") or (cto_plan and _field(cto_plan, "primary_agent")) or "Unassigned"
	automation_mode = automation_mode or "Manual"

	return f"""# AI Factory Roadmap Execution — {primary_agent} Role

## Official AI Factory Description
{release_info.get("version_policy", "")}
AI Software Factory v{release_info.get("ai_factory_version", "")} is an autonomous software development platform
specialized for building, testing, reviewing, and deploying Frappe/ERPNext and ERPCloud applications.

## Current Version
{release_info.get("ai_factory_version", "")}

## Target Build Version
{build_version} — {build_title}

## Roadmap Build Objective
{objective}

## Development Plan (from AI CTO Plan)
{development_plan}

## Technical Scope
{technical_scope}

## Acceptance Criteria
{acceptance_criteria}

## Validation Checklist
{validation_checklist}

## Selected Agents
{selected_agents_summary}

## Dependencies Summary
{dependencies_summary}

## Risk Summary
{risk_summary}

## Automation Mode
{automation_mode} — Semi-Autonomous/Autonomous modes still run this single build through the exact same
preflight/test/build/migrate/audit pipeline as a Manual execution; automation only affects whether a human
is asked to approve continuing to the *next* roadmap build afterward, never whether this one runs safely.

## Safety Rules
- Do not delete existing business logic.
- Do not push to git.
- Do not deploy.
- Do not modify unrelated apps — stay within the target app only.
- Do not run destructive commands (rm -rf, sudo, docker, git push, bench drop-site, bench uninstall-app,
  bench destroy, chmod 777, chown).

## Final Output Requirements
Summarize: files changed, logic added, and how each acceptance criterion above was met. Note any acceptance
criterion that could not be satisfied and why, rather than silently skipping it.
"""


# ---------------------------------------------------------------------------
# Controller creation
# ---------------------------------------------------------------------------


def _next_controller_code(build_code):
	base = f"controller_{build_code[len('build_'):]}" if build_code.startswith("build_") else f"controller_{build_code}"
	if not frappe.db.exists("AI Factory Build Controller", base):
		return base
	suffix = 2
	while frappe.db.exists("AI Factory Build Controller", f"{base}_v{suffix}"):
		suffix += 1
	return f"{base}_v{suffix}"


def _get_active_controller_for_build(roadmap_build_name):
	matches = frappe.get_all(
		"AI Factory Build Controller",
		filters={
			"roadmap_build": roadmap_build_name,
			"is_active": 1,
			"controller_status": ["in", _ACTIVE_CONTROLLER_STATUSES],
		},
		fields=["name"],
		order_by="creation desc",
		limit=1,
	)
	return frappe.get_doc("AI Factory Build Controller", matches[0].name) if matches else None


@frappe.whitelist()
def create_build_controller_for_plan(cto_plan_name, automation_mode=None, execution_scope="Full Pipeline"):
	"""Create (or return the existing active controller for) a Build
	Controller from an existing AI Factory CTO Plan. System Manager only.
	Idempotent per roadmap_build — never creates a duplicate while one is
	still active (Draft/Ready/Running/Waiting Approval/Paused/Blocked).

	A Blocked CTO Plan still gets a controller (status Blocked, not
	refused outright) — this preserves visibility into *why* a build can't
	run yet, matching how a Blocked CTO Plan/Roadmap Build are themselves
	always created rather than silently skipped. run_build_controller is
	what actually refuses to start execution for a Blocked controller.

	15.3.4 — Preserve Automation Mode: an explicitly-requested automation_mode
	is never silently dropped. If an active controller already exists for this
	build with a *different* automation_mode than what's explicitly being
	requested now, this refuses to reuse it — raising a clear configuration
	error instead of either (a) silently running the stale mode or (b)
	rewriting automation_mode on a controller that may already be Running
	(never done — see the module docstring's safety posture). The caller
	(e.g. run_next_roadmap_build) must not swallow this exception; the CEO has
	to reject/complete the existing controller first."""
	frappe.only_for("System Manager")

	cto_plan = frappe.get_doc("AI Factory CTO Plan", cto_plan_name)
	if not cto_plan.roadmap_build:
		frappe.throw(f"CTO Plan {cto_plan.plan_code} has no linked Roadmap Build — cannot create a Build Controller for it.")

	existing = _get_active_controller_for_build(cto_plan.roadmap_build)
	if existing:
		if automation_mode and existing.automation_mode and existing.automation_mode != automation_mode:
			frappe.throw(
				f"{existing.controller_code} for build {existing.build_version} already exists with Automation "
				f"Mode '{existing.automation_mode}' (status: {existing.controller_status}), but '{automation_mode}' "
				f"was requested. Reject or wait for that controller to finish before requesting a different "
				f"automation mode for this build.",
				title="Automation Mode Mismatch",
			)
		return existing

	approval_required = cint(cto_plan.approval_required)
	# Semi-Autonomous always waits for an explicit CEO approval before its
	# first run — never inferred from the plan's own dependency/policy
	# computation alone, which could otherwise leave a Semi-Autonomous
	# controller auto-Ready and run_next_roadmap_build starting it with no
	# human in the loop (see run_next_roadmap_build: it only auto-starts a
	# controller whose status is already "Ready"). Autonomous mode is
	# deliberately excluded — its whole point is running without a human
	# approval step, gated instead by _autonomous_stop_reason.
	if automation_mode == "Semi-Autonomous":
		approval_required = 1
	if cto_plan.planning_status == "Blocked":
		controller_status = "Blocked"
	elif approval_required:
		controller_status = "Waiting Approval"
	else:
		controller_status = "Ready"

	def _insert():
		controller = frappe.new_doc("AI Factory Build Controller")
		controller.controller_name = f"Build Controller — {cto_plan.build_version} {cto_plan.build_title}"
		controller.controller_code = _next_controller_code(f"build_{cto_plan.build_version.replace('.', '_')}")
		controller.roadmap = cto_plan.roadmap
		controller.cto_plan = cto_plan.name
		controller.roadmap_build = cto_plan.roadmap_build
		controller.build_version = cto_plan.build_version
		controller.build_title = cto_plan.build_title
		controller.controller_status = controller_status
		controller.automation_mode = automation_mode or cto_plan.automation_mode or "Manual"
		controller.execution_scope = execution_scope or cto_plan.execution_scope or "Full Pipeline"
		controller.approval_required = 1 if approval_required else 0
		controller.approval_status = "Pending" if approval_required else "Not Required"
		controller.approval_reason = cto_plan.approval_reason
		controller.selected_primary_agent = cto_plan.primary_agent
		controller.selected_agents_summary = cto_plan.selected_agents_summary
		# 15.4.9 — Workspace Synchronization for New Features (Requirement 6):
		# copied from the plan at creation time so the controller carries its
		# own Definition-of-Done gate independent of whether the plan is
		# later edited — see finalize_build_controller's Builder Completion
		# Rule enforcement, which reads workspace_update_required back.
		controller.workspace_impact = cto_plan.build_impact_type or "Backend Only"
		workspace_update_required = controller.workspace_impact in WORKSPACE_UPDATE_REQUIRED_IMPACT_TYPES
		controller.workspace_update_required = 1 if workspace_update_required else 0
		controller.workspace_update_status = "Pending" if workspace_update_required else "Not Required"
		controller.workspace_validation_status = "Pending" if workspace_update_required else "Not Required"
		controller.max_auto_steps = 1
		controller.current_step_number = 0
		controller.is_active = 1
		controller.insert(ignore_permissions=True)
		frappe.db.commit()
		return controller

	controller = run_with_deadlock_retry(_insert)
	_audit_controller(
		controller,
		"Build Controller Created",
		f"{controller.controller_code} created for build {controller.build_version} (status={controller.controller_status})",
	)
	return controller


@frappe.whitelist()
def create_build_controller_for_next_build(roadmap_code=None, automation_mode=None, execution_scope="Full Pipeline"):
	"""Generate (or reuse) the CTO Plan for the roadmap's next eligible
	build, then create (or reuse) a Build Controller for it. System
	Manager only."""
	frappe.only_for("System Manager")

	roadmap = _resolve_roadmap(roadmap_code)
	if not roadmap:
		frappe.throw("No active roadmap found to build against.")

	cto_plan = generate_cto_plan_for_next_build(roadmap_code=roadmap.roadmap_code, automation_mode=automation_mode)
	return create_build_controller_for_plan(cto_plan.name, automation_mode=automation_mode, execution_scope=execution_scope)


# ---------------------------------------------------------------------------
# Approval
# ---------------------------------------------------------------------------


@frappe.whitelist()
def approve_build_controller(controller_name):
	"""Approve a Build Controller waiting on approval. System Manager only.
	Approving only clears the controller to Ready — it does not itself
	start execution; call run_build_controller (or run_next_roadmap_build)
	afterward."""
	frappe.only_for("System Manager")

	def _write():
		controller = frappe.get_doc("AI Factory Build Controller", controller_name)
		if controller.approval_status != "Pending":
			frappe.throw(
				f"Build Controller {controller.controller_code} is not Pending approval "
				f"(approval_status: {controller.approval_status})."
			)
		controller.approval_status = "Approved"
		controller.approved_by = frappe.session.user
		controller.approved_at = now_datetime()
		if controller.controller_status == "Waiting Approval":
			controller.controller_status = "Ready"
		controller.save(ignore_permissions=True)
		frappe.db.commit()
		return controller

	controller = run_with_deadlock_retry(_write)
	_audit_controller(
		controller, "Build Controller Approved", f"CEO approved build controller {controller.controller_code} ({frappe.session.user})"
	)
	return {"name": controller.name, "controller_status": controller.controller_status, "approval_status": controller.approval_status}


@frappe.whitelist()
def reject_build_controller(controller_name, reason=None):
	"""Reject a Build Controller waiting on approval. System Manager only.
	Moves controller_status to Cancelled — a rejected controller never
	runs; create a fresh one (create_build_controller_for_plan /
	create_build_controller_for_next_build) if the build should be
	attempted again later."""
	frappe.only_for("System Manager")

	def _write():
		controller = frappe.get_doc("AI Factory Build Controller", controller_name)
		controller.approval_status = "Rejected"
		if reason:
			controller.approval_reason = reason
		controller.controller_status = "Cancelled"
		controller.save(ignore_permissions=True)
		frappe.db.commit()
		return controller

	controller = run_with_deadlock_retry(_write)
	_audit_controller(
		controller,
		"Build Controller Rejected",
		f"CEO rejected build controller {controller.controller_code} ({frappe.session.user})" + (f": {reason}" if reason else ""),
	)
	return {"name": controller.name, "controller_status": controller.controller_status, "approval_status": controller.approval_status}


@frappe.whitelist()
def approve_and_run_build_controller(controller_name):
	"""'Update and Run' — approve a Build Controller waiting on approval AND
	immediately resume/run it, in one action. System Manager only. Never
	bypasses approval: this only ever runs a controller that requires (and
	has just received) explicit approval — a controller that doesn't
	require approval already reaches Ready without this function being
	involved, and Semi-Autonomous mode's own approval gate (set by
	create_build_controller_for_plan from the CTO Plan's approval_required)
	is exactly what this approves, never skipped."""
	frappe.only_for("System Manager")

	approve_build_controller(controller_name)
	result = run_build_controller(controller_name)

	controller = frappe.get_doc("AI Factory Build Controller", controller_name)
	_audit_controller(
		controller,
		"CEO Approved And Ran Build Controller",
		f"CEO approved and ran build controller {controller.controller_code} ({frappe.session.user})",
	)

	return result


# ---------------------------------------------------------------------------
# Execution wiring — reuses the existing Phase 1 runtime pipeline entirely
# ---------------------------------------------------------------------------


def _mark_controller_blocked(controller_name, reason):
	def _write():
		doc = frappe.get_doc("AI Factory Build Controller", controller_name)
		doc.controller_status = "Blocked"
		doc.failure_reason = reason
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		return doc

	return run_with_deadlock_retry(_write)


@frappe.whitelist()
def pause_build_controller(controller_name):
	"""Request cancellation of a Running Build Controller's linked
	execution via the existing runtime cancel_execution (cooperative — the
	current stage finishes, then the next one is skipped rather than a
	mid-subprocess force-kill), and mark the controller Paused. System
	Manager only. Reuses the exact same cancellation mechanism a CEO
	Command uses — does not duplicate it."""
	frappe.only_for("System Manager")

	controller = frappe.get_doc("AI Factory Build Controller", controller_name)
	if controller.controller_status != "Running":
		frappe.throw(f"Build Controller {controller.controller_code} is not Running (status: {controller.controller_status}).")
	if not controller.execution_id:
		frappe.throw(f"Build Controller {controller.controller_code} has no linked execution to pause.")

	from ai_factory.ai_factory.runtime import cancel_execution

	cancel_execution(controller.execution_id)

	def _write():
		doc = frappe.get_doc("AI Factory Build Controller", controller_name)
		doc.controller_status = "Paused"
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		return doc

	controller = run_with_deadlock_retry(_write)
	_audit_controller(controller, "Build Controller Blocked", "Paused by System Manager — cancellation requested on linked execution.")
	return {"name": controller.name, "controller_status": controller.controller_status}


@frappe.whitelist()
def run_build_controller(controller_name):
	"""Start the given Build Controller's execution through the existing
	Phase 1 runtime pipeline. System Manager only.

	Never bypasses preflight validation, the Claude Code connector, file
	change capture, tests, deployment, audit logging, or execution locking
	— creates a normal AI Command and starts it through the exact same
	ai_factory.api.create_ai_command / runtime.start_development_execution
	entry points a CEO Command uses. The only roadmap-specific behavior is
	which plan text ends up in that AI Command's ai_cto_plan field (see
	build_roadmap_execution_plan and the small branch in
	runtime._build_cto_plan)."""
	frappe.only_for("System Manager")

	controller = frappe.get_doc("AI Factory Build Controller", controller_name)

	if controller.controller_status == "Running":
		frappe.throw(f"Build Controller {controller.controller_code} is already Running.")
	if controller.controller_status in ("Completed", "Cancelled"):
		frappe.throw(f"Build Controller {controller.controller_code} has already finished (status: {controller.controller_status}).")
	if controller.controller_status == "Blocked":
		frappe.throw(f"Build Controller {controller.controller_code} is Blocked — its CTO Plan or dependencies are not ready.")

	if cint(controller.approval_required) and controller.approval_status != "Approved":
		def _write_waiting():
			doc = frappe.get_doc("AI Factory Build Controller", controller_name)
			doc.controller_status = "Waiting Approval"
			doc.save(ignore_permissions=True)
			frappe.db.commit()
			return doc

		controller = run_with_deadlock_retry(_write_waiting)
		_audit_controller(controller, "Build Controller Blocked", "Waiting on approval before execution can start.")
		return {"name": controller.name, "controller_status": controller.controller_status}

	# "Do not run if another runtime execution is active." / "Always respect execution lock."
	from ai_factory.ai_factory.runtime import check_execution_lock

	allowed, lock_message = check_execution_lock()
	if not allowed:
		_audit_controller(controller, "Build Controller Blocked", lock_message)
		frappe.throw(lock_message)

	# "Do not run if another build controller is Running."
	other_running = get_active_build_controller()
	if other_running and other_running.get("name") != controller.name:
		message = f"Another Build Controller ({other_running.get('controller_code')}) is currently Running."
		_audit_controller(controller, "Build Controller Blocked", message)
		frappe.throw(message)

	# Re-verify dependencies fresh — roadmap state may have moved since the plan was generated.
	dependency_result = check_build_dependencies(controller.roadmap_build)
	if not dependency_result["satisfied"]:
		controller = _mark_controller_blocked(controller_name, dependency_result["reason"])
		_audit_controller(controller, "Build Controller Blocked", dependency_result["reason"])
		return {"name": controller.name, "controller_status": controller.controller_status}

	# Re-verify the selected agent's readiness fresh.
	if controller.selected_primary_agent:
		from ai_factory.ai_factory.certification import check_agent_readiness_for_assignment

		agent_allowed, agent_reason = check_agent_readiness_for_assignment(controller.selected_primary_agent)
		if not agent_allowed:
			controller = _mark_controller_blocked(controller_name, agent_reason)
			_audit_controller(controller, "Build Controller Blocked", agent_reason)
			return {"name": controller.name, "controller_status": controller.controller_status}

	roadmap_build = frappe.get_doc("AI Factory Roadmap Build", controller.roadmap_build)
	cto_plan = frappe.get_doc("AI Factory CTO Plan", controller.cto_plan) if controller.cto_plan else None
	plan_preview = build_roadmap_execution_plan(roadmap_build, cto_plan, controller.automation_mode)

	command_title = f"Execute roadmap build {controller.build_version} — {controller.build_title}"
	command_message = _strip_html(roadmap_build.objective) or controller.build_title

	# NOT "ai_factory" — as of 15.2.3, ai_factory.ai_factory.runtime.
	# CORE_APPS_NEVER_TARGETABLE only forbids {"frappe", "erpnext"};
	# ai_factory itself is technically permitted as a project_app. Whether
	# the Build Controller should actually start pointing live roadmap
	# executions at its own running source is a separate, deliberate
	# decision this build does not make unilaterally — until a human
	# explicitly opts into that, the configured target_app_name (same app
	# the rest of the Phase 1 runtime already targets) is used instead, so
	# self-modifying execution stays opt-in rather than a side effect of
	# the 15.2.3 safety-guard narrowing.
	from ai_factory.ai_factory.runtime import get_settings

	target_project_app = get_settings().target_app_name or "ai_assistant"

	from ai_factory.api import create_ai_command

	result = create_ai_command(
		command_message=command_message,
		command_title=command_title,
		project_app=target_project_app,
		execution_mode=controller.execution_scope,
		automation_mode=controller.automation_mode,
	)
	ai_command = result["ai_command"]

	frappe.db.set_value(
		"AI Command",
		ai_command,
		{"roadmap_build": controller.roadmap_build, "cto_plan": controller.cto_plan, "build_controller": controller.name},
	)
	frappe.db.commit()

	from ai_factory.ai_factory.roadmap import mark_roadmap_build_running

	mark_roadmap_build_running(controller.build_version, execution_id=ai_command, roadmap_code=controller.roadmap)

	def _write_running():
		doc = frappe.get_doc("AI Factory Build Controller", controller_name)
		doc.controller_status = "Running"
		doc.execution_id = ai_command
		doc.runtime_status = "Planning"
		doc.started_at = now_datetime()
		doc.generated_prompt_summary = _truncate(plan_preview)
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		return doc

	controller = run_with_deadlock_retry(_write_running)

	_audit_controller(controller, "Build Controller Started", f"Execution {ai_command} created for build {controller.build_version}")
	_audit_controller(
		controller,
		"Prompt Generated From Roadmap",
		f"Roadmap-based development plan prepared for {ai_command}",
		details=plan_preview,
	)

	from ai_factory.ai_factory.runtime import start_development_execution

	try:
		start_development_execution(ai_command, execution_mode=controller.execution_scope)
	except Exception as exc:
		error_message = str(exc)[:500]

		def _write_start_failed():
			doc = frappe.get_doc("AI Factory Build Controller", controller_name)
			doc.controller_status = "Failed"
			doc.failure_reason = f"Failed to start runtime execution: {error_message}"
			doc.completed_at = now_datetime()
			doc.save(ignore_permissions=True)
			frappe.db.commit()
			return doc

		controller = run_with_deadlock_retry(_write_start_failed)

		from ai_factory.ai_factory.roadmap import mark_roadmap_build_failed

		mark_roadmap_build_failed(
			controller.build_version, execution_id=ai_command, reason=controller.failure_reason, roadmap_code=controller.roadmap
		)
		_audit_controller(controller, "Build Failed", controller.failure_reason)
		frappe.throw(error_message)

	_audit_controller(controller, "Runtime Execution Linked", f"{ai_command} linked to controller {controller.controller_code}")

	return {"name": controller.name, "controller_status": "Running", "execution_id": ai_command}


# ---------------------------------------------------------------------------
# Result sync
# ---------------------------------------------------------------------------


@frappe.whitelist()
def update_controller_from_execution(controller_name, execution_id=None):
	"""Sync a Build Controller's runtime_status from the AI Command it
	started, finalizing it once that execution reaches a terminal state.
	Safe to call repeatedly (e.g. from a Dashboard refresh) — never
	raises. Runtime/system logic may call this to keep controller status
	current without requiring System Manager privileges itself; the
	underlying finalize_build_controller/roadmap mutations remain System
	Manager gated."""
	try:
		controller = frappe.get_doc("AI Factory Build Controller", controller_name)
		execution_id = execution_id or controller.execution_id
		if not execution_id or not frappe.db.exists("AI Command", execution_id):
			return {"name": controller.name, "controller_status": controller.controller_status}

		command = frappe.db.get_value(
			"AI Command", execution_id, ["status", "is_running", "final_result", "error_summary"], as_dict=True
		)

		def _write():
			doc = frappe.get_doc("AI Factory Build Controller", controller_name)
			doc.runtime_status = command.status
			doc.save(ignore_permissions=True)
			frappe.db.commit()
			return doc

		run_with_deadlock_retry(_write)

		if not cint(command.is_running) and command.status in ("Completed", "Failed"):
			return finalize_build_controller(controller_name, execution_id)

		return {"name": controller.name, "controller_status": controller.controller_status, "runtime_status": command.status}
	except Exception:
		BUILD_CONTROLLER_LOGGER.exception("update_controller_from_execution failed for %s", controller_name)
		return {"name": controller_name, "controller_status": None}


# 15.4.9 — Workspace Synchronization for New Features (Requirement 6): maps
# AI Command.workspace_validation_status (set by runtime.py's
# run_workspace_validate) onto the Build Controller's own, coarser
# workspace_update_status/workspace_validation_status pair. "Failed
# (Non-Blocking)" still maps validation to "Failed" here — a Build
# Controller's Definition of Done is stricter than the AI Command pipeline's
# temporary enforce_workspace_validation rollout flag (see Requirement 10).
_WORKSPACE_VALIDATION_STATUS_MAP = {
	"Passed": ("Updated", "Validated"),
	"Failed": ("Failed", "Failed"),
	"Failed (Non-Blocking)": ("Updated", "Failed"),
	"Not Required": ("Pending", "Pending"),
	"Pending": ("Pending", "Pending"),
}


def _apply_workspace_finalization(doc, command):
	"""Populate the Build Controller's workspace_* fields from the just-
	finished AI Command, and return True if the Builder Completion Rule
	(Requirement 10) is satisfied — i.e. either no Workspace Update was
	required, or Workspace Validation genuinely passed. Never raises."""
	if not cint(doc.workspace_update_required):
		doc.workspace_update_status = "Not Required"
		doc.workspace_validation_status = "Not Required"
		return True

	try:
		from ai_factory.ai_factory.workspace_sync import detect_workspace_impact_from_diff, list_current_workspace_items

		doc.expected_workspace_items = json_dumps(detect_workspace_impact_from_diff(command.files_changed or ""))[:_AUDIT_DETAIL_TRUNCATE]
		doc.actual_workspace_items = json_dumps(list_current_workspace_items(command.project_app))[:_AUDIT_DETAIL_TRUNCATE]
	except Exception:
		BUILD_CONTROLLER_LOGGER.exception("_apply_workspace_finalization: item snapshot failed for %s", doc.name)

	update_status, validation_status = _WORKSPACE_VALIDATION_STATUS_MAP.get(
		command.workspace_validation_status or "Not Required", ("Pending", "Pending")
	)
	doc.workspace_update_status = update_status
	doc.workspace_validation_status = validation_status
	if validation_status == "Failed":
		doc.workspace_validation_error = (
			command.error_summary
			if command.failed_step == "Workspace Validation"
			else f"Workspace Validation Status was '{command.workspace_validation_status}' at build finish."
		)
	return validation_status == "Validated"


@frappe.whitelist()
def finalize_build_controller(controller_name, execution_id=None):
	"""Resolve a Build Controller's terminal state from its linked AI
	Command: Completed -> mark controller/roadmap build Completed, refresh
	roadmap progress; Failed -> mark controller/roadmap build Failed with
	the failure reason, refresh roadmap progress, never continue. System
	Manager only (the same context every execution this controller started
	already runs under).

	15.4.9 — Builder Completion Rule (Requirement 10): a Completed AI Command
	is only allowed to finalize this controller as Completed if either no
	Workspace Update was required, or Workspace Validation genuinely passed
	(Validated) — a technically-successful build whose feature never became
	reachable from the Workspace is finalized as Failed instead, with a
	workspace-specific failure_reason, so "the roadmap build is done" always
	implies "and it's navigable," not just "and the pipeline didn't error.\""""
	frappe.only_for("System Manager")

	controller = frappe.get_doc("AI Factory Build Controller", controller_name)
	execution_id = execution_id or controller.execution_id
	if not execution_id:
		frappe.throw("No execution_id to finalize from.")

	command = frappe.get_doc("AI Command", execution_id)

	def _write():
		doc = frappe.get_doc("AI Factory Build Controller", controller_name)
		doc.runtime_status = command.status
		doc.completed_at = now_datetime()
		if command.status in ("Completed", "Completed With Warnings"):
			workspace_ok = _apply_workspace_finalization(doc, command)
			if workspace_ok:
				doc.controller_status = "Completed"
				doc.result_summary = command.final_result or command.execution_summary or "Execution completed."
			else:
				doc.controller_status = "Failed"
				doc.failure_reason = (
					f"Execution completed ({command.status}), but the required Workspace Update was not "
					f"validated (Workspace Validation Status: {doc.workspace_validation_status}). "
					f"{doc.workspace_validation_error or ''}".strip()
				)
		elif command.status == "Failed":
			doc.controller_status = "Failed"
			doc.failure_reason = command.error_summary or "Execution failed — no detailed reason captured."
			_apply_workspace_finalization(doc, command)
		doc.audit_reference = execution_id
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		return doc

	controller = run_with_deadlock_retry(_write)

	from ai_factory.ai_factory.roadmap import mark_roadmap_build_completed, mark_roadmap_build_failed

	if controller.controller_status == "Completed":
		mark_roadmap_build_completed(controller.build_version, execution_id=execution_id, roadmap_code=controller.roadmap)
		_audit_controller(controller, "Build Completed", f"{controller.build_version} completed via {execution_id}")

		if controller.automation_mode == "Semi-Autonomous":
			note = "Build completed. Next roadmap build is ready for approval."
			frappe.db.set_value(
				"AI Factory Build Controller",
				controller_name,
				"result_summary",
				f"{controller.result_summary or ''}\n\n{note}".strip(),
			)
			frappe.db.commit()
		elif controller.automation_mode == "Autonomous" and cint(controller.continue_after_success):
			_maybe_continue_autonomous(controller)

	elif controller.controller_status == "Failed":
		mark_roadmap_build_failed(
			controller.build_version, execution_id=execution_id, reason=controller.failure_reason, roadmap_code=controller.roadmap
		)
		_audit_controller(controller, "Build Failed", controller.failure_reason)

	return {"name": controller.name, "controller_status": controller.controller_status}


# ---------------------------------------------------------------------------
# Autonomous continuation
# ---------------------------------------------------------------------------


def _autonomous_stop_reason(controller):
	"""Every reason continue_autonomous_builds must refuse to start another
	step. Returns a friendly reason string, or None if it's safe to
	continue. Every check here is a re-verification against CURRENT state
	— nothing is assumed still true just because it was true when
	`controller` last ran."""
	if controller.automation_mode != "Autonomous":
		return "Automation mode is not Autonomous."

	if controller.controller_status == "Failed":
		return "Previous execution failed."

	if controller.controller_status != "Completed":
		return f"Reference controller is not Completed (status: {controller.controller_status})."

	if cint(controller.current_step_number) >= cint(controller.max_auto_steps or 1):
		return f"max_auto_steps ({controller.max_auto_steps}) reached."

	if controller.execution_id:
		command_flags = frappe.db.get_value(
			"AI Command", controller.execution_id, ["risk_level", "requires_manual_review"], as_dict=True
		)
		if command_flags and command_flags.risk_level == "Blocked":
			return "Previous execution was flagged Blocked risk — cannot continue autonomously."

	from ai_factory.ai_factory.runtime import check_execution_lock

	allowed, lock_message = check_execution_lock()
	if not allowed:
		return lock_message

	other_running = get_active_build_controller()
	if other_running and other_running.get("name") != controller.name:
		return f"Another Build Controller ({other_running.get('controller_code')}) is currently Running."

	next_info = get_next_roadmap_build(controller.roadmap)
	next_build = next_info.get("build")
	if not next_build:
		return next_info.get("blocked_reason") or "Roadmap has no next build."

	dependency_result = check_build_dependencies(next_build)
	if not dependency_result["satisfied"]:
		return dependency_result["reason"]

	if next_build.approval_policy in APPROVAL_POLICIES_REQUIRING_HUMAN:
		return f"Next build's approval policy ({next_build.approval_policy}) requires human approval."

	if next_build.estimated_complexity == "Critical":
		return "Next build is Critical complexity — cannot continue autonomously."

	selected = select_agents_for_roadmap_build(next_build)
	if selected.get("approval_required"):
		return selected.get("approval_reason") or "Selected agent requires approval — cannot continue autonomously."

	from ai_factory.ai_factory.runtime import get_runtime_health

	health = get_runtime_health()
	if health.get("health_status") == "Failed":
		return f"Runtime health is not ready: {health.get('message')}"

	return None


def _get_reference_controller_for_continuation():
	matches = frappe.get_all(
		"AI Factory Build Controller",
		filters={
			"automation_mode": "Autonomous",
			"controller_status": "Completed",
			"continue_after_success": 1,
			"is_active": 1,
		},
		fields=["name"],
		order_by="completed_at desc",
		limit=1,
	)
	return frappe.get_doc("AI Factory Build Controller", matches[0].name) if matches else None


@frappe.whitelist()
def continue_autonomous_builds(controller_name=None, max_steps=1):
	"""Continue an Autonomous-mode chain by one step — starting the next
	roadmap build's controller — IF every safety gate in
	_autonomous_stop_reason passes. Each step runs through the normal
	asynchronous start_development_execution background job, so this
	starts at most ONE new controller per call; the chain continues
	further only when finalize_build_controller (called once that
	execution completes) invokes this again, bounded by max_auto_steps.
	System Manager only. `max_steps` is accepted for API symmetry with the
	spec but a single call can only ever advance one step, since execution
	is asynchronous — see the docstring above."""
	frappe.only_for("System Manager")

	controller = (
		frappe.get_doc("AI Factory Build Controller", controller_name)
		if controller_name
		else _get_reference_controller_for_continuation()
	)
	if not controller:
		return {"continued": False, "reason": "No completed Autonomous build controller to continue from."}

	stop_reason = _autonomous_stop_reason(controller)
	if stop_reason:
		_audit_controller(controller, "Autonomous Continuation Stopped", stop_reason)
		return {"continued": False, "reason": stop_reason}

	next_step_number = cint(controller.current_step_number) + 1
	next_controller = create_build_controller_for_next_build(
		roadmap_code=controller.roadmap, automation_mode="Autonomous", execution_scope=controller.execution_scope
	)

	if next_controller.controller_status != "Ready":
		reason = f"Next build controller {next_controller.controller_code} is not Ready (status: {next_controller.controller_status})."
		_audit_controller(next_controller, "Autonomous Continuation Stopped", reason)
		return {"continued": False, "reason": reason}

	def _write():
		doc = frappe.get_doc("AI Factory Build Controller", next_controller.name)
		doc.max_auto_steps = controller.max_auto_steps
		doc.current_step_number = next_step_number
		doc.continue_after_success = 1
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		return doc

	next_controller = run_with_deadlock_retry(_write)
	run_build_controller(next_controller.name)

	return {"continued": True, "controller": next_controller.name, "step_number": next_step_number}


def _maybe_continue_autonomous(controller):
	"""Never raises — a continuation failure must never break the finalize
	flow for the build that just completed successfully."""
	try:
		continue_autonomous_builds(controller_name=controller.name)
	except Exception:
		BUILD_CONTROLLER_LOGGER.exception("Autonomous continuation failed for %s", controller.name)


# ---------------------------------------------------------------------------
# Top-level convenience entry point
# ---------------------------------------------------------------------------


@frappe.whitelist()
def run_next_roadmap_build(roadmap_code=None, automation_mode="Semi-Autonomous"):
	"""Create (or reuse) a Build Controller for the roadmap's next eligible
	build and start it if it's Ready. Semi-Autonomous is the default when
	launched this way (spec: "Default automation_mode should be
	Semi-Autonomous when launched from roadmap automation") — Manual runs
	one build and stops exactly the same way, it's just the CEO Command
	Center's freehand default that stays Manual, not this roadmap
	entry point. System Manager only.

	15.3.4: a Semi-Autonomous controller is never "Ready" on creation (see
	create_build_controller_for_plan — it always forces Waiting Approval), so
	run_build_controller is never reached for it here; execution only starts
	once approve_and_run_build_controller is called explicitly. automation_mode
	is echoed back in both return shapes below so the caller can confirm the
	controller actually stored what was requested."""
	frappe.only_for("System Manager")

	controller = create_build_controller_for_next_build(roadmap_code=roadmap_code, automation_mode=automation_mode)
	if controller.controller_status == "Ready":
		result = run_build_controller(controller.name)
		result["automation_mode"] = controller.automation_mode
		return result
	return {"name": controller.name, "controller_status": controller.controller_status, "automation_mode": controller.automation_mode}


# ---------------------------------------------------------------------------
# Read-only summaries
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_active_build_controller():
	"""The current Running Build Controller, or None. There should
	normally be at most one — same 'most recent wins' convention as
	roadmap.get_active_factory_roadmap."""
	matches = frappe.get_all(
		"AI Factory Build Controller",
		filters={"controller_status": "Running", "is_active": 1},
		fields=CONTROLLER_FIELDS,
		order_by="started_at desc",
		limit=1,
	)
	return matches[0] if matches else None


def sync_running_build_controllers():
	"""Scheduled sweep (every 5 minutes — see hooks.scheduler_events) that
	syncs every Running Build Controller from its linked execution,
	finalizing it (and, for Autonomous mode with continue_after_success
	set, continuing the chain) once that execution reaches a terminal
	state. This is what actually makes Autonomous mode continue on its
	own — without it, a chain would only ever advance when someone
	happens to view the Dashboard (whose poll also calls
	update_controller_from_execution indirectly via
	get_build_controller_summary). Never raises."""
	try:
		running = frappe.get_all(
			"AI Factory Build Controller",
			filters={"controller_status": "Running", "is_active": 1},
			fields=["name", "execution_id"],
		)
		for row in running:
			if row.execution_id:
				update_controller_from_execution(row.name, row.execution_id)
	except Exception:
		BUILD_CONTROLLER_LOGGER.exception("sync_running_build_controllers failed")


# 15.4.9 — Requirement 9 (Command Center and Dashboard): rolls the Build
# Controller's two workspace fields into the one small badge value the
# dashboard shows, preferring the more final/authoritative signal
# (Validation over Update, since a build can be "Updated" but not yet
# "Validated"). Falls back to "Pending" for a still-in-flight build rather
# than the misleading "Not Required" — the official 4-value set from
# Requirement 9 (Not Required/Updated/Validated/Failed) is what a genuinely
# *completed* build always resolves to.
def _rollup_workspace_sync_status(workspace_update_status, workspace_validation_status):
	if workspace_validation_status in ("Validated", "Failed"):
		return workspace_validation_status
	if workspace_update_status in ("Updated", "Failed"):
		return workspace_update_status
	return workspace_update_status or "Not Required"


def _get_latest_build_controller():
	matches = frappe.get_all(
		"AI Factory Build Controller",
		filters={"is_active": 1},
		fields=CONTROLLER_FIELDS,
		order_by="creation desc",
		limit=1,
	)
	return matches[0] if matches else None


def _empty_build_controller_summary():
	return {
		"controller_code": None,
		"controller_status": None,
		"build_version": None,
		"build_title": None,
		"automation_mode": None,
		"runtime_status": None,
		"approval_status": None,
		"approval_required": 0,
		"result_summary": None,
		"failure_reason": None,
		"next_build": None,
		"workspace_update_required": 0,
		"workspace_sync_status": "Not Required",
	}


@frappe.whitelist()
def get_build_controller_summary():
	"""Rolled-up Build Controller status for the Dashboard's Autonomous
	Build Controller card — the current Running controller if there is
	one, else the most recently created one. Never raises.

	Self-syncing: if the current controller is Running, this syncs it
	from its linked execution first (same as sync_running_build_controllers'
	scheduled sweep) — so simply viewing the Dashboard keeps status honest
	between scheduler ticks, without waiting up to 5 minutes."""
	try:
		latest = get_active_build_controller() or _get_latest_build_controller()
		if not latest:
			return _empty_build_controller_summary()

		if latest.get("controller_status") == "Running" and latest.get("execution_id"):
			update_controller_from_execution(latest.get("controller_code"), latest.get("execution_id"))
			latest = get_active_build_controller() or _get_latest_build_controller()
		if not latest:
			return _empty_build_controller_summary()

		next_info = get_next_roadmap_build(latest.get("roadmap"))

		return {
			"controller_code": latest.get("controller_code"),
			"controller_status": latest.get("controller_status"),
			"build_version": latest.get("build_version"),
			"build_title": latest.get("build_title"),
			"automation_mode": latest.get("automation_mode"),
			"runtime_status": latest.get("runtime_status"),
			"approval_status": latest.get("approval_status"),
			"approval_required": cint(latest.get("approval_required")),
			"result_summary": latest.get("result_summary"),
			"failure_reason": latest.get("failure_reason"),
			"next_build": next_info.get("build"),
			"workspace_update_required": cint(latest.get("workspace_update_required")),
			"workspace_sync_status": _rollup_workspace_sync_status(
				latest.get("workspace_update_status"), latest.get("workspace_validation_status")
			),
		}
	except Exception:
		BUILD_CONTROLLER_LOGGER.exception("get_build_controller_summary failed")
		return _empty_build_controller_summary()
