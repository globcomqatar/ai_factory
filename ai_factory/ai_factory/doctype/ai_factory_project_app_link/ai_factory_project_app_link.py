# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Project Environment & App Mapping (v15.3.2). Lets an AI Factory Project
App registry record map to more than just its own app_name — e.g. a project
that spans a frontend app and a backend app, or that depends on another
installed app. Purely descriptive bookkeeping: this doctype never runs a
bench command and never changes ensure_project_app's behavior. See
ai_factory.ai_factory.runtime.resolve_project_environment for the read-only
helper that turns these rows (plus the parent Project App record) into a
concrete app/site mapping."""

import frappe
from frappe.model.document import Document

# Kept local rather than imported from ai_factory.ai_factory.runtime — this
# doctype only needs the two names, not a dependency on the runtime module.
RESERVED_APP_NAMES = {"frappe", "erpnext"}


class AIFactoryProjectAppLink(Document):
	def validate(self):
		self.validate_project_app()
		self.validate_app_name()
		self.validate_not_self_link()
		self.validate_not_reserved_app()
		self.validate_unique_link()

	def validate_project_app(self):
		if not self.project_app:
			frappe.throw("Project App is required.")

	def validate_app_name(self):
		app_name = (self.app_name or "").strip()
		if not app_name:
			frappe.throw("App Name is required.")
		self.app_name = app_name

	def validate_not_self_link(self):
		if self.project_app and self.app_name == self.project_app:
			frappe.throw("App Name cannot be the same as Project App — it is already the project's own app.")

	def validate_not_reserved_app(self):
		if self.app_name in RESERVED_APP_NAMES:
			frappe.throw(f"'{self.app_name}' is a reserved app name and cannot be linked to a project.")

	def validate_unique_link(self):
		duplicate = frappe.db.exists(
			"AI Factory Project App Link",
			{
				"project_app": self.project_app,
				"app_name": self.app_name,
				"name": ["!=", self.name],
			},
		)
		if duplicate:
			frappe.throw(f"'{self.app_name}' is already linked to project '{self.project_app}'.")
