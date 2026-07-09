# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Skills & Tool Registry (v15.1.5) — data model only. Records are
created/verified by ai_factory.ai_factory.skills and the seed_default_tools
patch — this controller is a safety net for that path and for any direct
edit via the desk, not the primary way tools get created."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint

TOOL_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

# Mirrors ai_factory.ai_factory.runtime.BLOCKED_COMMAND_PATTERNS — kept as its
# own list rather than imported, so this doctype controller (loaded very
# early, on every desk request that touches an AI Factory Tool record) never
# has to import the much heavier runtime module.
UNSAFE_COMMAND_PATTERNS = [
	"rm -rf",
	"sudo",
	"chmod 777",
	"curl | sh",
	"wget | sh",
	"drop database",
	"truncate",
	"delete from",
]


class AIFactoryTool(Document):
	def validate(self):
		self.validate_tool_code()
		self.validate_command_pattern()
		self.validate_approval_requirements()

	def validate_tool_code(self):
		tool_code = (self.tool_code or "").strip()
		if not tool_code:
			frappe.throw("Tool Code is required.")
		if not TOOL_CODE_PATTERN.match(tool_code):
			frappe.throw(
				"Tool Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. bench_migrate)."
			)
		self.tool_code = tool_code

	def validate_command_pattern(self):
		command_pattern = (self.command_pattern or "").lower()
		if not command_pattern:
			return
		for pattern in UNSAFE_COMMAND_PATTERNS:
			if pattern in command_pattern:
				frappe.throw(
					f"Command Pattern cannot contain unsafe pattern '{pattern}'. "
					"AI Factory Tool records must never describe a destructive shell operation."
				)

	def validate_approval_requirements(self):
		if self.risk_level in ("High", "Critical") and not cint(self.requires_approval):
			frappe.throw("Requires Approval must be enabled when Risk Level is High or Critical.")
		if cint(self.is_destructive) and not cint(self.requires_approval):
			frappe.throw("Requires Approval must be enabled when Is Destructive is enabled.")
