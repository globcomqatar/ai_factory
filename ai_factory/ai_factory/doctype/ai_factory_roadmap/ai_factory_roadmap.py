# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Roadmap Runner Foundation (v15.2.0 / Phase 2.2) — data model only.

This controller enforces the safety rules a roadmap record must satisfy
before it's saved; it does not seed, refresh, or execute anything itself.
See ai_factory.ai_factory.roadmap for the seed data and tracking helpers."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import flt

ROADMAP_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactoryRoadmap(Document):
	def validate(self):
		self.validate_roadmap_code()
		self.validate_required_fields()
		self.validate_progress_percent()

	def validate_roadmap_code(self):
		roadmap_code = (self.roadmap_code or "").strip()
		if not roadmap_code:
			frappe.throw("Roadmap Code is required.")
		if not ROADMAP_CODE_PATTERN.match(roadmap_code):
			frappe.throw(
				"Roadmap Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. ai_factory_v15_master_roadmap)."
			)
		self.roadmap_code = roadmap_code

	def validate_required_fields(self):
		if not (self.roadmap_name or "").strip():
			frappe.throw("Roadmap Name is required.")
		if not self.roadmap_type:
			frappe.throw("Roadmap Type is required.")
		if not self.status:
			frappe.throw("Status is required.")
		if not self.automation_mode:
			frappe.throw("Automation Mode is required.")

	def validate_progress_percent(self):
		if self.progress_percent is None:
			return
		if flt(self.progress_percent) < 0 or flt(self.progress_percent) > 100:
			frappe.throw("Progress Percent must be between 0 and 100.")
