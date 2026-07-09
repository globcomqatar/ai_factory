# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.1.10 — populate the default agents' professional identity fields
(description, responsibilities, system_prompt, frappe/erpnext/erpcloud
guidelines, blocked_tools, allowed_tools, job_title) — spec section 2.
Runs after seed_default_agents (agents must already exist). Delegates to
the idempotent apply_default_agent_role_profiles(force=False), so
re-running this patch by hand or via a future `bench migrate` never
overwrites anything a System Manager has since customized."""

from ai_factory.ai_factory.role_profiles import apply_default_agent_role_profiles


def execute():
	apply_default_agent_role_profiles(force=False)
