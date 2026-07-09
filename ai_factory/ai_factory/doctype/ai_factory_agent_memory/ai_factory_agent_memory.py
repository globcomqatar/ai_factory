# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Memory & Runtime Context Foundation (v15.1.4) — data model only.
Records are created by ai_factory.ai_factory.memory (called from the
prompt compiler and from the runtime's execution-completion hook) — this
controller is a safety net for that path and for any direct edit via the
desk, not the primary way memories get created. This is not the Knowledge
Engine or the Project Registry — just a place to remember short, safe
summaries and surface them back into future compiled prompts."""

import re

import frappe
from frappe.model.document import Document

MEMORY_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactoryAgentMemory(Document):
	def validate(self):
		self.validate_memory_code()
		self.validate_scope_requirements()

	def validate_memory_code(self):
		memory_code = (self.memory_code or "").strip()
		if not memory_code:
			frappe.throw("Memory Code is required.")
		if not MEMORY_CODE_PATTERN.match(memory_code):
			frappe.throw(
				"Memory Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. runtime_lesson_event_registration_a1b2c3d4)."
			)
		self.memory_code = memory_code

	def validate_scope_requirements(self):
		if self.memory_scope == "Project" and not self.project_app:
			frappe.throw("Project App is required when Memory Scope is 'Project'.")
		if self.memory_scope == "Agent" and not self.agent:
			frappe.throw("Agent is required when Memory Scope is 'Agent'.")
		if self.memory_scope == "Execution" and not self.execution_id:
			frappe.throw("Execution ID is required when Memory Scope is 'Execution'.")
