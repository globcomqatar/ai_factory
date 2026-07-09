# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Architecture Foundation (v15.1.0 / Phase 2.1) — data model only.

This controller enforces the safety rules an agent record must satisfy
before it's saved; it does not run anything itself. The Phase 1 runtime
engine (ai_factory.ai_factory.runtime) does not read AI Factory Agent
records — this DocType is the foundation for future orchestration work."""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import cint

from ai_factory.ai_factory.agents import AGENT_LOGGER

AGENT_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

# authority_level values allowed to carry can_deploy=1 — kept as a set (not a
# hardcoded "in (...)" check) so the rule reads the same way at every call site.
DEPLOY_AUTHORITY_LEVELS = {"Level 6 - Deployment", "Level 7 - Production-Critical"}


class AIFactoryAgent(Document):
	def validate(self):
		self.validate_agent_code()
		self.validate_deploy_authority()
		self.validate_approval_requirements()

	def validate_agent_code(self):
		agent_code = (self.agent_code or "").strip()
		if not agent_code:
			frappe.throw("Agent Code is required.")
		if not AGENT_CODE_PATTERN.match(agent_code):
			frappe.throw(
				"Agent Code must be lowercase snake_case: start with a letter, and use only "
				"lowercase letters, numbers, and underscores (e.g. frappe_backend_engineer)."
			)
		self.agent_code = agent_code

	def validate_deploy_authority(self):
		if cint(self.can_deploy) and self.authority_level not in DEPLOY_AUTHORITY_LEVELS:
			frappe.throw(
				"An agent with 'Can Deploy' enabled must have Authority Level "
				"'Level 6 - Deployment' or 'Level 7 - Production-Critical'."
			)

	def validate_approval_requirements(self):
		if cint(self.can_modify_database) and not cint(self.requires_approval):
			frappe.throw(
				"An agent with 'Can Modify Database' enabled must also have "
				"'Requires Approval' enabled."
			)
		if cint(self.can_create_app) and not cint(self.requires_approval):
			frappe.throw(
				"An agent with 'Can Create App' enabled must also have "
				"'Requires Approval' enabled."
			)

	def after_insert(self):
		AGENT_LOGGER.info(
			"AI Factory Agent created: %s (%s / %s) by %s",
			self.agent_code,
			self.agent_type,
			self.authority_level,
			frappe.session.user,
		)

	def on_update(self):
		if not self.has_value_changed("status"):
			return
		if self.status in ("Disabled", "Retired"):
			AGENT_LOGGER.info(
				"AI Factory Agent %s -> %s by %s", self.agent_code, self.status, frappe.session.user
			)
