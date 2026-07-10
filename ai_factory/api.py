# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import cint, now_datetime

DEFAULT_STEPS = [
	{"step_name": "AI CTO Agent", "agent_name": "AI CTO Agent"},
	{"step_name": "Preflight Check", "agent_name": "Preflight Check"},
	{"step_name": "Claude Code Agent", "agent_name": "Claude Code Agent"},
	{"step_name": "File Change Capture", "agent_name": "File Change Capture"},
	{"step_name": "Test Runner", "agent_name": "Test Runner"},
	{"step_name": "Build Runner", "agent_name": "Build Runner"},
	{"step_name": "Migration Runner", "agent_name": "Migration Runner"},
	{"step_name": "Workspace Synchronization", "agent_name": "Workspace Synchronization"},
	{"step_name": "Workspace Validation", "agent_name": "Workspace Validation"},
	{"step_name": "Knowledge Update", "agent_name": "Knowledge Update"},
	{"step_name": "Final Result", "agent_name": "Final Result"},
]

STEP_FIELDS = [
	"name",
	"step_name",
	"agent_name",
	"status",
	"progress",
	"current_message",
	"started_at",
	"completed_at",
	"log_output",
	"log_line_count",
	"last_log_at",
	"duration_seconds",
	"is_live",
	"has_error",
	"retry_count",
	"can_retry",
	"can_cancel",
	"exit_code",
	"error_summary",
]


def _notify(ai_command):
	"""Publish the latest dashboard snapshot for ai_command over realtime."""
	data = get_dashboard_data(ai_command)
	frappe.publish_realtime("ai_factory_update", data)
	return data


@frappe.whitelist()
def get_available_apps():
	"""Return apps for the AI Command Center's Project App selector, so the
	CEO picks a target app instead of typing one freehand: every app
	installed on this site, plus any app AI Factory has created/verified via
	"+ Create New App" that isn't installed yet (its first Full Pipeline run
	installs it — see ai_factory.ai_factory.runtime.run_migrate — but it's
	selectable immediately rather than only appearing after that).

	Retired projects (v15.3.1 lifecycle — see ai_factory.ai_factory.doctype.
	ai_factory_project_app) are excluded even if the app is still installed
	on this site, since Retired means the CEO has explicitly taken it out of
	rotation."""
	apps = set(frappe.get_installed_apps())
	retired_apps = set()

	if frappe.db.exists("DocType", "AI Factory Project App"):
		apps.update(
			frappe.get_all(
				"AI Factory Project App",
				filters={"runtime_enabled": 1, "status": ["!=", "Retired"]},
				pluck="app_name",
			)
		)
		retired_apps.update(frappe.get_all("AI Factory Project App", filters={"status": "Retired"}, pluck="app_name"))

	apps -= retired_apps

	return [{"label": app.replace("_", " ").title(), "value": app} for app in sorted(apps)]


@frappe.whitelist()
def get_project_environment(project_app):
	"""Return the resolved environment/site/app mapping for project_app
	(15.3.2 Project Environment & App Mapping) — see
	ai_factory.ai_factory.runtime.resolve_project_environment for the
	resolution rules. Read-only: never creates or modifies an app or a
	registry record."""
	from ai_factory.ai_factory.runtime import resolve_project_environment

	return resolve_project_environment(project_app)


@frappe.whitelist()
def get_release_info():
	"""Return AI Factory's version/release metadata for the Dashboard's About
	card — see ai_factory.utils.release for the version policy."""
	from ai_factory.utils.release import get_ai_factory_release_info

	return get_ai_factory_release_info()


@frappe.whitelist()
def create_ai_command(command_message, command_title=None, project_app=None, execution_mode=None, automation_mode=None):
	"""Create a new AI Command with its 11 default execution steps, all Waiting.

	command_title is optional — the AI Command Center no longer collects it
	separately (the CEO command text is enough), so when it's not given we
	derive a short title from command_message instead of leaving the
	mandatory field empty.

	Status is left at its Draft default and started_at is left unset — both are
	set when execution actually begins (start_execution / start_development_execution),
	consistent with steps starting Waiting rather than already Running.

	project_app is resolved through ensure_project_app before the command is
	created — reused as-is if it already exists under bench/apps, or (Command
	Center's "+ Create New App" flow) created via a single controlled
	`bench new-app` call. Raises a friendly error before any AI Command row is
	created if the app name is invalid or the app can't be created.

	automation_mode (15.2.0 Roadmap Runner foundation) is stored as-is —
	Manual/Semi-Autonomous/Autonomous — for future automatic roadmap
	planning. It does not change execution behavior in this release: the
	pipeline below runs exactly the same regardless of which value is set.
	"""
	# Lazy import to avoid a circular import — runtime.py imports from this module
	# at the top level, so importing runtime here must happen inside the function.
	from ai_factory.ai_factory.runtime import create_audit_log, ensure_project_app, get_effective_settings

	app_info = ensure_project_app(project_app or "ai_assistant")

	command = frappe.new_doc("AI Command")
	command.command_title = command_title or (command_message or "").strip()[:80] or "Untitled Command"
	command.command_message = command_message
	command.project_app = app_info["app_name"]
	# 15.3.3: a project's override_execution_mode (AI Factory Project App) now
	# wins over the factory-wide AI Factory Settings.default_execution_mode
	# when the caller doesn't explicitly pass execution_mode — see
	# ai_factory.ai_factory.runtime.get_effective_settings.
	command.execution_mode = execution_mode or get_effective_settings(app_info["app_name"]).default_execution_mode
	command.automation_mode = automation_mode or "Manual"
	command.insert(ignore_permissions=True)

	for step in DEFAULT_STEPS:
		step_doc = frappe.new_doc("AI Execution Step")
		step_doc.ai_command = command.name
		step_doc.update(step)
		step_doc.insert(ignore_permissions=True)

	frappe.db.commit()

	create_audit_log(command.name, "Command Created", f"AI Command created: {command.command_title}")
	create_audit_log(
		command.name,
		"App Created" if app_info["created"] else "App Verified",
		app_info["message"],
		event_details=app_info["app_path"],
	)

	_notify(command.name)

	return {"ai_command": command.name, "project_app": app_info["app_name"], "app_created": app_info["created"]}


@frappe.whitelist()
def get_dashboard_data(ai_command=None):
	"""Return the current command, its steps, logs, summary and recent commands."""
	command = None

	if ai_command:
		if frappe.db.exists("AI Command", ai_command):
			command = frappe.get_doc("AI Command", ai_command).as_dict()
	else:
		latest = frappe.get_all("AI Command", fields=["name"], order_by="creation desc", limit=1)
		if latest:
			command = frappe.get_doc("AI Command", latest[0].name).as_dict()

	steps = []
	if command:
		steps = frappe.get_all(
			"AI Execution Step",
			filters={"ai_command": command.get("name")},
			fields=STEP_FIELDS,
			order_by="creation asc",
		)

	logs = []
	for step in steps:
		if step.get("log_output"):
			for line in step["log_output"].splitlines():
				if line.strip():
					logs.append(
						{
							"step_name": step.get("step_name"),
							"agent_name": step.get("agent_name"),
							"message": line,
						}
					)

	total_steps = len(steps)
	completed_steps = len([s for s in steps if s.get("status") == "Completed"])
	failed_steps = len([s for s in steps if s.get("status") == "Failed"])
	running_steps = len([s for s in steps if s.get("status") == "Running"])

	summary = {
		"total_steps": total_steps,
		"completed_steps": completed_steps,
		"failed_steps": failed_steps,
		"running_steps": running_steps,
		"overall_progress": round(sum(cint(s.get("progress")) for s in steps) / total_steps, 2)
		if total_steps
		else 0,
	}

	# 15.0.16: dashboard/Command Center "Recent Executions"/"Recent AI Commands"
	# show at most 5 — this only limits what's fetched for that display, full
	# execution history is untouched and still browsable via List/AI Command.
	recent_commands = frappe.get_all(
		"AI Command",
		fields=["name", "command_title", "project_app", "status", "started_at", "completed_at", "creation"],
		order_by="creation desc",
		limit=5,
	)

	factory_settings = frappe.get_single("AI Factory Settings")

	return {
		"command": command,
		"steps": steps,
		"logs": logs,
		"summary": summary,
		"recent_commands": recent_commands,
		"settings": {
			"enable_claude_execution": cint(factory_settings.get("enable_claude_execution")),
			"enable_test_execution": cint(factory_settings.get("enable_test_execution")),
			"enable_real_development": cint(factory_settings.get("enable_real_development")),
			"enable_bench_build": cint(factory_settings.get("enable_bench_build")),
			"enable_bench_migrate": cint(factory_settings.get("enable_bench_migrate")),
			"allow_parallel_executions": cint(factory_settings.get("allow_parallel_executions")),
			"allow_retry_failed_step": cint(factory_settings.get("allow_retry_failed_step")),
			"allow_cancel_execution": cint(factory_settings.get("allow_cancel_execution")),
			"default_execution_mode": factory_settings.get("default_execution_mode"),
			"enforce_workspace_validation": cint(factory_settings.get("enforce_workspace_validation")),
		},
	}


@frappe.whitelist()
def update_execution_step(step_name, status=None, progress=None, current_message=None, ai_command=None):
	"""Manually update an AI Execution Step's status/progress/message."""
	filters = {"step_name": step_name}
	if ai_command:
		filters["ai_command"] = ai_command

	matches = frappe.get_all(
		"AI Execution Step", filters=filters, fields=["name"], order_by="creation desc", limit=1
	)
	if not matches:
		frappe.throw(f"No AI Execution Step found for step_name={step_name}")

	step_doc = frappe.get_doc("AI Execution Step", matches[0].name)

	if status:
		step_doc.status = status
		if status == "Running" and not step_doc.started_at:
			step_doc.started_at = now_datetime()
		if status in ("Completed", "Failed", "Skipped"):
			step_doc.completed_at = now_datetime()
	if progress is not None:
		step_doc.progress = cint(progress)
	if current_message is not None:
		step_doc.current_message = current_message

	step_doc.save(ignore_permissions=True)
	frappe.db.commit()

	_notify(step_doc.ai_command)

	return {"name": step_doc.name}


@frappe.whitelist()
def add_execution_log(ai_command, step_name, message, status=None, progress=None):
	"""Append a log line to an AI Execution Step and update its current message."""
	matches = frappe.get_all(
		"AI Execution Step",
		filters={"ai_command": ai_command, "step_name": step_name},
		fields=["name"],
		order_by="creation desc",
		limit=1,
	)
	if not matches:
		frappe.throw(f"No AI Execution Step found for step_name={step_name} under {ai_command}")

	step_doc = frappe.get_doc("AI Execution Step", matches[0].name)

	timestamp = now_datetime().strftime("%Y-%m-%d %H:%M:%S")
	log_line = f"[{timestamp}] {message}"
	step_doc.log_output = f"{step_doc.log_output}\n{log_line}" if step_doc.log_output else log_line
	step_doc.current_message = message

	if status:
		step_doc.status = status
		if status == "Running" and not step_doc.started_at:
			step_doc.started_at = now_datetime()
		if status in ("Completed", "Failed", "Skipped"):
			step_doc.completed_at = now_datetime()
	if progress is not None:
		step_doc.progress = cint(progress)

	step_doc.save(ignore_permissions=True)
	frappe.db.commit()

	_notify(ai_command)

	return {"name": step_doc.name}
