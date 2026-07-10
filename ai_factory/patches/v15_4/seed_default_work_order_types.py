# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.4.1 — seed the default AI Factory Work Order Type records. Runs
after doctype sync (so the AI Factory Work Order Type table already
exists). Delegates to the idempotent seed_default_work_order_types(), so
re-running this patch by hand or via a future `bench migrate` never creates
duplicates."""

from ai_factory.ai_factory.work_order import seed_default_work_order_types


def execute():
	seed_default_work_order_types()
