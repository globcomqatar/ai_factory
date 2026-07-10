# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Roadmap Runner Foundation (v15.2.0 / Phase 2.2) — data model only.

This controller enforces the safety rules a roadmap phase record must
satisfy before it's saved; it does not seed, refresh, or execute anything
itself. See ai_factory.ai_factory.roadmap for the seed data and tracking
helpers."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt

PHASE_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactoryRoadmapPhase(Document):
	def validate(self):
		self.validate_roadmap()
		self.validate_phase_code()
		self.validate_required_fields()
		self.validate_progress_percent()
		self.validate_unique_active_phase_code()

	def validate_roadmap(self):
		if not self.roadmap:
			frappe.throw("Roadmap is required.")

	def validate_phase_code(self):
		phase_code = (self.phase_code or "").strip()
		if not phase_code:
			frappe.throw("Phase Code is required.")
		if not PHASE_CODE_PATTERN.match(phase_code):
			frappe.throw(
				"Phase Code must be lowercase snake_case or phase style (e.g. phase_2_2): start "
				"with a letter, and use only lowercase letters, numbers, and underscores."
			)
		self.phase_code = phase_code

	def validate_required_fields(self):
		if not (self.phase_title or "").strip():
			frappe.throw("Phase Title is required.")
		if not self.status:
			frappe.throw("Status is required.")

	def validate_progress_percent(self):
		if self.progress_percent is None:
			return
		if flt(self.progress_percent) < 0 or flt(self.progress_percent) > 100:
			frappe.throw("Progress Percent must be between 0 and 100.")

	def validate_unique_active_phase_code(self):
		if not cint(self.is_active):
			return
		duplicate = frappe.db.exists(
			"AI Factory Roadmap Phase",
			{
				"roadmap": self.roadmap,
				"phase_code": self.phase_code,
				"is_active": 1,
				"name": ["!=", self.name],
			},
		)
		if duplicate:
			frappe.throw(
				f"An active Roadmap Phase with code '{self.phase_code}' already exists for this roadmap."
			)
