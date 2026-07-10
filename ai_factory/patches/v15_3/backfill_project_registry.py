# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.3.0 — Project Registry Foundation. Backfills an AI Factory Project
App registry record for every distinct AI Command.project_app value that
predates (or otherwise missed) ensure_project_app's own upsert — e.g. AI
Commands created before the registry doctype existed, or seeded directly
into the database. Only ever inserts new registry rows and never touches
AI Command itself, so re-running this patch by hand is a no-op once every
project_app value already has a matching record."""

import os

import frappe

from ai_factory.ai_factory.runtime import get_settings


def execute():
	if not frappe.db.exists("DocType", "AI Factory Project App"):
		return

	settings = get_settings()
	apps_path = os.path.realpath(settings.apps_path)

	project_apps = frappe.get_all("AI Command", pluck="project_app", distinct=True)

	for app_name in project_apps:
		app_name = (app_name or "").strip()
		if not app_name or frappe.db.exists("AI Factory Project App", app_name):
			continue

		app_path = os.path.join(apps_path, app_name)
		exists_on_disk = os.path.isdir(app_path)

		doc = frappe.new_doc("AI Factory Project App")
		doc.app_name = app_name
		doc.app_path = app_path if exists_on_disk else ""
		doc.runtime_enabled = 1 if exists_on_disk else 0
		doc.created_by_ai_factory = 0
		doc.insert(ignore_permissions=True)

	frappe.db.commit()
