# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.1.11 — bug-fix release: refresh certification/readiness data so the
Dashboard's Agent Certification & Readiness numbers reflect the corrected
counting logic (spec section 6/8). The 15.1.9 seed_default_agent_certifications
patch already ran on any bench that migrated through 15.1.9/15.1.10 and
won't fire again on its own just because its underlying function changed —
this patch explicitly forces one more pass: dedupes any stray duplicate
active certifications (a no-op in the normal case — certify_agent's own
upsert already prevents this) and re-certifies every active agent from
current data. Delegates to the idempotent recalculate_all_agent_readiness(),
so re-running this patch by hand or via a future `bench migrate` never
creates a duplicate and never deletes anything."""

from ai_factory.ai_factory.certification import recalculate_all_agent_readiness


def execute():
	recalculate_all_agent_readiness()
