# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""v15.5.6 — insert the 5 Phase 2.5 stabilization/certification builds
(15.5.6-15.5.10) between the already-Completed 15.5.5 and the Pending
15.6.0, and correct current_version, which was a static seed value that
was never wired to update as builds completed.

Deliberately does NOT call initialize_factory_roadmap(force=True): that
would refresh descriptive fields on every existing phase/build back to
the seed source, a far wider blast radius than this build needs and a
risk to any already-Completed build's fields. Instead:

1. initialize_factory_roadmap(force=False) creates the 5 new builds
   (they don't exist yet, so this is a pure addition — every other
   already-existing phase/build is left completely untouched).
2. A narrow, explicit set of field updates renumbers the sequence of the
   22 builds from 15.6.0 onward (+5, to make room for the 5 new builds)
   and updates build_15_6_0's dependency_versions from 15.5.5 to 15.5.10
   — the only two fields that actually need to change on pre-existing
   records to keep roadmap ordering correct. No build's status,
   started_at/completed_at, or descriptive content is touched.
3. refresh_roadmap_progress recomputes the rollups, including
   current_version, from the (unchanged) build statuses."""

import frappe

from ai_factory.ai_factory.roadmap import MASTER_ROADMAP_CODE, initialize_factory_roadmap, refresh_roadmap_progress

# build_code -> new sequence, shifted +5 from the original 34-55 range to
# make room for the 5 new builds (34-38) inserted into Phase 2.5.
_SEQUENCE_SHIFT = {
	"build_15_6_0": 39,
	"build_15_6_1": 40,
	"build_15_6_2": 41,
	"build_15_6_3": 42,
	"build_15_6_4": 43,
	"build_15_6_5": 44,
	"build_15_7_0": 45,
	"build_15_7_1": 46,
	"build_15_7_2": 47,
	"build_15_7_3": 48,
	"build_15_7_4": 49,
	"build_15_8_0": 50,
	"build_15_8_1": 51,
	"build_15_8_2": 52,
	"build_15_8_3": 53,
	"build_15_8_4": 54,
	"build_15_9_0": 55,
	"build_15_9_1": 56,
	"build_15_9_2": 57,
	"build_15_9_3": 58,
	"build_15_9_4": 59,
	"build_15_9_5": 60,
}


def execute():
	initialize_factory_roadmap(force=False)

	for build_code, sequence in _SEQUENCE_SHIFT.items():
		if frappe.db.exists("AI Factory Roadmap Build", build_code):
			frappe.db.set_value("AI Factory Roadmap Build", build_code, "sequence", sequence, update_modified=False)

	if frappe.db.exists("AI Factory Roadmap Build", "build_15_6_0"):
		frappe.db.set_value(
			"AI Factory Roadmap Build", "build_15_6_0", "dependency_versions", "15.5.10", update_modified=False
		)

	phase_2_5_name = frappe.db.get_value("AI Factory Roadmap Phase", {"phase_code": "phase_2_5", "is_active": 1}, "name")
	if phase_2_5_name:
		# Phase 2.5 was previously marked Completed (all of 15.5.0-15.5.5 done);
		# it now has 5 new Pending builds inside it too. _maybe_complete_phase
		# only ever moves a phase forward to Completed, never back — so without
		# this, refresh_roadmap_progress's active_phase calculation (which
		# skips any phase not in Running/Pending/Blocked) would skip straight
		# past Phase 2.5 to Phase 2.6, even though the real next build
		# (15.5.6) is still inside Phase 2.5.
		frappe.db.set_value(
			"AI Factory Roadmap Phase",
			phase_2_5_name,
			{"status": "Running", "end_version": "15.5.10"},
			update_modified=False,
		)

	frappe.db.commit()

	refresh_roadmap_progress(MASTER_ROADMAP_CODE)
