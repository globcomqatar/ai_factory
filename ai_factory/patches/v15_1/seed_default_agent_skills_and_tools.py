# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.1.5 — assign the default skills/tools to the default agents (spec
section 10). Runs after seed_default_agents (agents must already exist),
seed_default_skills, and seed_default_tools (both must already exist).
Delegates to the idempotent seed_default_agent_skills()/
seed_default_agent_tools(), so re-running this patch by hand or via a
future `bench migrate` never creates duplicate assignments."""

from ai_factory.ai_factory.skills import seed_default_agent_skills, seed_default_agent_tools


def execute():
	seed_default_agent_skills()
	seed_default_agent_tools()
