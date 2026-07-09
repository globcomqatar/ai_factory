# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Prompt Compiler Foundation (v15.1.2 / Phase 2.1 extension) — data
model only. ai_factory.ai_factory.prompts reads these records to compile a
prompt; nothing in the Phase 1 runtime (ai_factory.ai_factory.runtime) reads
or depends on them yet — see that module's docstring."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint

TEMPLATE_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactoryPromptTemplate(Document):
	def validate(self):
		self.validate_template_code()
		self.validate_single_default()

	def validate_template_code(self):
		template_code = (self.template_code or "").strip()
		if not template_code:
			frappe.throw("Template Code is required.")
		if not TEMPLATE_CODE_PATTERN.match(template_code):
			frappe.throw(
				"Template Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. frappe_backend_engineer_development_prompt)."
			)
		self.template_code = template_code

	def validate_single_default(self):
		if not (cint(self.is_default) and cint(self.is_active)):
			return

		conflict = frappe.db.exists(
			"AI Factory Prompt Template",
			{
				"name": ["!=", self.name or ""],
				"template_type": self.template_type,
				"target_agent": self.target_agent or "",
				"is_default": 1,
				"is_active": 1,
			},
		)
		if conflict:
			frappe.throw(
				f"'{conflict}' is already the default active template for "
				f"'{self.template_type}'{' / ' + self.target_agent if self.target_agent else ''}. "
				"Unset it as default (or inactive) before making this one the default."
			)
