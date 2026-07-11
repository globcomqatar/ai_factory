# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Work Order Foundation (v15.4.0 / Phase 2.4) — data model only. This
controller enforces the safety rules a work order record must satisfy
before it's saved; it does not assign agents or change how its linked AI
Command executes. See ai_factory.ai_factory.work_order for the
create/list/summary helpers that create these records — none of which are
wired into the existing runtime pipeline yet.

Work Order Status Lifecycle (v15.4.3 / Phase 2.4 extension) adds
validate_status_transition, enforcing WORK_ORDER_STATUS_TRANSITIONS below
so a Work Order can't jump straight from Draft to Completed or otherwise
skip its lifecycle. Completed/Failed/Cancelled (TERMINAL_STATUSES) are
terminal — once set, no further status change is accepted, same convention
AI Factory Project App's PROJECT_STATUS_TRANSITIONS already uses for
Retired. A brand-new Work Order must start as Draft (its own field
default, and the only value ai_factory.ai_factory.work_order.
create_work_order ever sets), so any other starting status is rejected
too — this is what keeps a Work Order from ever being inserted straight
into an ambiguous or already-terminal state.

Work Order Types & Templates (v15.4.1 / Phase 2.4 extension) adds
work_order_type (an AI Factory Work Order Type classification) and
work_order_template (an optional AI Factory Work Order Template to pre-fill
from) — see apply_work_order_template below. Since it runs first in
validate(), on every save, applying the same template twice is a no-op: the
second pass finds every field it would set already non-blank and changes
nothing.

Retry & Recovery (v15.5.4 / Phase 2.5 extension) adds the one deliberate
exception to "terminal means terminal": WORK_ORDER_STATUS_TRANSITIONS now
lets a Failed Work Order move back to Ready. Completed and Cancelled still
allow no way out at all. This is what lets
ai_factory.ai_factory.work_order.retry_work_order (and, through it,
ai_factory.ai_factory.orchestrator.resume_orchestrated_execution) resume an
orchestrated run from its failed Work Order instead of every failure being
permanent."""

import frappe
from frappe.model.document import Document
from frappe.utils import cint, now_datetime

TERMINAL_STATUSES = ("Completed", "Failed", "Cancelled")

# Maps each status to the set of statuses it may move to (including itself,
# so re-saving without changing status never trips the check). Keep this in
# one place, same convention as AI Factory Project App's
# PROJECT_STATUS_TRANSITIONS — every status in TERMINAL_STATUSES maps to
# only itself, i.e. no way out once reached.
WORK_ORDER_STATUS_TRANSITIONS = {
	"Draft": {"Draft", "Ready", "Cancelled"},
	"Ready": {"Ready", "Draft", "In Progress", "Cancelled"},
	"In Progress": {"In Progress", "Blocked", "Completed", "Failed", "Cancelled"},
	"Blocked": {"Blocked", "In Progress", "Failed", "Cancelled"},
	# Failed is the one deliberate exception to "terminal means terminal" —
	# v15.5.4 Retry & Recovery's retry_work_order (ai_factory.ai_factory.
	# work_order) moves a Failed Work Order back to Ready so it, and
	# whatever is downstream of it, can run again. Completed/Cancelled still
	# allow no way out at all.
	"Failed": {"Failed", "Ready"},
	**{status: {status} for status in TERMINAL_STATUSES if status != "Failed"},
}


class AIFactoryWorkOrder(Document):
	def validate(self):
		self.apply_work_order_template()
		self.validate_required_fields()
		self.validate_status_transition()
		self.validate_started_at()
		self.validate_completed_at()

	def apply_work_order_template(self):
		"""Pre-fill work_order_type/work_order_title/description/sequence from
		work_order_template, if set — but only ever into a field that is still
		blank. A caller-supplied value always wins, and a field already filled
		by a previous apply is never overwritten, which is what makes re-saving
		(or re-applying) the same template idempotent."""
		if not self.work_order_template:
			return

		template = frappe.db.get_value(
			"AI Factory Work Order Template",
			self.work_order_template,
			["work_order_type", "default_work_order_title", "default_description", "default_sequence", "is_active"],
			as_dict=True,
		)
		if not template:
			frappe.throw(f"No AI Factory Work Order Template found for '{self.work_order_template}'.")
		if not cint(template.is_active):
			frappe.throw(f"'{self.work_order_template}' is not an active Work Order Template.")

		if not self.work_order_type:
			self.work_order_type = template.work_order_type
		if not (self.work_order_title or "").strip():
			self.work_order_title = template.default_work_order_title
		if not self.description:
			self.description = template.default_description
		if not self.sequence:
			self.sequence = template.default_sequence

	def validate_required_fields(self):
		if not self.ai_command:
			frappe.throw("AI Command is required.")
		if not (self.work_order_title or "").strip():
			frappe.throw("Work Order Title is required.")
		if not self.status:
			frappe.throw("Status is required.")

	def validate_status_transition(self):
		"""A new Work Order may only start as Draft — its own field default,
		and the only value create_work_order ever sets — so it can never be
		inserted straight into an ambiguous or already-terminal status. An
		existing Work Order may only move to a status its previous status's
		WORK_ORDER_STATUS_TRANSITIONS entry allows; Completed/Failed/Cancelled
		(TERMINAL_STATUSES) allow no further change at all."""
		if self.is_new():
			if self.status and self.status != "Draft":
				frappe.throw(f"A new Work Order must start as 'Draft', not '{self.status}'.")
			return

		previous_status = frappe.db.get_value("AI Factory Work Order", self.name, "status")
		if not previous_status or previous_status == self.status:
			return

		allowed = WORK_ORDER_STATUS_TRANSITIONS.get(previous_status, set())
		if self.status not in allowed:
			frappe.throw(
				f"Cannot change Work Order status from '{previous_status}' to '{self.status}'. "
				f"Allowed next status(es): {', '.join(sorted(allowed - {previous_status})) or 'none — this status is final'}."
			)

	def validate_started_at(self):
		if self.status == "In Progress" and not self.started_at:
			self.started_at = now_datetime()

	def validate_completed_at(self):
		if self.status in TERMINAL_STATUSES and not self.completed_at:
			self.completed_at = now_datetime()
