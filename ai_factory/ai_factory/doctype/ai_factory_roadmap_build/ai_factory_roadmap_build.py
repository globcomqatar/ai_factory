# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Roadmap Runner Foundation (v15.2.0 / Phase 2.2) — data model only.

This controller enforces the safety rules a roadmap build record must
satisfy before it's saved; it does not execute Claude Code or any pipeline
stage itself. See ai_factory.ai_factory.roadmap for the seed data and
tracking helpers that move a build through its status lifecycle."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint, now_datetime

BUILD_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AIFactoryRoadmapBuild(Document):
	def validate(self):
		self.validate_roadmap()
		self.validate_build_version()
		self.validate_build_code()
		self.validate_required_fields()
		self.validate_unique_active_build_version()
		self.validate_completed_at()

	def validate_roadmap(self):
		if not self.roadmap:
			frappe.throw("Roadmap is required.")

	def validate_build_version(self):
		if not (self.build_version or "").strip():
			frappe.throw("Build Version is required.")

	def validate_build_code(self):
		build_code = (self.build_code or "").strip()
		if not build_code:
			frappe.throw("Build Code is required.")
		if not BUILD_CODE_PATTERN.match(build_code):
			frappe.throw(
				"Build Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. build_15_2_0)."
			)
		self.build_code = build_code

	def validate_required_fields(self):
		if not (self.build_title or "").strip():
			frappe.throw("Build Title is required.")
		if not self.status:
			frappe.throw("Status is required.")
		if not self.approval_policy:
			frappe.throw("Approval Policy is required.")
		if not self.automation_mode:
			frappe.throw("Automation Mode is required.")

	def validate_unique_active_build_version(self):
		if not cint(self.is_active):
			return
		duplicate = frappe.db.exists(
			"AI Factory Roadmap Build",
			{
				"roadmap": self.roadmap,
				"build_version": self.build_version,
				"is_active": 1,
				"name": ["!=", self.name],
			},
		)
		if duplicate:
			frappe.throw(
				f"An active Roadmap Build for version '{self.build_version}' already exists in this roadmap."
			)

	def validate_completed_at(self):
		if self.status == "Completed" and not self.completed_at:
			self.completed_at = now_datetime()
