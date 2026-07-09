# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.1.9 — run initial readiness checks and create the initial "General
Readiness" certification for every active default agent (spec section 11).
Runs after seed_default_agents (agents must already exist) and after the
skills/tools/kpi/specialization seeds (so the readiness checks have real
data to evaluate, not empty registries). Delegates to the idempotent
seed_default_agent_certifications(), so re-running this patch by hand or
via a future `bench migrate` never creates duplicate certification
records — it simply re-evaluates against current data."""

from ai_factory.ai_factory.certification import seed_default_agent_certifications


def execute():
	seed_default_agent_certifications()
