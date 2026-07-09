# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.1.6 — create the initial All Time KPI record for every active default
agent (spec section 11). Runs after seed_default_agents (agents must already
exist). Delegates to the idempotent seed_default_agent_kpis(), so re-running
this patch by hand or via a future `bench migrate` never creates duplicate
KPI records."""

from ai_factory.ai_factory.kpi import seed_default_agent_kpis


def execute():
	seed_default_agent_kpis()
