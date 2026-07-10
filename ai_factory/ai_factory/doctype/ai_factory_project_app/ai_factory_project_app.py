# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Project Lifecycle & Status (v15.3.1). Gives every registered project app
an explicit lifecycle — Planning/Active/Paused/Retired — instead of a plain
Active/Inactive toggle, and enforces which transitions are legal so a
project can't jump straight from Planning to Retired-then-Active or other
nonsensical states. Retired is a terminal state: a decommissioned project is
never silently reactivated by a status edit, since ai_factory.api.
get_available_apps excludes Retired projects from the Command Center's
project selector on that basis (see PROJECT_STATUS_TRANSITIONS)."""

import frappe
from frappe.model.document import Document
from frappe.utils import cint

# Maps each status to the set of statuses it may move to (including itself,
# so re-saving without changing status never trips the check). Keep this in
# one place — ai_factory.api.get_available_apps relies on "Retired" being
# the only status with no way out.
PROJECT_STATUS_TRANSITIONS = {
	"Planning": {"Planning", "Active", "Retired"},
	"Active": {"Active", "Paused", "Retired"},
	"Paused": {"Paused", "Active", "Retired"},
	"Retired": {"Retired"},
}


class AIFactoryProjectApp(Document):
	def validate(self):
		self.validate_status_transition()
		self.validate_runtime_overrides()

	def validate_runtime_overrides(self):
		"""15.3.3 — a negative override_command_timeout_seconds would reach
		subprocess.run(timeout=...) as-is (get_effective_settings only treats 0
		as "no override", see ai_factory.ai_factory.runtime) and fail every
		command for this project instantly, so reject it here instead."""
		if cint(self.override_command_timeout_seconds) < 0:
			frappe.throw("Override Command Timeout (seconds) cannot be negative.")

	def validate_status_transition(self):
		if self.is_new():
			return

		previous_status = frappe.db.get_value("AI Factory Project App", self.name, "status")
		if not previous_status or previous_status == self.status:
			return

		allowed = PROJECT_STATUS_TRANSITIONS.get(previous_status, set())
		if self.status not in allowed:
			frappe.throw(
				f"Cannot change Project App status from '{previous_status}' to '{self.status}'. "
				f"Allowed next status(es): {', '.join(sorted(allowed - {previous_status})) or 'none — this status is final'}."
			)
