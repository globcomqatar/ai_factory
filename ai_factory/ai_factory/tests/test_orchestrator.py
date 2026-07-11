# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Automated regression suite for the Phase 2.5 Orchestrator/Build Controller
pipeline (v15.5.8 / Orchestrator Automated Test Foundation) — covers agent
routing (15.5.1), sequential execution (15.5.2), parallel execution (15.5.3),
and retry & recovery (15.5.4) against known-good fixtures created here.
Nothing in this module invokes Claude Code or any external process; every
function under test is the pure/DB-only decision-and-mutation logic in
ai_factory.ai_factory.orchestrator itself.

ai_factory.ai_factory.work_order's own helpers (mark_work_order_*,
create_work_order, retry_work_order, ...) call frappe.db.commit() internally
(see that module's docstring) — a raw COMMIT ends whatever outer transaction
FrappeTestCase may have been relying on for rollback-based isolation, so this
suite cannot assume its fixtures disappear automatically. Every test class
below explicitly deletes what it created in tearDown instead, regardless of
whether anything it called ever actually committed.

Agent routing tests mock ai_factory.ai_factory.orchestrator's own
get_agent_by_code/get_agents_by_type/get_agent_current_load/
select_claude_code_agent_code references directly (patch.object against the
orchestrator module, not their origin modules — orchestrator already holds
its own bound reference from its top-of-file imports) rather than depending
on whatever AI Factory Agent records happen to already be seeded on the site
this runs against — the routing decision logic is what's under test here,
not the org-chart seed data."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from ai_factory.ai_factory import orchestrator
from ai_factory.ai_factory.work_order import (
	mark_work_order_completed,
	mark_work_order_failed,
	mark_work_order_ready,
	mark_work_order_running,
	retry_work_order,
	seed_default_work_order_types,
)


def _make_ai_command(title):
	doc = frappe.get_doc(
		{
			"doctype": "AI Command",
			"command_title": title,
			"command_message": "Fixture command created by the orchestrator automated test suite.",
			"project_app": "ai_factory",
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def _make_work_order(ai_command, title, sequence=0, status="Draft", work_order_type=None):
	"""Insert a Work Order as Draft (the only legal starting status — see
	AIFactoryWorkOrder.validate_status_transition) and, when status isn't
	Draft, jump it straight there with a raw frappe.db.set_value — a
	known-good fixture for the pure decision functions (decide_next_action,
	decide_parallel_work_order_actions) without walking every real lifecycle
	transition or triggering the side effects (audit log entries, Work Order
	Completed auto-advance) those transitions carry. Tests that specifically
	exercise those side effects call the real mark_work_order_* helpers
	themselves instead of relying on this shortcut."""
	doc = frappe.get_doc(
		{
			"doctype": "AI Factory Work Order",
			"ai_command": ai_command,
			"work_order_title": title,
			"sequence": sequence,
			"work_order_type": work_order_type,
			"status": "Draft",
			"is_active": 1,
		}
	)
	doc.insert(ignore_permissions=True)

	if status != "Draft":
		frappe.db.set_value("AI Factory Work Order", doc.name, "status", status)

	return doc.name


class OrchestratorTestCase(FrappeTestCase):
	"""Shared fixture management for every test class below: one AI Command
	per test (self.ai_command), plus whatever Work Orders/Agent Assignments/
	Agents each test adds under it — all deleted in tearDown."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# Idempotent (ai_factory.ai_factory.work_order.seed_default_work_order_types
		# never touches a type_code that already exists) — guarantees the
		# "feature"/"review"/"deployment"/... Work Order Types routing tests
		# link against exist, regardless of this site's own migration history.
		seed_default_work_order_types()

	def setUp(self):
		super().setUp()
		self._original_user = frappe.session.user
		frappe.set_user("Administrator")
		self._extra_agents = []
		self.ai_command = _make_ai_command(f"{self._testMethodName} fixture")

	def tearDown(self):
		for assignment in frappe.get_all(
			"AI Factory Agent Assignment", filters={"execution_id": self.ai_command}, pluck="name"
		):
			frappe.delete_doc("AI Factory Agent Assignment", assignment, force=True, ignore_permissions=True)
		for work_order in frappe.get_all(
			"AI Factory Work Order", filters={"ai_command": self.ai_command}, pluck="name"
		):
			frappe.delete_doc("AI Factory Work Order", work_order, force=True, ignore_permissions=True)
		frappe.delete_doc("AI Command", self.ai_command, force=True, ignore_permissions=True)
		for agent_code in self._extra_agents:
			frappe.delete_doc("AI Factory Agent", agent_code, force=True, ignore_permissions=True)
		frappe.db.commit()
		frappe.set_user(self._original_user)
		super().tearDown()

	def make_work_order(self, title, sequence=0, status="Draft", work_order_type=None):
		return _make_work_order(self.ai_command, title, sequence=sequence, status=status, work_order_type=work_order_type)

	def make_test_agent(self, agent_type="Engineering", division="Engineering Division", authority_level="Level 3 - Code Changes"):
		"""A throwaway, uniquely-coded AI Factory Agent for tests that need a
		real assignment record (e.g. get_agent_current_load) rather than a
		mocked candidate list. Tracked for deletion in tearDown."""
		agent_code = f"test_orchestrator_agent_{frappe.generate_hash(length=8)}"
		frappe.get_doc(
			{
				"doctype": "AI Factory Agent",
				"agent_name": "Orchestrator Test Agent",
				"agent_code": agent_code,
				"agent_type": agent_type,
				"division": division,
				"authority_level": authority_level,
				"status": "Active",
				"is_active": 1,
			}
		).insert(ignore_permissions=True)
		self._extra_agents.append(agent_code)
		return agent_code


# ---------------------------------------------------------------------------
# Agent Routing (v15.5.1)
# ---------------------------------------------------------------------------


class TestAgentRouting(OrchestratorTestCase):
	def test_agent_type_for_route_builder_uses_work_order_type(self):
		self.assertEqual(orchestrator._agent_type_for_route("feature", "Builder"), "Engineering")
		self.assertEqual(orchestrator._agent_type_for_route("review", "Builder"), "QA")
		self.assertEqual(orchestrator._agent_type_for_route("deployment", "Builder"), "Operations")
		self.assertIsNone(orchestrator._agent_type_for_route(None, "Builder"))
		self.assertIsNone(orchestrator._agent_type_for_route("not_a_real_type", "Builder"))

	def test_agent_type_for_route_non_builder_uses_fixed_role_map(self):
		self.assertEqual(orchestrator._agent_type_for_route("feature", "Reviewer"), "QA")
		self.assertEqual(orchestrator._agent_type_for_route("deployment", "Planner"), "Executive")
		self.assertEqual(orchestrator._agent_type_for_route(None, "Coordinator"), "PMO")

	def test_authority_level_rank_orders_known_levels_and_rejects_unknown(self):
		self.assertEqual(orchestrator._authority_level_rank("Level 1 - Read Only"), 0)
		self.assertLess(
			orchestrator._authority_level_rank("Level 2 - Plan Only"),
			orchestrator._authority_level_rank("Level 3 - Code Changes"),
		)
		self.assertEqual(orchestrator._authority_level_rank("Not A Real Level"), -1)
		self.assertEqual(orchestrator._authority_level_rank(None), -1)

	def test_pick_least_loaded_agent_breaks_ties_alphabetically(self):
		candidates = [
			{"agent_code": "agent_b", "agent_name": "Bravo"},
			{"agent_code": "agent_a", "agent_name": "Alpha"},
		]
		with patch.object(orchestrator, "get_agent_current_load", return_value=0):
			self.assertEqual(orchestrator._pick_least_loaded_agent(candidates), "agent_a")

	def test_pick_least_loaded_agent_prefers_lower_load_over_alphabetical(self):
		candidates = [
			{"agent_code": "agent_a", "agent_name": "Alpha"},
			{"agent_code": "agent_b", "agent_name": "Bravo"},
		]
		loads = {"agent_a": 3, "agent_b": 1}
		with patch.object(orchestrator, "get_agent_current_load", side_effect=lambda code: loads[code]):
			self.assertEqual(orchestrator._pick_least_loaded_agent(candidates), "agent_b")

	def test_pick_least_loaded_agent_empty_candidates(self):
		self.assertIsNone(orchestrator._pick_least_loaded_agent([]))

	def test_route_prefers_claude_code_agent_override_regardless_of_type(self):
		work_order_name = self.make_work_order("Any work", sequence=0)

		with patch.object(orchestrator, "get_agent_by_code", return_value={"agent_code": "claude_code_agent"}):
			agent_code = orchestrator.route_agent_for_work_order(work_order_name, "Builder")

		self.assertEqual(agent_code, "claude_code_agent")

	def test_route_frontend_keyword_specialization(self):
		work_order_name = self.make_work_order(
			"Refresh the client script UI", sequence=0, work_order_type="feature"
		)

		def fake_get_agent_by_code(code, only_active=True):
			return {"agent_code": code} if code == "frontend_ui_engineer" else None

		with patch.object(orchestrator, "get_agent_by_code", side_effect=fake_get_agent_by_code):
			result = orchestrator.get_routing_recommendation(work_order_name, "Builder")

		self.assertEqual(result["agent_code"], "frontend_ui_engineer")
		self.assertEqual(result["matched_agent_type"], "Engineering")
		self.assertFalse(result["used_fallback"])

	def test_route_picks_least_loaded_candidate_for_resolved_agent_type(self):
		work_order = frappe._dict({"work_order_title": "Review the release", "description": "", "work_order_type": "review"})
		candidates = [
			{"agent_code": "qa_one", "agent_name": "QA One", "division": "QA Division", "authority_level": "Level 4 - Test Execution"},
			{"agent_code": "qa_two", "agent_name": "QA Two", "division": "QA Division", "authority_level": "Level 4 - Test Execution"},
		]
		loads = {"qa_one": 2, "qa_two": 0}

		with (
			patch.object(orchestrator, "get_agent_by_code", return_value=None),
			patch.object(orchestrator, "get_agents_by_type", return_value=candidates),
			patch.object(orchestrator, "get_agent_current_load", side_effect=lambda code: loads.get(code, 0)),
		):
			agent_code, matched_type, used_fallback = orchestrator._route_agent_for_work_order(work_order, "Builder")

		self.assertEqual(agent_code, "qa_two")
		self.assertEqual(matched_type, "QA")
		self.assertFalse(used_fallback)

	def test_route_excludes_candidates_below_the_minimum_authority_level(self):
		work_order = frappe._dict({"work_order_title": "Ship it", "description": "", "work_order_type": "review"})
		candidates = [
			{
				"agent_code": "qa_junior",
				"agent_name": "QA Junior",
				"division": "QA Division",
				"authority_level": "Level 2 - Plan Only",
			},
			{
				"agent_code": "qa_senior",
				"agent_name": "QA Senior",
				"division": "QA Division",
				"authority_level": "Level 4 - Test Execution",
			},
		]

		with (
			patch.object(orchestrator, "get_agent_by_code", return_value=None),
			patch.object(orchestrator, "get_agents_by_type", return_value=candidates),
			patch.object(orchestrator, "get_agent_current_load", return_value=0),
		):
			agent_code, matched_type, used_fallback = orchestrator._route_agent_for_work_order(work_order, "Builder")

		self.assertEqual(agent_code, "qa_senior")
		self.assertEqual(matched_type, "QA")
		self.assertFalse(used_fallback)

	def test_route_falls_back_when_ambiguous(self):
		work_order_name = self.make_work_order("Untyped work", sequence=0)

		with (
			patch.object(orchestrator, "get_agent_by_code", return_value=None),
			patch.object(orchestrator, "select_claude_code_agent_code", return_value="frappe_backend_engineer") as fallback,
		):
			result = orchestrator.get_routing_recommendation(work_order_name, "Builder")

		fallback.assert_called_once()
		self.assertEqual(result["agent_code"], "frappe_backend_engineer")
		self.assertIsNone(result["matched_agent_type"])
		self.assertTrue(result["used_fallback"])

	def test_get_agent_current_load_blank_agent_code(self):
		self.assertEqual(orchestrator.get_agent_current_load(""), 0)
		self.assertEqual(orchestrator.get_agent_current_load(None), 0)

	def test_get_agent_current_load_counts_only_open_assignments(self):
		agent_code = self.make_test_agent()
		work_order_name = self.make_work_order("Load test work order")

		self.assertEqual(orchestrator.get_agent_current_load(agent_code), 0)

		frappe.get_doc(
			{
				"doctype": "AI Factory Agent Assignment",
				"execution_id": self.ai_command,
				"work_order": work_order_name,
				"agent": agent_code,
				"role_in_execution": "Builder",
				"assignment_status": "Working",
			}
		).insert(ignore_permissions=True)
		self.assertEqual(orchestrator.get_agent_current_load(agent_code), 1)

		# Post-Processing (background Knowledge-role bookkeeping) is never a
		# blocking assignment — see get_agent_current_load's own docstring —
		# so it must not add to the load count.
		frappe.get_doc(
			{
				"doctype": "AI Factory Agent Assignment",
				"execution_id": self.ai_command,
				"work_order": work_order_name,
				"agent": agent_code,
				"role_in_execution": "Knowledge",
				"assignment_status": "Post-Processing",
			}
		).insert(ignore_permissions=True)
		self.assertEqual(orchestrator.get_agent_current_load(agent_code), 1)


# ---------------------------------------------------------------------------
# Sequential Execution (v15.5.2)
# ---------------------------------------------------------------------------


class TestSequentialExecution(OrchestratorTestCase):
	def test_not_applicable_when_no_work_orders(self):
		decision = orchestrator.decide_next_action(self.ai_command)
		self.assertEqual(decision["action"], orchestrator.ACTION_NOT_APPLICABLE)
		self.assertIsNone(decision["work_order"])

	def test_wait_when_one_in_progress(self):
		self.make_work_order("Step 1", sequence=0, status="In Progress")
		decision = orchestrator.decide_next_action(self.ai_command)
		self.assertEqual(decision["action"], orchestrator.ACTION_WAIT)

	def test_all_completed(self):
		self.make_work_order("Step 1", sequence=0, status="Completed")
		self.make_work_order("Step 2", sequence=1, status="Completed")
		decision = orchestrator.decide_next_action(self.ai_command)
		self.assertEqual(decision["action"], orchestrator.ACTION_ALL_COMPLETED)

	def test_blocked_behind_incomplete_predecessor(self):
		wo1 = self.make_work_order("Step 1", sequence=0, status="Failed")
		wo2 = self.make_work_order("Step 2", sequence=1, status="Draft")

		decision = orchestrator.decide_next_action(self.ai_command)

		self.assertEqual(decision["action"], orchestrator.ACTION_BLOCKED)
		self.assertEqual(decision["work_order"], wo2)
		self.assertEqual(decision["blocking_work_order"], wo1)

	def test_promote_to_ready_for_draft_next_step(self):
		wo1 = self.make_work_order("Step 1", sequence=0, status="Draft")
		decision = orchestrator.decide_next_action(self.ai_command)
		self.assertEqual(decision["action"], orchestrator.ACTION_PROMOTE_TO_READY)
		self.assertEqual(decision["work_order"], wo1)

	def test_run_for_ready_next_step(self):
		wo1 = self.make_work_order("Step 1", sequence=0, status="Ready")
		decision = orchestrator.decide_next_action(self.ai_command)
		self.assertEqual(decision["action"], orchestrator.ACTION_RUN)
		self.assertEqual(decision["work_order"], wo1)

	def test_advance_work_order_chain_promotes_then_runs_in_one_call(self):
		wo1 = self.make_work_order("Step 1", sequence=0, status="Draft")

		decision = orchestrator.advance_work_order_chain(self.ai_command)

		self.assertEqual(decision["advanced"], [orchestrator.ACTION_PROMOTE_TO_READY, orchestrator.ACTION_RUN])
		self.assertEqual(frappe.db.get_value("AI Factory Work Order", wo1, "status"), "In Progress")

	def test_advance_sequential_execution_is_a_noop_when_blocked(self):
		self.make_work_order("Step 1", sequence=0, status="Failed")
		self.make_work_order("Step 2", sequence=1, status="Draft")

		decision = orchestrator.advance_sequential_execution(self.ai_command)

		self.assertEqual(decision["action"], orchestrator.ACTION_BLOCKED)
		self.assertEqual(decision["advanced"], [])

	def test_chain_runs_to_completion_unattended(self):
		"""Completing Work Order 1 automatically promotes+starts Work Order 2
		— the 15.5.2 acceptance criteria — via work_order.
		mark_work_order_completed's own best-effort auto-advance call into
		this module."""
		wo1 = self.make_work_order("Step 1", sequence=0, status="Draft")
		wo2 = self.make_work_order("Step 2", sequence=1, status="Draft")

		mark_work_order_ready(wo1)
		mark_work_order_running(wo1)
		mark_work_order_completed(wo1)

		self.assertEqual(frappe.db.get_value("AI Factory Work Order", wo2, "status"), "In Progress")

	def test_chain_stops_at_a_failed_step(self):
		wo1 = self.make_work_order("Step 1", sequence=0, status="Draft")
		wo2 = self.make_work_order("Step 2", sequence=1, status="Draft")

		mark_work_order_ready(wo1)
		mark_work_order_running(wo1)
		mark_work_order_failed(wo1, failure_reason="Simulated failure")

		decision = orchestrator.decide_next_action(self.ai_command)

		self.assertEqual(decision["action"], orchestrator.ACTION_BLOCKED)
		self.assertEqual(frappe.db.get_value("AI Factory Work Order", wo2, "status"), "Draft")

	def test_get_orchestration_decision_smoke(self):
		wo1 = self.make_work_order("Step 1", sequence=0, status="Draft")

		state = orchestrator.get_orchestration_decision(self.ai_command)

		self.assertTrue(state["coordination_applicable"])
		self.assertEqual(state["work_order_count"], 1)
		self.assertEqual(state["decision"]["action"], orchestrator.ACTION_PROMOTE_TO_READY)
		self.assertEqual(state["decision"]["work_order"], wo1)
		self.assertEqual(state["decision"]["assigned_agents"], [])


# ---------------------------------------------------------------------------
# Parallel Execution Foundation (v15.5.3)
# ---------------------------------------------------------------------------


class TestParallelExecution(OrchestratorTestCase):
	def setUp(self):
		super().setUp()
		self._original_allow_parallel = frappe.db.get_single_value("AI Factory Settings", "allow_parallel_work_orders")
		self._original_max_parallel = frappe.db.get_single_value("AI Factory Settings", "max_parallel_work_orders")

	def tearDown(self):
		frappe.db.set_single_value("AI Factory Settings", "allow_parallel_work_orders", self._original_allow_parallel)
		frappe.db.set_single_value("AI Factory Settings", "max_parallel_work_orders", self._original_max_parallel)
		frappe.db.commit()
		super().tearDown()

	def _enable_parallel(self, max_parallel_work_orders):
		frappe.db.set_single_value("AI Factory Settings", "allow_parallel_work_orders", 1)
		frappe.db.set_single_value("AI Factory Settings", "max_parallel_work_orders", max_parallel_work_orders)

	def test_disabled_delegates_verbatim_to_decide_next_action(self):
		frappe.db.set_single_value("AI Factory Settings", "allow_parallel_work_orders", 0)
		self.make_work_order("Step 1", sequence=0, status="Draft")

		plain = orchestrator.decide_next_action(self.ai_command)
		parallel = orchestrator.decide_parallel_work_order_actions(self.ai_command)

		self.assertEqual(parallel["action"], plain["action"])
		self.assertEqual(parallel["actions"], [{"work_order": plain["work_order"], "action": plain["action"]}])
		self.assertFalse(parallel["parallel_enabled"])

	def test_same_sequence_work_orders_promote_together(self):
		self._enable_parallel(2)
		wo1 = self.make_work_order("Branch A", sequence=0, status="Draft")
		wo2 = self.make_work_order("Branch B", sequence=0, status="Draft")

		decision = orchestrator.decide_parallel_work_order_actions(self.ai_command)

		promoted = {a["work_order"] for a in decision["actions"] if a["action"] == orchestrator.ACTION_PROMOTE_TO_READY}
		self.assertEqual(promoted, {wo1, wo2})

	def test_run_is_capped_at_max_parallel_slots(self):
		self._enable_parallel(1)
		self.make_work_order("Branch A", sequence=0, status="Ready")
		self.make_work_order("Branch B", sequence=0, status="Ready")

		decision = orchestrator.decide_parallel_work_order_actions(self.ai_command)

		run_actions = [a for a in decision["actions"] if a["action"] == orchestrator.ACTION_RUN]
		self.assertEqual(len(run_actions), 1)
		self.assertIn("waiting for one to free up", decision["reason"])

	def test_lower_sequence_incomplete_blocks_later_wave(self):
		self._enable_parallel(2)
		self.make_work_order("Step 1", sequence=0, status="Failed")
		self.make_work_order("Step 2a", sequence=1, status="Draft")
		self.make_work_order("Step 2b", sequence=1, status="Draft")

		decision = orchestrator.decide_parallel_work_order_actions(self.ai_command)

		self.assertEqual(decision["action"], orchestrator.ACTION_BLOCKED)
		self.assertEqual(decision["actions"], [])

	def test_advance_parallel_work_orders_starts_up_to_the_cap(self):
		self._enable_parallel(2)
		wo1 = self.make_work_order("Branch A", sequence=0, status="Draft")
		wo2 = self.make_work_order("Branch B", sequence=0, status="Draft")

		orchestrator.advance_parallel_work_orders(self.ai_command)

		self.assertEqual(frappe.db.get_value("AI Factory Work Order", wo1, "status"), "In Progress")
		self.assertEqual(frappe.db.get_value("AI Factory Work Order", wo2, "status"), "In Progress")

	def test_concurrency_lock_disabled_always_allows(self):
		frappe.db.set_single_value("AI Factory Settings", "allow_parallel_work_orders", 0)
		allowed, message = orchestrator.check_work_order_concurrency_lock(self.ai_command)
		self.assertTrue(allowed)
		self.assertIsNone(message)

	def test_concurrency_lock_blocks_over_the_cap(self):
		self._enable_parallel(1)
		self.make_work_order("Running step", sequence=0, status="In Progress")
		wo2 = self.make_work_order("Second step", sequence=0, status="Ready")

		allowed, message = orchestrator.check_work_order_concurrency_lock(self.ai_command, exclude_work_order=wo2)

		self.assertFalse(allowed)
		self.assertIn("Maximum parallel Work Orders", message)

	def test_mark_work_order_running_enforces_the_cap(self):
		self._enable_parallel(1)
		self.make_work_order("Running step", sequence=0, status="In Progress")
		wo2 = self.make_work_order("Second step", sequence=0, status="Ready")

		with self.assertRaises(frappe.ValidationError):
			mark_work_order_running(wo2)

	def test_advance_work_order_orchestration_dispatches_by_setting(self):
		frappe.db.set_single_value("AI Factory Settings", "allow_parallel_work_orders", 0)
		with (
			patch.object(orchestrator, "advance_work_order_chain") as sequential,
			patch.object(orchestrator, "advance_parallel_work_orders") as parallel,
		):
			orchestrator.advance_work_order_orchestration(self.ai_command)
			sequential.assert_called_once_with(self.ai_command)
			parallel.assert_not_called()

		frappe.db.set_single_value("AI Factory Settings", "allow_parallel_work_orders", 1)
		with (
			patch.object(orchestrator, "advance_work_order_chain") as sequential,
			patch.object(orchestrator, "advance_parallel_work_orders") as parallel,
		):
			orchestrator.advance_work_order_orchestration(self.ai_command)
			parallel.assert_called_once_with(self.ai_command)
			sequential.assert_not_called()


# ---------------------------------------------------------------------------
# Retry & Recovery (v15.5.4)
# ---------------------------------------------------------------------------


class TestRetryAndRecovery(OrchestratorTestCase):
	def setUp(self):
		super().setUp()
		self._original_allow_retry = frappe.db.get_single_value("AI Factory Settings", "allow_retry_failed_step")
		frappe.db.set_single_value("AI Factory Settings", "allow_retry_failed_step", 1)

	def tearDown(self):
		frappe.db.set_single_value("AI Factory Settings", "allow_retry_failed_step", self._original_allow_retry)
		frappe.db.commit()
		super().tearDown()

	def test_get_failed_work_orders_returns_only_failed_in_sequence_order(self):
		self.make_work_order("Step 1", sequence=0, status="Completed")
		wo2 = self.make_work_order("Step 2", sequence=1, status="Failed")
		self.make_work_order("Step 3", sequence=2, status="Draft")

		self.assertEqual(orchestrator.get_failed_work_orders(self.ai_command), [wo2])

	def test_retry_work_order_moves_failed_back_to_ready(self):
		wo1 = self.make_work_order("Step 1", sequence=0, status="Failed")

		result = retry_work_order(wo1)

		self.assertEqual(result["status"], "Ready")
		self.assertEqual(result["retry_count"], 1)

	def test_retry_work_order_rejects_non_failed_status(self):
		wo1 = self.make_work_order("Step 1", sequence=0, status="Draft")

		with self.assertRaises(frappe.ValidationError):
			retry_work_order(wo1)

	def test_resume_orchestrated_execution_retries_and_advances(self):
		wo1 = self.make_work_order("Step 1", sequence=0, status="Draft")
		wo2 = self.make_work_order("Step 2", sequence=1, status="Draft")

		mark_work_order_ready(wo1)
		mark_work_order_running(wo1)
		mark_work_order_failed(wo1, failure_reason="Simulated failure")

		decision = orchestrator.resume_orchestrated_execution(self.ai_command)

		self.assertEqual(decision["retried"], [wo1])
		wo1_fields = frappe.db.get_value(
			"AI Factory Work Order", wo1, ["status", "failure_reason", "retry_count"], as_dict=True
		)
		self.assertEqual(wo1_fields.status, "In Progress")
		self.assertEqual(wo1_fields.failure_reason, "")
		self.assertEqual(wo1_fields.retry_count, 1)
		self.assertEqual(frappe.db.get_value("AI Factory Work Order", wo2, "status"), "Draft")

	def test_resume_does_not_rerun_a_completed_predecessor(self):
		"""Resuming a chain retries only the Failed Work Order, never
		anything already Completed before it — 'resume from the failed Work
		Order, not from the beginning' (15.5.4 acceptance criteria)."""
		wo1 = self.make_work_order("Step 1", sequence=0, status="Completed")
		wo2 = self.make_work_order("Step 2", sequence=1, status="Failed")
		wo3 = self.make_work_order("Step 3", sequence=2, status="Draft")

		decision = orchestrator.resume_orchestrated_execution(self.ai_command)

		self.assertEqual(decision["retried"], [wo2])
		self.assertEqual(frappe.db.get_value("AI Factory Work Order", wo1, "status"), "Completed")
		self.assertEqual(frappe.db.get_value("AI Factory Work Order", wo2, "status"), "In Progress")
		self.assertEqual(frappe.db.get_value("AI Factory Work Order", wo3, "status"), "Draft")

	def test_resume_blocked_when_retry_disabled(self):
		frappe.db.set_single_value("AI Factory Settings", "allow_retry_failed_step", 0)
		wo1 = self.make_work_order("Step 1", sequence=0, status="Failed")

		with self.assertRaises(frappe.ValidationError):
			orchestrator.resume_orchestrated_execution(self.ai_command)

		self.assertEqual(frappe.db.get_value("AI Factory Work Order", wo1, "status"), "Failed")

	def test_resume_throws_when_nothing_to_retry(self):
		self.make_work_order("Step 1", sequence=0, status="Draft")

		with self.assertRaises(frappe.ValidationError):
			orchestrator.resume_orchestrated_execution(self.ai_command)
