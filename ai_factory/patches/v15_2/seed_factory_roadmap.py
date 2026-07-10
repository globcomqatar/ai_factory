# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.2.0 — seed the master AI Factory Roadmap (phases + builds). Runs
after doctype sync so the AI Factory Roadmap/Phase/Build tables already
exist, and after the v15_1 agent-seeding patches so primary_agent Link
values resolve. Delegates to the idempotent initialize_factory_roadmap()
so re-running this patch by hand (or a future `bench migrate` re-run)
never creates duplicates."""

from ai_factory.ai_factory.roadmap import initialize_factory_roadmap


def execute():
	initialize_factory_roadmap(force=False)
