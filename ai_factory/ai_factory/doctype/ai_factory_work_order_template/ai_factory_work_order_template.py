# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Work Order Types & Templates (v15.4.1 / Phase 2.4 extension) — data model
only, mirroring ai_factory_prompt_template.py's template_code/single-default
validation. A template's default_work_order_title/default_description/
default_sequence are read by AIFactoryWorkOrder.apply_work_order_template
(see ai_factory_work_order.py) to pre-fill a new Work Order that references
this template — never applied here, and never applied to an existing
non-blank field."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint

TEMPLATE_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactoryWorkOrderTemplate(Document):
	def validate(self):
		self.validate_template_code()
		self.validate_default_work_order_title()
		self.validate_single_default()

	def validate_template_code(self):
		template_code = (self.template_code or "").strip()
		if not template_code:
			frappe.throw("Template Code is required.")
		if not TEMPLATE_CODE_PATTERN.match(template_code):
			frappe.throw(
				"Template Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. feature_work_order_template)."
			)
		self.template_code = template_code

	def validate_default_work_order_title(self):
		if not (self.default_work_order_title or "").strip():
			frappe.throw(
				"Default Work Order Title is required — a template must always be able to fill "
				"AI Factory Work Order's required Work Order Title field."
			)

	def validate_single_default(self):
		if not (cint(self.is_default) and cint(self.is_active)):
			return

		conflict = frappe.db.exists(
			"AI Factory Work Order Template",
			{
				"name": ["!=", self.name or ""],
				"work_order_type": self.work_order_type,
				"is_default": 1,
				"is_active": 1,
			},
		)
		if conflict:
			frappe.throw(
				f"'{conflict}' is already the default active template for Work Order Type "
				f"'{self.work_order_type}'. Unset it as default (or inactive) before making this one "
				"the default."
			)
