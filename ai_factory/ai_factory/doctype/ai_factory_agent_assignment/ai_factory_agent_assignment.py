# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Assignment Foundation (v15.1.1 / Phase 2.1 extension) — data model
only. Assignment records are created/updated by
ai_factory.ai_factory.assignments (called from the runtime's execution-start
path) — this controller is a safety net for that path and for any direct
edit via the desk, not the primary way assignments get created.

15.1.6 adds one lifecycle hook: whenever assignment_status actually
transitions into Completed/Failed/Skipped, on_update triggers a lightweight,
single-agent KPI recalculation (ai_factory.ai_factory.kpi.
update_agent_kpi_from_assignment) so AI Factory Agent KPI stays current
without the runtime pipeline itself having to know KPIs exist.

15.1.8 adds a second, independent hook on the same transition: a Successful/
Failed Assignment learning event (ai_factory.ai_factory.specialization.
create_learning_event) for whichever specialization category the agent's
role/type maps to (see infer_specialization_category) — Skipped is
deliberately not a learning signal, since it's neither a success nor a
failure. Own try/except from the KPI hook, so a problem in either one can
never block or affect the other.

15.4.2 (Work Order Assignment) adds an optional work_order back-link —
reusing this same doctype for a Work Order's assignments rather than a
second, duplicate one — plus validate_work_order_matches_execution as the
same kind of safety net validate_agent_is_active already is for direct
desk edits."""

import frappe
from frappe.model.document import Document
from frappe.utils import cint

TERMINAL_ASSIGNMENT_STATUSES = ("Completed", "Failed", "Skipped")


class AIFactoryAgentAssignment(Document):
	def validate(self):
		self.validate_agent_is_active()
		self.validate_work_order_matches_execution()

	def validate_agent_is_active(self):
		if not self.agent:
			return

		agent = frappe.db.get_value("AI Factory Agent", self.agent, ["status", "is_active"], as_dict=True)
		if not agent:
			frappe.throw(f"Agent '{self.agent}' does not exist.")

		if agent.status in ("Disabled", "Retired") or not cint(agent.is_active):
			frappe.throw(
				f"'{self.agent}' is Disabled, Retired, or inactive and cannot be assigned to an execution."
			)

	def validate_work_order_matches_execution(self):
		"""15.4.2: when this assignment is linked to a Work Order, that Work
		Order's own ai_command must be the assignment's execution_id — auto-fills
		execution_id from the Work Order when left blank (the common case for a
		Work Order-first assignment created directly via the desk), and blocks a
		mismatched pairing rather than silently recording it against the wrong
		execution."""
		if not self.work_order:
			return

		work_order_execution = frappe.db.get_value("AI Factory Work Order", self.work_order, "ai_command")
		if work_order_execution is None:
			frappe.throw(f"Work Order '{self.work_order}' does not exist.")

		if not self.execution_id:
			self.execution_id = work_order_execution
		elif self.execution_id != work_order_execution:
			frappe.throw(
				f"Work Order '{self.work_order}' belongs to execution '{work_order_execution}', "
				f"not '{self.execution_id}'."
			)

	def on_update(self):
		if not self.has_value_changed("assignment_status"):
			return
		if self.assignment_status not in TERMINAL_ASSIGNMENT_STATUSES:
			return
		self._trigger_kpi_recalculation()
		self._trigger_learning_event()

	def _trigger_kpi_recalculation(self):
		"""Best-effort — a KPI recalculation problem must never block or
		re-fail the assignment update it's reacting to. Lazy import to keep
		this controller's module-load path independent of
		ai_factory.ai_factory.kpi (which itself imports ai_factory.ai_factory
		.agents, not this controller — no cycle either way, but this matches
		the lazy-import convention already used elsewhere in this app for
		cross-module calls triggered from a lifecycle hook)."""
		try:
			from ai_factory.ai_factory.kpi import update_agent_kpi_from_assignment

			update_agent_kpi_from_assignment(self.name)
		except Exception:
			frappe.log_error(title="AI Factory KPI Recalculation Failed", message=frappe.get_traceback()[:4000])

	def _trigger_learning_event(self):
		"""15.1.8: best-effort Successful/Failed Assignment learning event —
		Skipped is not a learning signal either way. Never blocks or
		re-fails the assignment update it's reacting to; silently does
		nothing if this agent_code has no confident default specialization
		category to attribute the event to (see infer_specialization_category)."""
		if self.assignment_status not in ("Completed", "Failed"):
			return
		try:
			from ai_factory.ai_factory.specialization import create_learning_event, infer_specialization_category

			category = infer_specialization_category(self.agent_code)
			if not category:
				return

			create_learning_event(
				agent_code=self.agent_code,
				learning_type="Successful Assignment" if self.assignment_status == "Completed" else "Failed Assignment",
				specialization_category=category,
				summary=f"{self.role_in_execution or 'Assignment'} {self.assignment_status.lower()} for execution {self.execution_id}",
				project_app=self.project_app,
				execution_id=self.execution_id,
				evidence_reference=self.name,
				is_positive=(self.assignment_status == "Completed"),
			)
		except Exception:
			frappe.log_error(title="AI Factory Learning Event Failed", message=frappe.get_traceback()[:4000])
