# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Project Health Summary (v15.3.4). Gives every registered AI Factory
Project App a rolled-up health indicator for the Dashboard's Project
Health card: its most recent AI Command's outcome, how many Failed AI
Commands are still "open" (created since that project's last successful
completion — see _count_open_issues), and whether it's gone stale (no
AI Command started within STALE_AFTER_DAYS). This is a read-only rollup,
not a new tracking mechanism — everything is derived from AI Command/AI
Factory Project App records that already exist, the same way
ai_factory.ai_factory.build_controller.get_build_controller_summary and
ai_factory.ai_factory.roadmap.get_roadmap_progress derive their own
dashboard summaries from existing records.

Both AI Command and AI Factory Project App already grant the "All" role
plain read access (see each DocType's own permissions), so — unlike
ai_factory.ai_factory.skills.get_skills_tools_summary and
ai_factory.ai_factory.kpi.get_agent_performance_summary, which
deliberately bypass permissions to cover a System-Manager-only doctype —
this module uses ordinary permission-checked frappe.get_all/frappe.db.count
throughout. Per project this exposes only a single latest-execution
snapshot and two small counts, never a raw per-execution listing.

Never raises: a per-project lookup failure is logged and that project is
skipped, matching get_build_controller_summary's own never-raise contract
for the same Dashboard payload."""

import logging
import traceback

import frappe
from frappe.utils import get_datetime, now_datetime

PROJECT_HEALTH_LOGGER = frappe.logger("ai_factory_project_health", allow_site=True)
PROJECT_HEALTH_LOGGER.setLevel(logging.INFO)

# A project whose last AI Command started more than this many days ago is
# flagged stale, regardless of that execution's own result — named here
# once, matching clear_stale_execution_locks' single-named-threshold
# pattern (see ai_factory.ai_factory.runtime) instead of a magic number.
STALE_AFTER_DAYS = 14

PROJECT_FIELDS = ["name", "app_name", "status", "environment", "last_checked_at"]
LAST_COMMAND_FIELDS = ["name", "status", "started_at", "completed_at", "creation"]


def _count_open_issues(app_name):
	"""Failed AI Commands for app_name that haven't been superseded by a
	later successful completion — a plain count of every Failed AI Command
	ever would only ever grow, even after the project recovers, so this
	only counts Failed commands created since the project's last Completed
	one (or every Failed command if it has never completed successfully)."""
	last_success = frappe.get_all(
		"AI Command",
		filters={"project_app": app_name, "status": "Completed"},
		fields=["creation"],
		order_by="creation desc",
		limit=1,
	)
	filters = {"project_app": app_name, "status": "Failed"}
	if last_success:
		filters["creation"] = [">", last_success[0]["creation"]]
	return frappe.db.count("AI Command", filters)


def _compute_health_status(last_command, open_issues, is_stale):
	if not last_command:
		return "Unknown"
	if last_command.get("status") == "Failed":
		return "Failed"
	if open_issues or is_stale:
		return "Warning"
	return "Healthy"


def _project_health(project):
	app_name = project.get("app_name")

	commands = frappe.get_all(
		"AI Command",
		filters={"project_app": app_name},
		fields=LAST_COMMAND_FIELDS,
		order_by="creation desc",
		limit=1,
	)
	last_command = commands[0] if commands else None

	last_activity = last_command and (last_command.get("started_at") or last_command.get("creation"))
	is_stale = bool(last_activity) and (now_datetime() - get_datetime(last_activity)).days >= STALE_AFTER_DAYS

	open_issues = _count_open_issues(app_name)
	health_status = _compute_health_status(last_command, open_issues, is_stale)

	return {
		"app_name": app_name,
		"project_status": project.get("status"),
		"environment": project.get("environment"),
		"last_execution_status": last_command.get("status") if last_command else None,
		"last_execution_at": last_activity,
		"open_issues": open_issues,
		"is_stale": is_stale,
		"health_status": health_status,
	}


@frappe.whitelist()
def get_project_health_summary():
	"""Rolled-up health for every registered AI Factory Project App, for
	the Dashboard's Project Health card. Returns an empty list if there
	are no registered projects (acceptance criteria: the card must render
	without error for zero as well as non-zero projects) — never raises;
	a single project's lookup failure is logged and skipped rather than
	failing the whole summary."""
	projects = frappe.get_all("AI Factory Project App", fields=PROJECT_FIELDS, order_by="app_name asc")

	summary = []
	for project in projects:
		try:
			summary.append(_project_health(project))
		except Exception:
			PROJECT_HEALTH_LOGGER.error(
				"get_project_health_summary failed for app_name=%s: %s",
				project.get("app_name"),
				traceback.format_exc()[:2000],
			)
	return summary
