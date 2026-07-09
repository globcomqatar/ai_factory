# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.1.5 — seed the default AI Factory Skill records. Runs after doctype
sync (so the AI Factory Skill table already exists). Delegates to the
idempotent seed_default_skills(), so re-running this patch by hand or via a
future `bench migrate` never creates duplicates."""

from ai_factory.ai_factory.skills import seed_default_skills


def execute():
	seed_default_skills()
