# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.1.2 — seed the default AI Factory Prompt Templates. Runs after
doctype sync (so both AI Factory Agent and AI Factory Prompt Template tables
already exist) and after seed_default_agents (so each template's
target_agent is already there). Delegates to the idempotent
seed_default_prompt_templates(), so re-running this patch by hand or via a
future `bench migrate` never creates duplicates."""

from ai_factory.ai_factory.prompts import seed_default_prompt_templates


def execute():
	seed_default_prompt_templates()
