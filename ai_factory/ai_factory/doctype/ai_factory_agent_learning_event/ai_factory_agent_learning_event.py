# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Learning & Specialization (v15.1.8) — data model only. Records are
created by ai_factory.ai_factory.specialization.create_learning_event
(called from the runtime's pipeline-outcome/handoff-transition points) —
this controller is a safety net for that path and for any direct edit via
the desk, not the primary way learning events get created. Unlike AI
Factory Agent Specialization (an upserted per-agent profile), this is an
append-only log — every real occurrence gets its own record, so there is no
duplicate-prevention rule here."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint


class AIFactoryAgentLearningEvent(Document):
	def validate(self):
		self.validate_learning_code()
		self.validate_required_fields()
		self.clamp_impact_score()

	def validate_learning_code(self):
		learning_code = (self.learning_code or "").strip()
		if not learning_code:
			frappe.throw("Learning Code is required.")
		if not re.match(r"^[a-z][a-z0-9_]*$", learning_code):
			frappe.throw(
				"Learning Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. successful_assignment_a1b2c3d4)."
			)
		self.learning_code = learning_code

	def validate_required_fields(self):
		if not self.agent:
			frappe.throw("Agent is required.")
		if not self.learning_type:
			frappe.throw("Learning Type is required.")
		if not self.specialization_category:
			frappe.throw("Specialization Category is required.")
		if not (self.summary or "").strip():
			frappe.throw("Summary is required.")

	def clamp_impact_score(self):
		"""impact_score must stay within [1, 10] regardless of how it was
		set — clamped rather than rejected, matching AI Factory Agent
		Specialization's confidence_score clamp, so a background write can
		never hard-fail on this."""
		self.impact_score = max(1, min(10, cint(self.impact_score) or 1))
