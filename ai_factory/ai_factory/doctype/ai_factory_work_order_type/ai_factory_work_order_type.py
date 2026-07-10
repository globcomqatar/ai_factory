# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Work Order Types & Templates (v15.4.1 / Phase 2.4 extension) — data model
only, mirroring how ai_factory_prompt_template.py validates template_code.
Classifies AI Factory Work Order records (e.g. Feature, Bug Fix, Review,
Deployment) so an AI Factory Work Order Template can target one type and
AI Factory Work Order.work_order_type can filter/report by it. Nothing here
changes existing Work Order behavior — work_order_type stays optional."""

import re

import frappe
from frappe.model.document import Document

TYPE_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactoryWorkOrderType(Document):
	def validate(self):
		self.validate_type_code()

	def validate_type_code(self):
		type_code = (self.type_code or "").strip()
		if not type_code:
			frappe.throw("Type Code is required.")
		if not TYPE_CODE_PATTERN.match(type_code):
			frappe.throw(
				"Type Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. feature, bugfix, deployment)."
			)
		self.type_code = type_code
