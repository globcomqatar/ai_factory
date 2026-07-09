# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Architecture Foundation (v15.1.0 / Phase 2.1).

Registry helpers for AI Factory Agent records, plus the default org-chart
seed. This module is deliberately independent of ai_factory.ai_factory.runtime
— the Phase 1 execution pipeline does not read from or depend on AI Factory
Agent records yet. This is the data model and helper surface future
orchestration work will build on, not a runtime dependency today.

Every helper here calls frappe.get_all without ignore_permissions, so the
DocType's own permission rule (System Manager only, see ai_factory_agent.json)
is what actually keeps a normal user from listing/reading agents — there is
no separate access-control layer to keep in sync with that rule."""

import logging

import frappe
from frappe.utils import cint

# Application-level log (logs/ai_factory_agents.log) for agent lifecycle
# events (seeding, create/disable/retire — see ai_factory_agent.py).
# Explicit level: frappe.logger() defaults to WARNING/ERROR outside the dev
# server, which would otherwise silently drop these INFO entries.
AGENT_LOGGER = frappe.logger("ai_factory_agents", allow_site=True)
AGENT_LOGGER.setLevel(logging.INFO)

ACTIVE_FILTERS = {"is_active": 1, "status": "Active"}

AGENT_LIST_FIELDS = [
	"name",
	"agent_name",
	"agent_code",
	"agent_type",
	"division",
	"job_title",
	"reports_to",
	"authority_level",
	"execution_scope",
	"requires_approval",
	"can_write_code",
	"can_run_tests",
	"can_deploy",
	"can_modify_database",
	"can_create_app",
	"status",
	"is_active",
	"agent_version",
]

# 15.1.0 default org chart — created once by the seed_default_agents patch,
# never duplicated. reports_to is deliberately left unset here: no reporting
# hierarchy was specified for the seed data, so none is invented.
DEFAULT_AGENTS = [
	{
		"agent_name": "AI CTO Agent",
		"agent_code": "ai_cto_agent",
		"agent_type": "Executive",
		"division": "Executive Office",
		"authority_level": "Level 2 - Plan Only",
		"execution_scope": "Global",
	},
	{
		"agent_name": "Solution Architect",
		"agent_code": "solution_architect",
		"agent_type": "Architecture",
		"division": "Architecture Division",
		"authority_level": "Level 2 - Plan Only",
		"execution_scope": "Project",
	},
	{
		"agent_name": "Frappe Backend Engineer",
		"agent_code": "frappe_backend_engineer",
		"agent_type": "Engineering",
		"division": "Engineering Division",
		"authority_level": "Level 3 - Code Changes",
		"execution_scope": "Work Order",
		"can_write_code": 1,
	},
	{
		"agent_name": "Frontend/UI Engineer",
		"agent_code": "frontend_ui_engineer",
		"agent_type": "Engineering",
		"division": "Engineering Division",
		"authority_level": "Level 3 - Code Changes",
		"execution_scope": "Work Order",
		"can_write_code": 1,
	},
	{
		"agent_name": "Report & Dashboard Engineer",
		"agent_code": "report_dashboard_engineer",
		"agent_type": "Engineering",
		"division": "Engineering Division",
		"authority_level": "Level 3 - Code Changes",
		"execution_scope": "Work Order",
		"can_write_code": 1,
	},
	{
		"agent_name": "Review & Test Agent",
		"agent_code": "review_test_agent",
		"agent_type": "QA",
		"division": "QA Division",
		"authority_level": "Level 4 - Test Execution",
		"execution_scope": "Review",
		"can_run_tests": 1,
	},
	{
		"agent_name": "Deployment Agent",
		"agent_code": "deployment_agent",
		"agent_type": "Operations",
		"division": "Operations Division",
		"authority_level": "Level 6 - Deployment",
		"execution_scope": "Deployment",
		"can_deploy": 1,
		"requires_approval": 1,
	},
	{
		"agent_name": "Knowledge Engineer",
		"agent_code": "knowledge_engineer",
		"agent_type": "Knowledge",
		"division": "Knowledge Division",
		"authority_level": "Level 1 - Read Only",
		"execution_scope": "Knowledge",
	},
	{
		"agent_name": "Work Order Manager",
		"agent_code": "work_order_manager",
		"agent_type": "PMO",
		"division": "PMO Division",
		"authority_level": "Level 2 - Plan Only",
		"execution_scope": "Work Order",
	},
]


def seed_default_agents():
	"""Create the default AI Factory Agent org-chart records if missing.
	Idempotent — safe to call from a patch, the console, or by hand more than
	once; an agent_code that already exists is left completely untouched
	(never re-created, never overwritten)."""
	created = []

	for agent in DEFAULT_AGENTS:
		if frappe.db.exists("AI Factory Agent", agent["agent_code"]):
			continue

		doc = frappe.new_doc("AI Factory Agent")
		doc.update(agent)
		doc.status = "Active"
		doc.is_active = 1
		doc.insert(ignore_permissions=True)
		created.append(agent["agent_code"])

	if created:
		frappe.db.commit()
		AGENT_LOGGER.info("Seeded default AI Factory Agents: %s", ", ".join(created))
	else:
		AGENT_LOGGER.info("Default AI Factory Agents already present — nothing to seed.")

	return created


def get_active_agents():
	"""Every agent that is both is_active=1 and status=Active — the only
	agents that should ever be assignable/selectable. Disabled, Retired, or
	is_active=0 agents are never included, regardless of caller."""
	return frappe.get_all(
		"AI Factory Agent",
		filters=ACTIVE_FILTERS,
		fields=AGENT_LIST_FIELDS,
		order_by="agent_name asc",
	)


def get_agent_by_code(agent_code, only_active=True):
	"""One agent by its agent_code. Returns None if it doesn't exist, or (by
	default, only_active=True) exists but isn't active/assignable — pass
	only_active=False to look up a Draft/Disabled/Retired agent for admin
	purposes (e.g. re-activating it)."""
	if not agent_code:
		return None

	filters = {"agent_code": agent_code}
	if cint(only_active):
		filters.update(ACTIVE_FILTERS)

	matches = frappe.get_all("AI Factory Agent", filters=filters, fields=AGENT_LIST_FIELDS, limit=1)
	return matches[0] if matches else None


def get_agents_by_division(division, only_active=True):
	"""All agents in a division, active-only unless only_active=False."""
	if not division:
		return []

	filters = {"division": division}
	if cint(only_active):
		filters.update(ACTIVE_FILTERS)

	return frappe.get_all("AI Factory Agent", filters=filters, fields=AGENT_LIST_FIELDS, order_by="agent_name asc")


def get_agents_by_type(agent_type, only_active=True):
	"""All agents of a given agent_type, active-only unless only_active=False."""
	if not agent_type:
		return []

	filters = {"agent_type": agent_type}
	if cint(only_active):
		filters.update(ACTIVE_FILTERS)

	return frappe.get_all("AI Factory Agent", filters=filters, fields=AGENT_LIST_FIELDS, order_by="agent_name asc")
