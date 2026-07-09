# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Certification & Readiness (v15.1.9) — data model only. Records are
created and upserted by ai_factory.ai_factory.certification.certify_agent
(called from the seed_default_agent_certifications patch, the "Certify
Agent" button, and any future automated re-certification) — this controller
is a safety net for that path and for any direct edit via the desk, not the
primary way certification records get written."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt

CERTIFICATION_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

# certification_status values that represent "this agent is actually
# certified" — used by validate_score_vs_minimum/validate_disabled_agent
# below; kept as a set (not a hardcoded "in (...)" check) so the rule reads
# the same way everywhere it's checked.
CERTIFIED_STATUSES = {"Certified", "Certified with Conditions"}


class AIFactoryAgentCertification(Document):
	def validate(self):
		self.validate_certification_code()
		self.validate_required_fields()
		self.clamp_scores()
		self.validate_score_vs_minimum()
		self.validate_status_reasons()
		self.validate_not_disabled_or_retired()

	def validate_certification_code(self):
		certification_code = (self.certification_code or "").strip()
		if not certification_code:
			frappe.throw("Certification Code is required.")
		if not CERTIFICATION_CODE_PATTERN.match(certification_code):
			frappe.throw(
				"Certification Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. general_readiness_a1b2c3d4)."
			)
		self.certification_code = certification_code

	def validate_required_fields(self):
		if not self.agent:
			frappe.throw("Agent is required.")
		if not self.certification_type:
			frappe.throw("Certification Type is required.")
		if not self.certification_status:
			frappe.throw("Certification Status is required.")
		if not self.readiness_level:
			frappe.throw("Readiness Level is required.")

	def clamp_scores(self):
		"""certification_score/minimum_required_score must stay within
		[0, 100] regardless of how they were set — clamped rather than
		rejected, matching every other Percent field in this app, so a
		background certify_agent run can never hard-fail on this."""
		self.certification_score = max(0.0, min(100.0, flt(self.certification_score)))
		self.minimum_required_score = max(0.0, min(100.0, flt(self.minimum_required_score)))

	def validate_score_vs_minimum(self):
		if self.certification_status == "Certified" and flt(self.certification_score) < flt(self.minimum_required_score):
			frappe.throw(
				f"Certification Score ({self.certification_score}) must be at least Minimum Required Score "
				f"({self.minimum_required_score}) for Certification Status 'Certified'."
			)

	def validate_status_reasons(self):
		if self.certification_status == "Failed" and not (self.failure_reasons or "").strip():
			frappe.throw("Failure Reasons is required when Certification Status is 'Failed'.")
		if self.certification_status == "Certified with Conditions" and not (self.conditions or "").strip():
			frappe.throw("Conditions is required when Certification Status is 'Certified with Conditions'.")

	def validate_not_disabled_or_retired(self):
		if self.certification_status not in CERTIFIED_STATUSES:
			return
		if not self.agent:
			return

		agent = frappe.db.get_value("AI Factory Agent", self.agent, ["status", "is_active"], as_dict=True)
		if not agent:
			frappe.throw(f"Agent '{self.agent}' does not exist.")

		if agent.status in ("Disabled", "Retired") or not cint(agent.is_active):
			frappe.throw(f"'{self.agent}' is Disabled, Retired, or inactive and cannot be certified.")
