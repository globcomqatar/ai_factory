# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.1.5 — seed the default AI Factory Tool records. Runs after doctype
sync (so the AI Factory Tool table already exists). Delegates to the
idempotent seed_default_tools(), so re-running this patch by hand or via a
future `bench migrate` never creates duplicates."""

from ai_factory.ai_factory.skills import seed_default_tools


def execute():
	seed_default_tools()
