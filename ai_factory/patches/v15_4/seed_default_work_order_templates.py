# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.4.1 — seed the default AI Factory Work Order Template records. Runs
after doctype sync and after seed_default_work_order_types (so each
template's work_order_type already exists). Delegates to the idempotent
seed_default_work_order_templates(), so re-running this patch by hand or
via a future `bench migrate` never creates duplicates."""

from ai_factory.ai_factory.work_order import seed_default_work_order_templates


def execute():
	seed_default_work_order_templates()
