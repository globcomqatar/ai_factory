# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.4.9 — Workspace Synchronization for New Features (Requirement 12):
append WORKSPACE_COMPLETION_RULES onto the 3 builder agents' frappe_guidelines
(Frappe Backend Engineer, Frontend/UI Engineer, Report & Dashboard Engineer)
so the Definition of Done addendum added to role_profiles.py actually reaches
an agent seeded before this build, not just a freshly-seeded one. Delegates
to the idempotent, narrowly-scoped refresh_workspace_completion_guidelines()
— safe to re-run, and never touches a frappe_guidelines value a System
Manager has genuinely customized."""

from ai_factory.ai_factory.role_profiles import refresh_workspace_completion_guidelines


def execute():
	refresh_workspace_completion_guidelines()
