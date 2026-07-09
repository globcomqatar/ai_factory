# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.1.0 — seed the default AI Factory Agent org chart. Runs after
doctype sync so the AI Factory Agent table already exists. Delegates to the
idempotent seed_default_agents() so re-running this patch by hand (or a
future `bench migrate` re-run) never creates duplicates."""

from ai_factory.ai_factory.agents import seed_default_agents


def execute():
	seed_default_agents()
