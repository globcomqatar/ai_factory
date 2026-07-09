# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Performance & KPIs (v15.1.6).

Tracks measurable performance for AI Factory Agents — success/failure
rates, runtime, and an overall reliability score/letter grade — so the AI
CTO can later assign work based on verified track record. This is a
performance-tracking foundation, not the Work Order Engine, the
Multi-Agent Orchestrator, or the Roadmap Runner: nothing here schedules,
gates, or drives execution. It only measures what already happened (via
`AI Factory Agent Assignment`) and hands back a small, capped summary on
request (to the prompt compiler, the dashboard, the Agent form, or any
future caller).

Execution KPIs (total/completed/failed/skipped assignment counts,
success/failure rate, average/total runtime, last assignment/success/
failure timestamps) are computed directly from `AI Factory Agent
Assignment` records — the only per-execution signal the Phase 1/2.1
runtime actually records today. Quality KPIs (review pass/fail, rework,
bugs), Deployment KPIs, and Governance KPIs (approval blocks, policy
violations) are real fields on `AI Factory Agent KPI` (per spec) but are
always computed as 0 for now: no existing runtime signal records a review
verdict, a deployment outcome, an approval block, or a policy violation
per agent/assignment. They are deliberately left at their safe default
rather than estimated from an unrelated signal — a future Review & Test
Agent / Deployment Agent / policy-engine integration could populate them
without changing this module's shape or the DocType.

Every write helper here is defensive by design, mirroring
ai_factory.ai_factory.assignments/memory/skills: a missing agent_code or an
unexpected DB error is logged (logs/ai_factory_kpis.log) and skipped
(returns None), never raised — KPI bookkeeping must never be able to break
the assignment lifecycle it's observing. Every read helper uses plain
frappe.get_all (no ignore_permissions), so AI Factory Agent KPI's own
permission rule (System Manager only) is what actually gates a caller;
get_agent_performance_summary is the one exception, deliberately using
permission-agnostic frappe.db.sql so the Dashboard's rolled-up numbers stay
accurate for any viewer without granting row-level read access to the
System-Manager-only doctype — the same pattern
ai_factory.ai_factory.skills.get_skills_tools_summary already established.

calculate_agent_kpis/calculate_all_agent_kpis always upsert the single
current record for a given (agent, kpi_period, period_start, period_end)
window rather than inserting a new one on every call — recalculating the
same window (e.g. re-running the seed, or two assignments completing back
to back) never creates a duplicate, matching the AI Factory Agent KPI
controller's own duplicate-prevention rule."""

import logging
import traceback

import frappe
from frappe.utils import add_days, cint, flt, get_datetime, get_first_day, getdate, now_datetime, nowdate

from ai_factory.ai_factory.agents import get_active_agents, get_agent_by_code

# Application-level log (logs/ai_factory_kpis.log), matching the same
# per-concern logger pattern already used for agents/assignments/prompts/
# memory/skills. Explicit level: frappe.logger() defaults to WARNING/ERROR
# outside the dev server, which would otherwise silently drop these INFO
# entries.
KPI_LOGGER = frappe.logger("ai_factory_kpis", allow_site=True)
KPI_LOGGER.setLevel(logging.INFO)

# Every Percent field on AI Factory Agent KPI — clamped to [0, 100] by the
# controller's own validate() (see ai_factory_agent_kpi.py), listed once
# here so both the controller and this module agree on the exact set.
PERCENT_FIELDS = [
	"success_rate",
	"failure_rate",
	"review_pass_rate",
	"quality_score",
	"deployment_success_rate",
	"reliability_score",
]

KPI_FIELDS = [
	"name",
	"agent",
	"agent_code",
	"kpi_period",
	"period_start",
	"period_end",
	"total_assignments",
	"completed_assignments",
	"failed_assignments",
	"skipped_assignments",
	"success_rate",
	"failure_rate",
	"review_pass_count",
	"review_fail_count",
	"review_pass_rate",
	"rework_count",
	"bug_count",
	"quality_score",
	"average_completion_seconds",
	"total_runtime_seconds",
	"last_assignment_at",
	"last_success_at",
	"last_failure_at",
	"deployment_success_count",
	"deployment_failure_count",
	"deployment_success_rate",
	"approval_required_count",
	"approval_blocked_count",
	"policy_violation_count",
	"reliability_score",
	"performance_grade",
	"is_current",
	"last_calculated_at",
]

ASSIGNMENT_FIELDS_FOR_KPI = ["name", "assignment_status", "assigned_at", "started_at", "completed_at"]

# Suggested grade thresholds (spec section 4) — checked highest-first;
# reliability_score below the lowest threshold is "F". None (no assignments
# yet) is handled separately by compute_performance_grade, not here.
GRADE_THRESHOLDS = [
	(90, "A"),
	(80, "B"),
	(70, "C"),
	(60, "D"),
]

# reliability_score penalty weights (spec section 4: "should consider:
# success_rate, failure_rate, policy violations, approval blocks, deployment
# failures where relevant"). failure_rate is a soft penalty (agents fail
# sometimes); policy violations/approval blocks/deployment failures are
# governance-grade problems and weighted more heavily per occurrence. With
# today's runtime these three counts are always 0 (see module docstring), so
# in practice reliability_score reduces to success_rate minus half the
# failure_rate until a real signal exists for the others.
RELIABILITY_FAILURE_RATE_WEIGHT = 0.5
RELIABILITY_POLICY_VIOLATION_PENALTY = 5
RELIABILITY_APPROVAL_BLOCKED_PENALTY = 3
RELIABILITY_DEPLOYMENT_FAILURE_PENALTY = 4


def _resolve_period_bounds(period):
	"""(period_start, period_end) for a rolling window ending today: the
	current day for Daily, the current ISO week (Monday-today) for Weekly,
	the current calendar month (1st-today) for Monthly, and (None, None) for
	All Time — a KPI record's period_start/period_end double as the lookup
	key that keeps recalculating "today"/"this week"/"this month" an upsert
	of the same record rather than a new one every time it's called."""
	today = getdate(nowdate())
	if period == "Daily":
		return today, today
	if period == "Weekly":
		return add_days(today, -today.weekday()), today
	if period == "Monthly":
		return get_first_day(today), today
	return None, None


def _fetch_assignments_for_period(agent_name, period_start, period_end):
	filters = [["agent", "=", agent_name]]
	if period_start and period_end:
		filters.append(["assigned_at", ">=", get_datetime(f"{period_start} 00:00:00")])
		filters.append(["assigned_at", "<=", get_datetime(f"{period_end} 23:59:59")])
	return frappe.get_all("AI Factory Agent Assignment", filters=filters, fields=ASSIGNMENT_FIELDS_FOR_KPI)


def _compute_reliability_score(success_rate, failure_rate, policy_violation_count, approval_blocked_count, deployment_failure_count, total_assignments):
	if not total_assignments:
		return 0.0
	score = flt(success_rate)
	score -= flt(failure_rate) * RELIABILITY_FAILURE_RATE_WEIGHT
	score -= cint(policy_violation_count) * RELIABILITY_POLICY_VIOLATION_PENALTY
	score -= cint(approval_blocked_count) * RELIABILITY_APPROVAL_BLOCKED_PENALTY
	score -= cint(deployment_failure_count) * RELIABILITY_DEPLOYMENT_FAILURE_PENALTY
	return max(0.0, min(100.0, score))


def _compute_metrics(assignments):
	"""All 24 calculated fields on AI Factory Agent KPI (everything except
	agent/agent_code/kpi_period/period_start/period_end/is_current/
	last_calculated_at/performance_grade, which the caller/controller set) —
	from the given AI Factory Agent Assignment rows for one agent/period."""
	total = len(assignments)
	completed = sum(1 for a in assignments if a.assignment_status == "Completed")
	failed = sum(1 for a in assignments if a.assignment_status == "Failed")
	skipped = sum(1 for a in assignments if a.assignment_status == "Skipped")

	success_rate = (completed / total * 100) if total else 0.0
	failure_rate = (failed / total * 100) if total else 0.0

	durations = [
		(get_datetime(a.completed_at) - get_datetime(a.started_at)).total_seconds()
		for a in assignments
		if a.started_at and a.completed_at
	]
	durations = [d for d in durations if d >= 0]
	average_completion_seconds = (sum(durations) / len(durations)) if durations else 0.0
	total_runtime_seconds = sum(durations)

	last_assignment_at = max((a.assigned_at for a in assignments if a.assigned_at), default=None)
	last_success_at = max(
		(a.completed_at for a in assignments if a.assignment_status == "Completed" and a.completed_at), default=None
	)
	last_failure_at = max(
		(a.completed_at for a in assignments if a.assignment_status == "Failed" and a.completed_at), default=None
	)

	# Quality / Deployment / Governance KPIs — see module docstring: no
	# existing runtime signal populates these yet, so they stay at their safe
	# default (0) rather than being estimated from an unrelated field.
	policy_violation_count = 0
	approval_blocked_count = 0
	deployment_failure_count = 0

	reliability_score = _compute_reliability_score(
		success_rate, failure_rate, policy_violation_count, approval_blocked_count, deployment_failure_count, total
	)

	return {
		"total_assignments": total,
		"completed_assignments": completed,
		"failed_assignments": failed,
		"skipped_assignments": skipped,
		"success_rate": success_rate,
		"failure_rate": failure_rate,
		"review_pass_count": 0,
		"review_fail_count": 0,
		"review_pass_rate": 0.0,
		"rework_count": 0,
		"bug_count": 0,
		"quality_score": 0.0,
		"average_completion_seconds": average_completion_seconds,
		"total_runtime_seconds": total_runtime_seconds,
		"last_assignment_at": last_assignment_at,
		"last_success_at": last_success_at,
		"last_failure_at": last_failure_at,
		"deployment_success_count": 0,
		"deployment_failure_count": deployment_failure_count,
		"deployment_success_rate": 0.0,
		"approval_required_count": 0,
		"approval_blocked_count": approval_blocked_count,
		"policy_violation_count": policy_violation_count,
		"reliability_score": reliability_score,
	}


def compute_performance_grade(reliability_score, quality_score=None, success_rate=None):
	"""Letter grade from reliability_score, per the spec's fixed thresholds
	(A >= 90, B >= 80, C >= 70, D >= 60, else F). Returns "Not Rated" if
	reliability_score is None — the caller's signal for "no assignments yet"
	(see calculate_agent_kpis), never a fabricated grade for an agent with no
	track record. quality_score/success_rate are accepted so this function's
	signature can absorb richer weighting later (once Quality KPIs carry a
	real signal — see module docstring); today's grading uses reliability_score
	alone, exactly as the spec's grade table defines it."""
	if reliability_score is None:
		return "Not Rated"

	score = flt(reliability_score)
	for threshold, grade in GRADE_THRESHOLDS:
		if score >= threshold:
			return grade
	return "F"


def _upsert_kpi_record(agent, agent_code, period, period_start, period_end, metrics):
	"""Create or update the single current AI Factory Agent KPI record for
	(agent, period, period_start, period_end) — never inserts a second one
	for the same window (see module docstring). Returns the record's name, or
	None on failure (logged, never raised)."""
	try:
		existing = frappe.db.exists(
			"AI Factory Agent KPI",
			{"agent": agent["name"], "kpi_period": period, "period_start": period_start, "period_end": period_end},
		)
		if existing:
			doc = frappe.get_doc("AI Factory Agent KPI", existing)
		else:
			doc = frappe.new_doc("AI Factory Agent KPI")
			doc.agent = agent["name"]
			doc.kpi_period = period
			doc.period_start = period_start
			doc.period_end = period_end

		doc.agent_code = agent_code
		doc.update(metrics)
		doc.is_current = 1
		doc.last_calculated_at = now_datetime()

		if existing:
			doc.save(ignore_permissions=True)
		else:
			doc.insert(ignore_permissions=True)
		frappe.db.commit()
		return doc.name
	except Exception:
		KPI_LOGGER.error(
			"Failed to upsert KPI record for agent_code=%s (period=%s): %s",
			agent_code,
			period,
			traceback.format_exc()[:2000],
		)
		return None


def calculate_agent_kpis(agent_code=None, period="All Time"):
	"""Recalculate and upsert agent_code's KPI record for `period` (Daily /
	Weekly / Monthly / All Time) from its AI Factory Agent Assignment history.
	Returns the KPI record's name, or None — never raises — if agent_code is
	missing or doesn't resolve to a real AI Factory Agent, or if the write
	itself fails. Works for a Disabled/Retired agent too (only_active=False) —
	an agent's KPI history shouldn't disappear just because it was later
	disabled."""
	if not agent_code:
		KPI_LOGGER.warning("calculate_agent_kpis: agent_code is required — skipped.")
		return None

	agent = get_agent_by_code(agent_code, only_active=False)
	if not agent:
		KPI_LOGGER.warning("calculate_agent_kpis: agent_code=%s does not exist — skipped.", agent_code)
		return None

	period_start, period_end = _resolve_period_bounds(period)
	assignments = _fetch_assignments_for_period(agent["name"], period_start, period_end)
	metrics = _compute_metrics(assignments)

	name = _upsert_kpi_record(agent, agent_code, period, period_start, period_end, metrics)
	if name:
		grade = compute_performance_grade(metrics["reliability_score"] if metrics["total_assignments"] else None)
		KPI_LOGGER.info(
			"Calculated KPIs for agent_code=%s (period=%s): total=%s completed=%s failed=%s reliability=%.1f grade=%s",
			agent_code,
			period,
			metrics["total_assignments"],
			metrics["completed_assignments"],
			metrics["failed_assignments"],
			metrics["reliability_score"],
			grade,
		)
	return name


def calculate_all_agent_kpis(period="All Time"):
	"""Recalculate `period`'s KPI record for every active AI Factory Agent.
	Never raises — a single agent's failure (logged by calculate_agent_kpis)
	is skipped, not fatal to the rest of the batch. Returns the list of
	KPI record names actually written."""
	calculated = []
	for agent in get_active_agents():
		name = calculate_agent_kpis(agent_code=agent["agent_code"], period=period)
		if name:
			calculated.append(name)
	return calculated


def get_agent_kpi(agent_code, period="All Time"):
	"""The current KPI record for agent_code/period, as a plain dict (see
	KPI_FIELDS), or None if agent_code is missing or no such record exists
	yet — both normal, expected outcomes (see
	ai_factory.ai_factory.prompts.build_agent_performance_block, which shows
	"Agent performance not rated yet" for the None case). Read-only — never
	triggers a recalculation.

	Deliberately uses frappe.db.get_value, not frappe.get_all, for this
	lookup: frappe.get_all's filter builder treats a None filter value as
	an equality match against an empty string, never NULL, so it can never
	match an "All Time" record's genuinely-NULL period_start/period_end.
	frappe.db.get_value goes through frappe.qb's query builder instead,
	which correctly turns a None filter value into IS NULL."""
	if not agent_code:
		return None

	period_start, period_end = _resolve_period_bounds(period)
	return frappe.db.get_value(
		"AI Factory Agent KPI",
		{
			"agent_code": agent_code,
			"kpi_period": period,
			"period_start": period_start,
			"period_end": period_end,
			"is_current": 1,
		},
		KPI_FIELDS,
		as_dict=True,
	)


def update_agent_kpi_from_assignment(assignment_name):
	"""Lightweight, single-agent KPI recalculation for the agent behind
	assignment_name — the "All Time" rollup only (the one record everything
	else in this module reads for grading/prompts/dashboard), not every
	period, so this stays cheap enough to call synchronously right after an
	assignment settles into a terminal status (see
	ai_factory_agent_assignment.py's on_update). Never raises; returns None if
	assignment_name doesn't resolve to a real assignment with an agent_code."""
	if not assignment_name:
		return None

	try:
		agent_code = frappe.db.get_value("AI Factory Agent Assignment", assignment_name, "agent_code")
	except Exception:
		KPI_LOGGER.error(
			"update_agent_kpi_from_assignment failed to read '%s': %s",
			assignment_name,
			traceback.format_exc()[:2000],
		)
		return None

	if not agent_code:
		KPI_LOGGER.warning(
			"update_agent_kpi_from_assignment: assignment '%s' has no agent_code — skipped.", assignment_name
		)
		return None

	return calculate_agent_kpis(agent_code=agent_code, period="All Time")


def _enrich_with_agent_name(rows):
	if not rows:
		return rows
	agent_names = {
		a.name: a.agent_name
		for a in frappe.get_all(
			"AI Factory Agent", filters={"name": ["in", list({r.agent for r in rows if r.agent})]}, fields=["name", "agent_name"]
		)
	}
	for r in rows:
		r["agent_name"] = agent_names.get(r.agent) or r.agent_code or r.agent
	return rows


_RANKED_KPI_FIELDS = [
	"name",
	"agent",
	"agent_code",
	"performance_grade",
	"reliability_score",
	"success_rate",
	"failure_rate",
	"completed_assignments",
	"failed_assignments",
]


def get_top_performing_agents(limit=5):
	"""Up to `limit` agents with the highest All Time reliability_score,
	restricted to agents with at least one assignment (an unrated agent is
	neither top-performing nor needing attention). Permission-checked
	(frappe.get_all, no ignore_permissions) — for System-Manager-facing
	callers; see get_agent_performance_summary for the Dashboard's
	permission-agnostic equivalent."""
	rows = frappe.get_all(
		"AI Factory Agent KPI",
		filters={"kpi_period": "All Time", "is_current": 1, "total_assignments": [">", 0]},
		fields=_RANKED_KPI_FIELDS,
		order_by="reliability_score desc",
		limit=cint(limit) or 5,
	)
	return _enrich_with_agent_name(rows)


def get_agents_needing_attention(limit=5):
	"""Up to `limit` agents with the lowest All Time reliability_score,
	restricted to agents with at least one assignment — the mirror of
	get_top_performing_agents."""
	rows = frappe.get_all(
		"AI Factory Agent KPI",
		filters={"kpi_period": "All Time", "is_current": 1, "total_assignments": [">", 0]},
		fields=_RANKED_KPI_FIELDS,
		order_by="reliability_score asc",
		limit=cint(limit) or 5,
	)
	return _enrich_with_agent_name(rows)


def get_agent_performance_summary(top_limit=5, attention_limit=5):
	"""Dashboard-facing rollup: a weighted overall success rate and total
	completed/failed assignment counts across every agent's current All Time
	KPI record, plus the top-performing and needing-attention agent lists.
	Deliberately permission-agnostic (frappe.db.sql, not frappe.get_all) so
	these numbers stay accurate for any dashboard viewer without granting
	row-level read access to the System-Manager-only AI Factory Agent KPI
	doctype — see ai_factory.ai_factory.skills.get_skills_tools_summary for
	the same pattern."""
	totals = frappe.db.sql(
		"""
		SELECT
			COALESCE(SUM(completed_assignments), 0),
			COALESCE(SUM(failed_assignments), 0),
			COALESCE(SUM(total_assignments), 0)
		FROM `tabAI Factory Agent KPI`
		WHERE kpi_period = 'All Time' AND is_current = 1
		"""
	)[0]
	completed_sum, failed_sum, total_sum = flt(totals[0]), flt(totals[1]), flt(totals[2])
	average_success_rate = (completed_sum / total_sum * 100) if total_sum else 0.0

	ranked_sql = """
		SELECT k.agent_code, a.agent_name, k.performance_grade, k.reliability_score, k.success_rate
		FROM `tabAI Factory Agent KPI` k
		LEFT JOIN `tabAI Factory Agent` a ON a.name = k.agent
		WHERE k.kpi_period = 'All Time' AND k.is_current = 1 AND k.total_assignments > 0
		ORDER BY k.reliability_score {order}
		LIMIT %s
	"""
	top_rows = frappe.db.sql(ranked_sql.format(order="DESC"), (cint(top_limit) or 5,), as_dict=True)
	attention_rows = frappe.db.sql(ranked_sql.format(order="ASC"), (cint(attention_limit) or 5,), as_dict=True)

	return {
		"average_success_rate": round(average_success_rate, 1),
		"total_completed_assignments": cint(completed_sum),
		"total_failed_assignments": cint(failed_sum),
		"top_performing_agents": top_rows,
		"agents_needing_attention": attention_rows,
	}


@frappe.whitelist()
def get_agent_kpi_summary(agent_code, period="All Time"):
	"""System-Manager-only read of one agent's current KPI snapshot — backs
	the "View Performance KPI" button on the AI Factory Agent form. Thin
	wrapper around get_agent_kpi; never creates, recalculates, or modifies
	anything."""
	frappe.only_for("System Manager")
	kpi = get_agent_kpi(agent_code, period=period)
	return kpi or {
		"agent_code": agent_code,
		"kpi_period": period,
		"performance_grade": "Not Rated",
		"total_assignments": 0,
	}


def seed_default_agent_kpis():
	"""Create (or refresh) the initial All Time KPI record for every active
	AI Factory Agent (spec section 11). Idempotent — calculate_agent_kpis
	always upserts the single current record for (agent, "All Time", None,
	None) rather than inserting a new one, so running this more than once
	never creates a duplicate. An agent with no assignments yet gets
	total_assignments=0 and performance_grade="Not Rated", exactly as
	calculate_agent_kpis always computes for that case."""
	processed = calculate_all_agent_kpis(period="All Time")
	if processed:
		KPI_LOGGER.info("Seeded/refreshed initial All Time KPI records: %s", ", ".join(processed))
	else:
		KPI_LOGGER.info("No active AI Factory Agents found to seed KPI records for.")
	return processed
