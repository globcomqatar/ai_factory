# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.3.1 — Project Lifecycle & Status. The registry's Status field grows
from a plain Active/Inactive toggle to a full Planning/Active/Paused/Retired
lifecycle (see ai_factory.ai_factory.doctype.ai_factory_project_app). Existing
rows can still carry the old "Inactive" value once the Select's options
change underneath them, so remap it to its closest lifecycle equivalent —
Paused, not Retired, since "Inactive" only ever meant "temporarily excluded
from runtime," never "permanently decommissioned." Safe to re-run: a no-op
once no row is still "Inactive"."""

import frappe


def execute():
	if not frappe.db.exists("DocType", "AI Factory Project App"):
		return

	frappe.db.set_value("AI Factory Project App", {"status": "Inactive"}, "status", "Paused")
	frappe.db.commit()
