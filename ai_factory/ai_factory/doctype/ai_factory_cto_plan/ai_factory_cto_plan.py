# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""AI CTO Planning Engine Foundation (v15.2.1 / Phase 2.2) — data model
only. This controller enforces the safety rules a CTO plan record must
satisfy before it's saved; it does not generate, approve, or execute
anything itself. See ai_factory.ai_factory.cto_planning for the planning
helpers that create/mutate these records."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint, now_datetime

PLAN_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactoryCTOPlan(Document):
	def validate(self):
		self.validate_plan_code()
		self.validate_required_fields()
		self.validate_approval_fields()
		self.validate_unique_active_plan()

	def validate_plan_code(self):
		plan_code = (self.plan_code or "").strip()
		if not plan_code:
			frappe.throw("Plan Code is required.")
		if not PLAN_CODE_PATTERN.match(plan_code):
			frappe.throw(
				"Plan Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. plan_15_2_1)."
			)
		self.plan_code = plan_code

	def validate_required_fields(self):
		if not (self.plan_title or "").strip():
			frappe.throw("Plan Title is required.")
		if not self.planning_status:
			frappe.throw("Planning Status is required.")
		if not self.automation_mode:
			frappe.throw("Automation Mode is required.")
		if not self.execution_scope:
			frappe.throw("Execution Scope is required.")

	def validate_approval_fields(self):
		if self.planning_status == "Approved":
			if not self.approved_by:
				self.approved_by = frappe.session.user
			if not self.approved_at:
				self.approved_at = now_datetime()

	def validate_unique_active_plan(self):
		if not cint(self.is_active) or not self.roadmap_build:
			return
		if self.planning_status in ("Superseded", "Rejected"):
			return
		duplicate = frappe.db.exists(
			"AI Factory CTO Plan",
			{
				"roadmap_build": self.roadmap_build,
				"is_active": 1,
				"planning_status": ["not in", ("Superseded", "Rejected")],
				"name": ["!=", self.name],
			},
		)
		if duplicate:
			frappe.throw(
				f"An active CTO Plan already exists for this Roadmap Build ({duplicate}). "
				"Supersede or reject it before creating another."
			)
