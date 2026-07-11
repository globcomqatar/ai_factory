# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Automated regression suite for Phase Certification (v15.5.10 / Phase 2.5
Operational Certification) — ai_factory.ai_factory.roadmap's
_compute_phase_certification_checklist/get_phase_certification_checklist/
certify_phase_completion.

Uses a throwaway Roadmap/Phase/Builds fixture rather than the real master
roadmap and phase_2_5 records, so this suite never depends on — or risks
corrupting — the site's actual roadmap tracking data."""

import frappe
from frappe.tests.utils import FrappeTestCase

from ai_factory.ai_factory.roadmap import certify_phase_completion, get_phase_certification_checklist


class PhaseCertificationTestCase(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self._original_user = frappe.session.user
		frappe.set_user("Administrator")

		suffix = frappe.generate_hash(length=8)
		self.roadmap_code = f"test_cert_roadmap_{suffix}"
		self.phase_code = f"test_cert_phase_{suffix}"

		frappe.get_doc(
			{
				"doctype": "AI Factory Roadmap",
				"roadmap_name": "Certification Test Roadmap",
				"roadmap_code": self.roadmap_code,
				"roadmap_type": "Factory Development",
				"status": "Active",
				"automation_mode": "Manual",
				"start_version": "1.0.0",
				"target_version": "1.0.3",
				"is_active": 1,
			}
		).insert(ignore_permissions=True)

		self.phase = frappe.get_doc(
			{
				"doctype": "AI Factory Roadmap Phase",
				"roadmap": self.roadmap_code,
				"phase_code": self.phase_code,
				"phase_title": "Certification Test Phase",
				"status": "Running",
				"sequence": 1,
				"is_active": 1,
			}
		).insert(ignore_permissions=True)

		self.completed_build = self._make_build("1.0.0", "build_test_completed", "Completed")
		self.pending_build = self._make_build("1.0.1", "build_test_pending", "Pending")
		self.certifying_build = self._make_build("1.0.2", "build_test_certifying", "Running")

	def tearDown(self):
		frappe.delete_doc("AI Factory Roadmap Build", self.completed_build, force=True, ignore_permissions=True)
		frappe.delete_doc("AI Factory Roadmap Build", self.pending_build, force=True, ignore_permissions=True)
		frappe.delete_doc("AI Factory Roadmap Build", self.certifying_build, force=True, ignore_permissions=True)
		frappe.delete_doc("AI Factory Roadmap Phase", self.phase.name, force=True, ignore_permissions=True)
		frappe.delete_doc("AI Factory Roadmap", self.roadmap_code, force=True, ignore_permissions=True)
		frappe.db.commit()
		frappe.set_user(self._original_user)
		super().tearDown()

	def _make_build(self, build_version, build_code, status):
		doc = frappe.get_doc(
			{
				"doctype": "AI Factory Roadmap Build",
				"roadmap": self.roadmap_code,
				"phase": self.phase.name,
				"build_version": build_version,
				"build_code": build_code,
				"build_title": f"Fixture build {build_version}",
				"status": status,
				"approval_policy": "Auto",
				"automation_mode": "Manual",
				"is_active": 1,
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	def test_checklist_excludes_certifying_build_and_flags_incomplete(self):
		result = get_phase_certification_checklist(self.phase_code, exclude_build_code="build_test_certifying")

		build_codes = [item["build_code"] for item in result["checklist"]]
		self.assertNotIn("build_test_certifying", build_codes)
		self.assertIn("build_test_completed", build_codes)
		self.assertIn("build_test_pending", build_codes)

		self.assertEqual(result["total_builds"], 2)
		self.assertEqual(result["completed_builds"], 1)
		self.assertFalse(result["all_complete"])

		by_code = {item["build_code"]: item for item in result["checklist"]}
		self.assertTrue(by_code["build_test_completed"]["ok"])
		self.assertFalse(by_code["build_test_pending"]["ok"])

	def test_certify_go_refused_when_a_build_is_incomplete(self):
		with self.assertRaises(frappe.ValidationError):
			certify_phase_completion(self.phase_code, "Go", exclude_build_code="build_test_certifying")

		self.phase.reload()
		self.assertEqual(self.phase.certification_status, "Not Certified")

	def test_certify_no_go_records_decision_and_audit_trail(self):
		result = certify_phase_completion(
			self.phase_code, "No-Go", exclude_build_code="build_test_certifying", notes="Pending build not done yet."
		)

		self.assertEqual(result["certification_status"], "No-Go")
		self.assertEqual(result["certified_by"], "Administrator")

		self.phase.reload()
		self.assertEqual(self.phase.certification_status, "No-Go")
		self.assertEqual(self.phase.certified_by, "Administrator")
		self.assertIsNotNone(self.phase.certified_at)
		self.assertIn("build_test_pending", self.phase.certification_checklist_snapshot)

		audit_entries = frappe.get_all(
			"AI Runtime Audit Log",
			filters={"event_type": "Phase Certification Recorded", "event_message": ["like", "%Certification Test Phase%"]},
		)
		self.assertTrue(audit_entries)

	def test_certify_go_succeeds_once_every_other_build_is_completed(self):
		frappe.db.set_value("AI Factory Roadmap Build", self.pending_build, "status", "Completed")

		result = certify_phase_completion(self.phase_code, "Go", exclude_build_code="build_test_certifying")

		self.assertEqual(result["certification_status"], "Go")
		self.phase.reload()
		self.assertEqual(self.phase.certification_status, "Go")

	def test_certify_rejects_invalid_decision(self):
		with self.assertRaises(frappe.ValidationError):
			certify_phase_completion(self.phase_code, "Maybe", exclude_build_code="build_test_certifying")
