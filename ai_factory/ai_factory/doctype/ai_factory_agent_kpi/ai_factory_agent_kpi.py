# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Performance & KPIs (v15.1.6) — data model only. Records are created
and kept up to date by ai_factory.ai_factory.kpi (calculate_agent_kpis /
calculate_all_agent_kpis / update_agent_kpi_from_assignment) — this
controller is a safety net for that path and for any direct edit via the
desk, not the primary way KPI records get written.

performance_grade is always derived here from reliability_score (see
compute_performance_grade) — never something a caller or a desk user is
expected to set directly, per spec ("Performance grade should be
calculated, not manually required")."""

import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt

from ai_factory.ai_factory.kpi import PERCENT_FIELDS, compute_performance_grade


class AIFactoryAgentKPI(Document):
	def validate(self):
		self.validate_agent()
		self.validate_kpi_period()
		self.validate_no_duplicate_current()
		self.clamp_percent_fields()
		self.calculate_grade()

	def validate_agent(self):
		if not self.agent:
			frappe.throw("Agent is required.")

	def validate_kpi_period(self):
		if not self.kpi_period:
			frappe.throw("KPI Period is required.")

	def validate_no_duplicate_current(self):
		"""Only one is_current=1 KPI record may exist for the same
		(agent, kpi_period, period_start, period_end) window — recalculating
		that same window should update the existing record in place (see
		ai_factory.ai_factory.kpi's upsert helper), never insert a second one."""
		if not cint(self.is_current):
			return

		duplicate = frappe.db.exists(
			"AI Factory Agent KPI",
			{
				"name": ["!=", self.name or ""],
				"agent": self.agent,
				"kpi_period": self.kpi_period,
				"period_start": self.period_start,
				"period_end": self.period_end,
				"is_current": 1,
			},
		)
		if duplicate:
			frappe.throw(
				f"A current KPI record already exists for this agent/period (see '{duplicate}'). "
				"Update the existing record instead of creating a new one."
			)

	def clamp_percent_fields(self):
		"""Every Percent field must stay within [0, 100] regardless of how it
		was set — clamped rather than rejected, so a rounding/aggregation edge
		case in the calculation helpers can never turn into a hard save
		failure for a background KPI recalculation."""
		for fieldname in PERCENT_FIELDS:
			value = flt(self.get(fieldname))
			self.set(fieldname, max(0.0, min(100.0, value)))

	def calculate_grade(self):
		reliability_score = self.reliability_score if cint(self.total_assignments) else None
		self.performance_grade = compute_performance_grade(reliability_score, self.quality_score, self.success_rate)
