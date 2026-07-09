# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Certification & Readiness (v15.1.9) — data model only. Records are
created by ai_factory.ai_factory.certification.run_agent_readiness_check
(called from certify_agent and the "Run Readiness Check" button) — this
controller is a safety net for that path and for any direct edit via the
desk, not the primary way readiness checks get created. Like AI Factory
Agent Learning Event, this is an append-only log — every check run gets its
own record, so there is no duplicate-prevention rule here."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import flt


class AIFactoryAgentReadinessCheck(Document):
	def validate(self):
		self.validate_check_code()
		self.validate_required_fields()
		self.clamp_score()

	def validate_check_code(self):
		check_code = (self.check_code or "").strip()
		if not check_code:
			frappe.throw("Check Code is required.")
		if not re.match(r"^[a-z][a-z0-9_]*$", check_code):
			frappe.throw(
				"Check Code must be lowercase snake_case: start with a letter, and use only lowercase "
				"letters, numbers, and underscores (e.g. skills_a1b2c3d4)."
			)
		self.check_code = check_code

	def validate_required_fields(self):
		if not self.agent:
			frappe.throw("Agent is required.")
		if not self.check_category:
			frappe.throw("Check Category is required.")
		if not self.check_status:
			frappe.throw("Check Status is required.")

	def clamp_score(self):
		"""score must stay within [0, 100] regardless of how it was set —
		clamped rather than rejected, matching every other Percent field in
		this app."""
		self.score = max(0.0, min(100.0, flt(self.score)))
