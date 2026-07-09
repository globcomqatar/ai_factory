# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Skills & Tool Registry (v15.1.5) — data model only. Assignment
records are created by ai_factory.ai_factory.skills.assign_tool_to_agent
(called from the seed patch and from any future agent-onboarding flow) —
this controller is a safety net for that path and for any direct edit via
the desk, not the primary way assignments get created."""

import frappe
from frappe.model.document import Document
from frappe.utils import cint


class AIFactoryAgentTool(Document):
	def validate(self):
		self.validate_agent_is_active()
		self.validate_tool_is_active_and_approval_gated()
		self.validate_no_duplicate_active_assignment()

	def validate_agent_is_active(self):
		if not self.agent:
			return

		agent = frappe.db.get_value("AI Factory Agent", self.agent, ["status", "is_active"], as_dict=True)
		if not agent:
			frappe.throw(f"Agent '{self.agent}' does not exist.")

		if agent.status in ("Disabled", "Retired") or not cint(agent.is_active):
			frappe.throw(f"'{self.agent}' is Disabled, Retired, or inactive and cannot be assigned a tool.")

	def validate_tool_is_active_and_approval_gated(self):
		if not self.tool:
			return

		tool = frappe.db.get_value(
			"AI Factory Tool", self.tool, ["is_active", "risk_level", "is_destructive"], as_dict=True
		)
		if not tool:
			frappe.throw(f"Tool '{self.tool}' does not exist.")

		if not cint(tool.is_active) and cint(self.is_active):
			frappe.throw(f"'{self.tool}' is inactive and cannot be assigned to an agent.")

		if tool.risk_level in ("High", "Critical") and not cint(self.requires_runtime_approval):
			frappe.throw(f"Requires Runtime Approval must be enabled — '{self.tool}' has Risk Level '{tool.risk_level}'.")

		if cint(tool.is_destructive) and not cint(self.requires_runtime_approval):
			frappe.throw(f"Requires Runtime Approval must be enabled — '{self.tool}' is marked Is Destructive.")

	def validate_no_duplicate_active_assignment(self):
		if not (self.agent and self.tool and cint(self.is_active)):
			return

		duplicate = frappe.db.exists(
			"AI Factory Agent Tool",
			{"name": ["!=", self.name or ""], "agent": self.agent, "tool": self.tool, "is_active": 1},
		)
		if duplicate:
			frappe.throw(f"'{self.agent}' is already actively assigned the tool '{self.tool}' (see '{duplicate}').")
