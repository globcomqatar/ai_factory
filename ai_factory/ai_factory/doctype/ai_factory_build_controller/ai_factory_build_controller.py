# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Autonomous Build Controller Foundation (v15.2.2 / Phase 2.2) — data
model only. This controller enforces the safety rules a build controller
record must satisfy before it's saved; it does not run, approve, or
execute anything itself. See ai_factory.ai_factory.build_controller for
the helpers that create/mutate these records and connect them to the
existing runtime execution pipeline."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint, now_datetime

CONTROLLER_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactoryBuildController(Document):
	def validate(self):
		self.validate_controller_code()
		self.validate_required_fields()
		self.validate_max_auto_steps()
		self.validate_approval_fields()
		self.validate_failure_reason()

	def validate_controller_code(self):
		controller_code = (self.controller_code or "").strip()
		if not controller_code:
			frappe.throw("Controller Code is required.")
		if not CONTROLLER_CODE_PATTERN.match(controller_code):
			frappe.throw(
				"Controller Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. controller_15_2_2)."
			)
		self.controller_code = controller_code

	def validate_required_fields(self):
		if not (self.controller_name or "").strip():
			frappe.throw("Controller Name is required.")
		if not self.controller_status:
			frappe.throw("Controller Status is required.")
		if not self.automation_mode:
			frappe.throw("Automation Mode is required.")
		if not self.execution_scope:
			frappe.throw("Execution Scope is required.")
		if not self.approval_status:
			frappe.throw("Approval Status is required.")

	def validate_max_auto_steps(self):
		steps = cint(self.max_auto_steps)
		if steps < 1 or steps > 10:
			frappe.throw("Max Auto Steps must be between 1 and 10.")

	def validate_approval_fields(self):
		if self.approval_status == "Approved":
			if not self.approved_by:
				self.approved_by = frappe.session.user
			if not self.approved_at:
				self.approved_at = now_datetime()

	def validate_failure_reason(self):
		if self.controller_status == "Failed" and not (self.failure_reason or "").strip():
			self.failure_reason = "Execution failed — no detailed reason captured."
