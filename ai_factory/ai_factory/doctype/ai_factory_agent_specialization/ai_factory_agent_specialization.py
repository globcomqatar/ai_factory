# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Learning & Specialization (v15.1.8) — data model only. Records are
created and recomputed by ai_factory.ai_factory.specialization
(update_agent_specialization_from_learning, called every time a learning
event is created, plus the seed_default_agent_specializations patch) — this
controller is a safety net for that path and for any direct edit via the
desk, not the primary way specialization records get written.

specialization_level is always derived here from confidence_score (see
calculate_specialization_level) — never something a caller or a desk user
is expected to set directly, same reasoning as AI Factory Agent KPI's
performance_grade."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt

from ai_factory.ai_factory.specialization import calculate_specialization_level

SPECIALIZATION_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactoryAgentSpecialization(Document):
	def validate(self):
		self.validate_required_fields()
		self.validate_specialization_code()
		self.clamp_confidence_score()
		self.calculate_level()
		self.validate_no_duplicate_active_specialization()

	def validate_required_fields(self):
		if not self.agent:
			frappe.throw("Agent is required.")
		if not (self.specialization_name or "").strip():
			frappe.throw("Specialization Name is required.")
		if not self.specialization_category:
			frappe.throw("Specialization Category is required.")

	def validate_specialization_code(self):
		specialization_code = (self.specialization_code or "").strip()
		if not specialization_code:
			frappe.throw("Specialization Code is required.")
		if not SPECIALIZATION_CODE_PATTERN.match(specialization_code):
			frappe.throw(
				"Specialization Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. frappe_backend)."
			)
		self.specialization_code = specialization_code

	def clamp_confidence_score(self):
		"""confidence_score must stay within [0, 100] regardless of how it was
		set — clamped rather than rejected, so a rounding/aggregation edge
		case in update_agent_specialization_from_learning can never turn into
		a hard save failure for a background recalculation."""
		self.confidence_score = max(0.0, min(100.0, flt(self.confidence_score)))

	def calculate_level(self):
		self.specialization_level = calculate_specialization_level(self.confidence_score, self.evidence_count)

	def validate_no_duplicate_active_specialization(self):
		"""Only one active specialization may exist for the same
		(agent, specialization_code) pair — the same specialization being
		recomputed should update the existing record in place (see
		ai_factory.ai_factory.specialization's upsert logic), never insert a
		second one. specialization_code is deliberately NOT a globally
		unique field (two different agents may both have a "frappe_backend"
		specialization) — this check is scoped to one agent."""
		if not cint(self.is_active):
			return
		if not (self.agent and self.specialization_code):
			return

		duplicate = frappe.db.exists(
			"AI Factory Agent Specialization",
			{
				"name": ["!=", self.name or ""],
				"agent": self.agent,
				"specialization_code": self.specialization_code,
				"is_active": 1,
			},
		)
		if duplicate:
			frappe.throw(
				f"'{self.agent}' already has an active specialization with code '{self.specialization_code}' "
				f"(see '{duplicate}')."
			)
