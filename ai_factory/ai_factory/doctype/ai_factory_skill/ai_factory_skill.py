# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Skills & Tool Registry (v15.1.5) — data model only. Records are
created/verified by ai_factory.ai_factory.skills and the seed_default_skills
patch — this controller is a safety net for that path and for any direct
edit via the desk, not the primary way skills get created."""

import re

import frappe
from frappe.model.document import Document

SKILL_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactorySkill(Document):
	def validate(self):
		self.validate_skill_code()

	def validate_skill_code(self):
		skill_code = (self.skill_code or "").strip()
		if not skill_code:
			frappe.throw("Skill Code is required.")
		if not SKILL_CODE_PATTERN.match(skill_code):
			frappe.throw(
				"Skill Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. frappe_doctype_design)."
			)
		self.skill_code = skill_code
