# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Workspace Synchronization for New Features (Roadmap Build 15.4.9).

One row per Workspace item a CTO Plan expects a Builder to add — the
structured "Workspace Update section" required whenever a build's
build_impact_type is DocType/Report/Page/Dashboard/Settings (see
ai_factory.ai_factory.cto_planning). Deliberately its own standalone
doctype with a Link back to AI Factory CTO Plan (this app's established
child-record convention — see e.g. AI Execution Step/AI Runtime Audit Log —
rather than a native Frappe child table), so it can be queried,
listed, and updated independently as the pipeline actually applies and
validates each item.

status is advanced by the pipeline, not by hand: Planned (set at plan
generation) -> Applied (workspace_sync.sync_workspace_for_app added the
corresponding link) -> Validated (workspace_sync.validate_workspace_sync
confirmed it's really there) or Failed (validation could not confirm it).
"""

from frappe.model.document import Document


class AIFactoryCTOPlanWorkspaceItem(Document):
	pass
