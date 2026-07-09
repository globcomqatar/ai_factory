# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Collaboration & Handoffs (v15.1.7) — data model only. Records are
created and transitioned by ai_factory.ai_factory.handoffs (create_agent_handoff
/ accept_agent_handoff / reject_agent_handoff / complete_agent_handoff /
block_agent_handoff, called from the runtime's pipeline-transition points)
— this controller is a safety net for that path and for any direct edit via
the desk, not the primary way handoffs get created or transitioned."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint

HANDOFF_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactoryAgentHandoff(Document):
	def validate(self):
		self.validate_handoff_code()
		self.validate_required_fields()
		self.validate_to_agent_is_active()
		self.validate_status_reasons()
		self.validate_no_duplicate_active_handoff()

	def validate_handoff_code(self):
		handoff_code = (self.handoff_code or "").strip()
		if not handoff_code:
			frappe.throw("Handoff Code is required.")
		if not HANDOFF_CODE_PATTERN.match(handoff_code):
			frappe.throw(
				"Handoff Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. planning_to_development_a1b2c3d4)."
			)
		self.handoff_code = handoff_code

	def validate_required_fields(self):
		if not self.to_agent:
			frappe.throw("To Agent is required.")
		if not (self.summary or "").strip():
			frappe.throw("Summary is required.")
		if not self.handoff_type:
			frappe.throw("Handoff Type is required.")
		if not self.handoff_status:
			frappe.throw("Handoff Status is required.")
		if not self.priority:
			frappe.throw("Priority is required.")

	def validate_to_agent_is_active(self):
		agent = frappe.db.get_value("AI Factory Agent", self.to_agent, ["status", "is_active"], as_dict=True)
		if not agent:
			frappe.throw(f"Agent '{self.to_agent}' does not exist.")

		if agent.status in ("Disabled", "Retired") or not cint(agent.is_active):
			frappe.throw(f"'{self.to_agent}' is Disabled, Retired, or inactive and cannot receive a handoff.")

	def validate_status_reasons(self):
		if self.handoff_status == "Rejected" and not (self.rejection_reason or "").strip():
			frappe.throw("Rejection Reason is required when Handoff Status is 'Rejected'.")
		if self.handoff_status == "Blocked" and not (self.blocker_reason or "").strip():
			frappe.throw("Blocker Reason is required when Handoff Status is 'Blocked'.")

	def validate_no_duplicate_active_handoff(self):
		"""Only one active handoff may exist for the same (execution_id,
		from_agent, to_agent, handoff_type, summary) combination — a repeated
		call for the same pipeline transition within the same execution
		should reuse the existing record (see
		ai_factory.ai_factory.handoffs.create_agent_handoff's own
		exists-check), never insert a second one."""
		if not cint(self.is_active):
			return
		if not (self.execution_id and self.to_agent and self.handoff_type and self.summary):
			return

		duplicate = frappe.db.exists(
			"AI Factory Agent Handoff",
			{
				"name": ["!=", self.name or ""],
				"execution_id": self.execution_id,
				"from_agent": self.from_agent,
				"to_agent": self.to_agent,
				"handoff_type": self.handoff_type,
				"summary": self.summary,
				"is_active": 1,
			},
		)
		if duplicate:
			frappe.throw(
				f"An active handoff already exists for this execution/agents/type/summary (see '{duplicate}')."
			)
