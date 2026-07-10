# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Work Order Foundation (v15.4.0 / Phase 2.4).

Lets one AI Command be broken down into individually trackable AI Factory
Work Order records instead of only a single monolithic execution. This
module is a storage/tracking foundation only, matching how the Roadmap
Runner (15.2.0) was introduced before anything in the runtime pipeline
read from it:

- Nothing here is invoked by ai_factory.ai_factory.runtime — creating a
  Work Order has no effect on how its linked AI Command executes today.
- Status transitions are validated by
  AIFactoryWorkOrder.validate_status_transition (15.4.3, Work Order Status
  Lifecycle) — the mark_work_order_* helpers below still just set status
  and save, same convention as ai_factory.ai_factory.roadmap's
  mark_roadmap_build_* helpers, but that save now throws a friendly error
  if the requested status isn't a legal next step from the Work Order's
  current one (see ai_factory_work_order.WORK_ORDER_STATUS_TRANSITIONS).
- Dashboard surfacing is deferred to 15.4.4 (Work Order Dashboard) — the
  Connections-tab link added to AI Factory Work Order by 15.4.2 is a plain
  doctype-level dashboard config, not the dashboard page itself.
- AI Runtime Audit Log integration (v15.4.5 / Phase 2.4 extension) adds
  _log_work_order_audit, called from create_work_order ("Work Order
  Created") and from the shared _set_work_order_status helper every
  mark_work_order_* function funnels through ("Work Order Completed" when
  the new status is Completed, "Work Order Status Changed" for every other
  transition — Ready/In Progress/Blocked/Failed/Cancelled). Reuses
  ai_factory.ai_factory.runtime.create_audit_log exactly as-is (same lazy
  import, same dedup window, same never-raise convention already used by
  assignments._log_assignment_timeline/roadmap._audit) — no changes to
  create_audit_log itself, and no existing event_type value removed.

Agent Assignment (v15.4.2 / Phase 2.4 extension) adds
assign_agent_to_work_order/get_work_order_agent_assignments below, reusing
AI Factory Agent Assignment (ai_factory.ai_factory.assignments — the same
doctype/pattern introduced for execution-level assignments in Phase 2.1)
rather than a second, duplicate tracking doctype. assign_agent_to_work_order
resolves the Work Order's own ai_command/project_app and delegates to
create_agent_assignment, which already dedupes by (execution_id, agent_code,
role_in_execution, work_order) — so assigning the same agent/role to the
same Work Order twice reuses the existing record instead of duplicating it.

Every write goes through run_with_deadlock_retry, the same convention
runtime.py and roadmap.py already use.

Work Order Types & Templates (v15.4.1 / Phase 2.4 extension) adds two new
lookup doctypes — AI Factory Work Order Type (a plain classification:
Feature/Bug Fix/Review/Deployment/Documentation/Refactor) and AI Factory
Work Order Template (reusable defaults for one type, mirroring how AI
Factory Prompt Template works for agent prompts) — plus work_order_type and
work_order_template fields on AI Factory Work Order itself.
create_work_order below accepts both as optional params; the actual
pre-fill (only into fields the caller left blank) happens in
AIFactoryWorkOrder.apply_work_order_template
(ai_factory_work_order.py), which runs on every save and is therefore
idempotent — see that method's docstring. seed_default_work_order_types/
seed_default_work_order_templates seed one default type and one default
template per type, same idempotent-insert convention as
ai_factory.ai_factory.prompts.seed_default_prompt_templates."""

import logging

import frappe
from frappe.utils import cint, now_datetime

from ai_factory.ai_factory.assignments import ASSIGNMENT_FIELDS, create_agent_assignment
from ai_factory.utils.db_retry import run_with_deadlock_retry

WORK_ORDER_LOGGER = frappe.logger("ai_factory_work_order", allow_site=True)
WORK_ORDER_LOGGER.setLevel(logging.INFO)

WORK_ORDER_FIELDS = [
	"name",
	"ai_command",
	"work_order_title",
	"status",
	"sequence",
	"is_active",
	"work_order_type",
	"work_order_template",
	"description",
	"result_summary",
	"failure_reason",
	"started_at",
	"completed_at",
]

TERMINAL_STATUSES = ("Completed", "Failed", "Cancelled")


def _get_work_order_doc(work_order_name):
	if not frappe.db.exists("AI Factory Work Order", work_order_name):
		frappe.throw(f"No AI Factory Work Order found for '{work_order_name}'.")
	return frappe.get_doc("AI Factory Work Order", work_order_name)


def _log_work_order_audit(work_order, event_type, event_message):
	"""Best-effort timeline entry on the owning AI Command's AI Runtime Audit
	Log. create_audit_log is already fully defensive (never raises, dedupes
	an identical event within its own window) — same lazy-import convention
	as assignments._log_assignment_timeline/roadmap._audit, so a lookup or
	logging problem here can never block or fail a Work Order transition."""
	from ai_factory.ai_factory.runtime import create_audit_log

	create_audit_log(work_order.ai_command, event_type, event_message)


@frappe.whitelist()
def create_work_order(
	ai_command, work_order_title=None, description=None, sequence=0, work_order_type=None, work_order_template=None
):
	"""Create one Work Order under an existing AI Command. System Manager
	only. Never mutates the AI Command itself — this only ever inserts a
	new, independent Work Order record.

	work_order_title is only optional when work_order_template is given —
	the template's default_work_order_title fills it during insert (see
	AIFactoryWorkOrder.apply_work_order_template). Any of work_order_title/
	description/sequence passed here always wins over the template's
	defaults, since apply_work_order_template only ever fills a field that
	is still blank."""
	frappe.only_for("System Manager")

	if not frappe.db.exists("AI Command", ai_command):
		frappe.throw(f"No AI Command found for '{ai_command}'.")
	if not work_order_template and not (work_order_title or "").strip():
		frappe.throw("Work Order Title is required.")

	def _insert():
		work_order = frappe.new_doc("AI Factory Work Order")
		work_order.ai_command = ai_command
		work_order.work_order_title = work_order_title
		work_order.description = description
		work_order.sequence = cint(sequence)
		work_order.work_order_type = work_order_type
		work_order.work_order_template = work_order_template
		work_order.status = "Draft"
		work_order.is_active = 1
		work_order.insert(ignore_permissions=True)
		frappe.db.commit()
		return work_order

	work_order = run_with_deadlock_retry(_insert)
	_log_work_order_audit(work_order, "Work Order Created", f"{work_order.name} created: {work_order.work_order_title}")
	return work_order


@frappe.whitelist()
def get_work_order_types():
	"""Every active AI Factory Work Order Type, alphabetically by name.
	Read-only; usable by any user with the DocType's own All-role read
	access."""
	return frappe.get_all(
		"AI Factory Work Order Type",
		filters={"is_active": 1},
		fields=["name", "type_name", "type_code", "description"],
		order_by="type_name asc",
	)


@frappe.whitelist()
def get_work_order_templates(work_order_type=None):
	"""Every active AI Factory Work Order Template, optionally narrowed to
	one work_order_type. Read-only; usable by any user with the DocType's
	own All-role read access."""
	filters = {"is_active": 1}
	if work_order_type:
		filters["work_order_type"] = work_order_type

	return frappe.get_all(
		"AI Factory Work Order Template",
		filters=filters,
		fields=[
			"name",
			"template_name",
			"template_code",
			"work_order_type",
			"default_work_order_title",
			"default_description",
			"default_sequence",
			"is_default",
		],
		order_by="template_name asc",
	)


@frappe.whitelist()
def get_work_orders_for_command(ai_command):
	"""Every active Work Order under one AI Command, in sequence order.
	Read-only; usable by any user with the DocType's own All-role read
	access."""
	return frappe.get_all(
		"AI Factory Work Order",
		filters={"ai_command": ai_command, "is_active": 1},
		fields=WORK_ORDER_FIELDS,
		order_by="sequence asc, creation asc",
	)


@frappe.whitelist()
def get_work_order_summary(ai_command):
	"""Rolled-up Work Order counts by status for one AI Command. Never
	raises — returns an all-zero summary if the command has no Work
	Orders yet."""
	try:
		rows = frappe.get_all(
			"AI Factory Work Order",
			filters={"ai_command": ai_command, "is_active": 1},
			fields=["status"],
		)
	except Exception:
		rows = []

	summary = {"total": len(rows)}
	for status in ("Draft", "Ready", "In Progress", "Blocked", "Completed", "Failed", "Cancelled"):
		summary[status] = len([row for row in rows if row.status == status])
	return summary


@frappe.whitelist()
def assign_agent_to_work_order(work_order_name, agent_code, role_in_execution):
	"""Assign an AI Factory Agent to a Work Order under a given role, reusing
	AI Factory Agent Assignment (the Phase 2.1 pattern already used for
	execution-level assignments) instead of a second, duplicate tracking
	doctype. System Manager only.

	Resolves work_order_name's own ai_command/project_app so the created
	assignment reads exactly like any other Agent Assignment against that
	execution, plus its work_order back-link. Delegates the actual
	create-or-reuse to create_agent_assignment, which dedupes by
	(execution_id, agent_code, role_in_execution, work_order) — calling this
	twice with the same three arguments returns the existing assignment's
	name instead of creating a second record.

	Returns None if agent_code doesn't resolve to a real, active AI Factory
	Agent (create_agent_assignment's own "never raises for that reason"
	convention) rather than throwing — but does throw if work_order_name
	itself doesn't exist or role_in_execution is blank, since those are
	caller programming errors, not an expected runtime condition."""
	frappe.only_for("System Manager")

	if not (role_in_execution or "").strip():
		frappe.throw("Role In Execution is required.")

	ai_command = frappe.db.get_value("AI Factory Work Order", work_order_name, "ai_command")
	if ai_command is None:
		frappe.throw(f"No AI Factory Work Order found for '{work_order_name}'.")

	project_app = frappe.db.get_value("AI Command", ai_command, "project_app")

	return create_agent_assignment(
		execution_id=ai_command,
		project_app=project_app,
		agent_code=agent_code,
		role_in_execution=role_in_execution,
		work_order=work_order_name,
	)


@frappe.whitelist()
def get_work_order_agent_assignments(work_order_name):
	"""Every AI Factory Agent Assignment linked to one Work Order, in
	creation order — how assignment_status is made visible from the Work
	Order (validation checklist for 15.4.2). Read-only; usable by any user
	with the DocType's own All-role read access. Never raises — returns an
	empty list if work_order_name is blank."""
	if not work_order_name:
		return []

	return frappe.get_all(
		"AI Factory Agent Assignment",
		filters={"work_order": work_order_name},
		fields=ASSIGNMENT_FIELDS,
		order_by="creation asc",
	)


def _set_work_order_status(work_order_name, status, extra_fields=None):
	def _write():
		work_order = _get_work_order_doc(work_order_name)
		previous_status = work_order.status
		work_order.status = status
		if status == "In Progress" and not work_order.started_at:
			work_order.started_at = now_datetime()
		if status in TERMINAL_STATUSES and not work_order.completed_at:
			work_order.completed_at = now_datetime()
		for field, value in (extra_fields or {}).items():
			work_order.set(field, value)
		work_order.save(ignore_permissions=True)
		frappe.db.commit()
		return work_order, previous_status

	work_order, previous_status = run_with_deadlock_retry(_write)
	event_type = "Work Order Completed" if status == "Completed" else "Work Order Status Changed"
	_log_work_order_audit(work_order, event_type, f"{work_order.name}: {previous_status} -> {status}")
	return work_order


@frappe.whitelist()
def mark_work_order_ready(work_order_name):
	"""Move a Work Order to Ready. System Manager only. Throws a friendly
	error if the Work Order's current status isn't Draft or Ready itself
	(see ai_factory_work_order.WORK_ORDER_STATUS_TRANSITIONS)."""
	frappe.only_for("System Manager")
	work_order = _set_work_order_status(work_order_name, "Ready")
	return {"name": work_order.name, "status": work_order.status}


@frappe.whitelist()
def mark_work_order_running(work_order_name):
	"""Move a Work Order to In Progress. System Manager only. Throws a
	friendly error if the Work Order's current status isn't Ready, Blocked,
	or In Progress itself (see
	ai_factory_work_order.WORK_ORDER_STATUS_TRANSITIONS)."""
	frappe.only_for("System Manager")
	work_order = _set_work_order_status(work_order_name, "In Progress")
	return {"name": work_order.name, "status": work_order.status}


@frappe.whitelist()
def mark_work_order_blocked(work_order_name):
	"""Move a Work Order to Blocked. System Manager only. Throws a friendly
	error if the Work Order's current status isn't In Progress or Blocked
	itself (see ai_factory_work_order.WORK_ORDER_STATUS_TRANSITIONS)."""
	frappe.only_for("System Manager")
	work_order = _set_work_order_status(work_order_name, "Blocked")
	return {"name": work_order.name, "status": work_order.status}


@frappe.whitelist()
def mark_work_order_completed(work_order_name, result_summary=None):
	"""Move a Work Order to Completed — a terminal status, so this Work
	Order can never change status again afterward. System Manager only."""
	frappe.only_for("System Manager")
	work_order = _set_work_order_status(
		work_order_name, "Completed", extra_fields={"result_summary": result_summary} if result_summary else None
	)
	return {"name": work_order.name, "status": work_order.status}


@frappe.whitelist()
def mark_work_order_failed(work_order_name, failure_reason=None):
	"""Move a Work Order to Failed — a terminal status, so this Work Order
	can never change status again afterward. System Manager only."""
	frappe.only_for("System Manager")
	work_order = _set_work_order_status(
		work_order_name, "Failed", extra_fields={"failure_reason": failure_reason} if failure_reason else None
	)
	return {"name": work_order.name, "status": work_order.status}


@frappe.whitelist()
def mark_work_order_cancelled(work_order_name):
	"""Move a Work Order to Cancelled — a terminal status, so this Work
	Order can never change status again afterward. System Manager only.
	Valid from every non-terminal status (Draft/Ready/In Progress/Blocked)."""
	frappe.only_for("System Manager")
	work_order = _set_work_order_status(work_order_name, "Cancelled")
	return {"name": work_order.name, "status": work_order.status}


# 15.4.1 default Work Order Types — plain classification, seeded once by the
# seed_default_work_order_types patch, never duplicated.
DEFAULT_WORK_ORDER_TYPES = [
	{"type_code": "feature", "type_name": "Feature", "description": "New functionality being built."},
	{"type_code": "bugfix", "type_name": "Bug Fix", "description": "Fixing incorrect or broken behavior."},
	{"type_code": "review", "type_name": "Review", "description": "Reviewing code, output, or a decision."},
	{"type_code": "deployment", "type_name": "Deployment", "description": "Building, migrating, or shipping a change."},
	{
		"type_code": "documentation",
		"type_name": "Documentation",
		"description": "Writing or updating documentation/knowledge notes.",
	},
	{
		"type_code": "refactor",
		"type_name": "Refactor",
		"description": "Restructuring existing code without changing its behavior.",
	},
]

# 15.4.1 default Work Order Templates — one default+active template per
# default type above, seeded once by the seed_default_work_order_templates
# patch, never duplicated. Every default_work_order_title here is
# deliberately generic; a caller creating a real Work Order is expected to
# pass its own work_order_title, which always wins over the template's.
DEFAULT_WORK_ORDER_TEMPLATES = [
	{
		"template_code": "feature_work_order_template",
		"template_name": "Feature Work Order (Default)",
		"work_order_type": "feature",
		"description": "Default reusable template for Feature work orders.",
		"default_work_order_title": "New Feature",
		"default_description": "Describe the feature to build, its scope, and its acceptance criteria.",
	},
	{
		"template_code": "bugfix_work_order_template",
		"template_name": "Bug Fix Work Order (Default)",
		"work_order_type": "bugfix",
		"description": "Default reusable template for Bug Fix work orders.",
		"default_work_order_title": "Bug Fix",
		"default_description": "Describe the bug, how to reproduce it, and the expected correct behavior.",
	},
	{
		"template_code": "review_work_order_template",
		"template_name": "Review Work Order (Default)",
		"work_order_type": "review",
		"description": "Default reusable template for Review work orders.",
		"default_work_order_title": "Code Review",
		"default_description": "Describe what needs to be reviewed and any specific concerns to check.",
	},
	{
		"template_code": "deployment_work_order_template",
		"template_name": "Deployment Work Order (Default)",
		"work_order_type": "deployment",
		"description": "Default reusable template for Deployment work orders.",
		"default_work_order_title": "Deployment",
		"default_description": "Describe what needs to be deployed and any pre/post-deployment checks.",
	},
	{
		"template_code": "documentation_work_order_template",
		"template_name": "Documentation Work Order (Default)",
		"work_order_type": "documentation",
		"description": "Default reusable template for Documentation work orders.",
		"default_work_order_title": "Documentation Update",
		"default_description": "Describe what needs to be documented and who the intended reader is.",
	},
	{
		"template_code": "refactor_work_order_template",
		"template_name": "Refactor Work Order (Default)",
		"work_order_type": "refactor",
		"description": "Default reusable template for Refactor work orders.",
		"default_work_order_title": "Refactor",
		"default_description": "Describe what's being restructured and why, and confirm behavior stays unchanged.",
	},
]


def seed_default_work_order_types():
	"""Create the default AI Factory Work Order Type records if missing.
	Idempotent — a type_code that already exists is left completely
	untouched (never re-created, never overwritten)."""
	created = []

	for work_order_type in DEFAULT_WORK_ORDER_TYPES:
		if frappe.db.exists("AI Factory Work Order Type", work_order_type["type_code"]):
			continue

		doc = frappe.new_doc("AI Factory Work Order Type")
		doc.update(work_order_type)
		doc.is_active = 1
		doc.insert(ignore_permissions=True)
		created.append(work_order_type["type_code"])

	if created:
		frappe.db.commit()
		WORK_ORDER_LOGGER.info("Seeded default AI Factory Work Order Types: %s", ", ".join(created))
	else:
		WORK_ORDER_LOGGER.info("Default AI Factory Work Order Types already present — nothing to seed.")

	return created


def seed_default_work_order_templates():
	"""Create the default AI Factory Work Order Template records if
	missing. Idempotent — a template_code that already exists is left
	completely untouched. Requires the matching AI Factory Work Order Type
	(seeded by seed_default_work_order_types) to already exist; silently
	skips any template whose work_order_type isn't there yet rather than
	failing the whole migrate."""
	created = []
	skipped = []

	for template in DEFAULT_WORK_ORDER_TEMPLATES:
		if frappe.db.exists("AI Factory Work Order Template", template["template_code"]):
			continue

		if not frappe.db.exists("AI Factory Work Order Type", template["work_order_type"]):
			skipped.append(template["template_code"])
			continue

		doc = frappe.new_doc("AI Factory Work Order Template")
		doc.update(template)
		doc.is_default = 1
		doc.is_active = 1
		doc.insert(ignore_permissions=True)
		created.append(template["template_code"])

	if created:
		frappe.db.commit()
		WORK_ORDER_LOGGER.info("Seeded default AI Factory Work Order Templates: %s", ", ".join(created))
	else:
		WORK_ORDER_LOGGER.info("Default AI Factory Work Order Templates already present — nothing to seed.")

	if skipped:
		WORK_ORDER_LOGGER.warning(
			"Skipped seeding work order templates with a missing work_order_type: %s", ", ".join(skipped)
		)

	return created
