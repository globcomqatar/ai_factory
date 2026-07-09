# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.1.8 — create the initial specialization records for default agents
(spec section 11). Runs after seed_default_agents (agents must already
exist). Delegates to the idempotent seed_default_agent_specializations(), so
re-running this patch by hand or via a future `bench migrate` never creates
duplicate specialization records."""

from ai_factory.ai_factory.specialization import seed_default_agent_specializations


def execute():
	seed_default_agent_specializations()
