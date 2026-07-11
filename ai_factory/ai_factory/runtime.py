# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""AI CTO planning + controlled Claude Code execution pipeline.

Wave 2 scope: CEO Command -> AI CTO Planning -> Claude Code Execution -> Test
Command -> Dashboard Result. Kept in place for backward compatibility
(start_execution / run_claude_code / _run_pipeline).

Wave 3 scope: CEO Command -> AI CTO Plan -> Preflight Safety Check -> Claude
Code Development -> File Change Capture -> Test Runner -> Bench Build/Migrate
(optional) -> Final Result -> Frontend Ready for Manual Testing
(start_development_execution / _run_development_pipeline). Real file
modification is only ever allowed when AI Factory Settings.enable_real_development
is explicitly enabled, and every command still ends with requires_manual_review=1.
No step ever pushes to git, deploys, or runs a destructive command.

Wave 4 scope: same architecture, made observable and verifiable in real time —
Claude/Test/Build/Migrate now stream their output line-by-line into the
dashboard as they run (stream_process), a frontend validation checklist is
generated from the AI CTO plan and tracked per-item (AI Frontend Validation
Item), and a lightweight runtime health check surfaces whether the bench/
Claude CLI/target path are actually usable.

Wave 5 scope: runtime stabilization for repeated real use — a single-execution
lock (allow_parallel_executions), cooperative cancellation between pipeline
stages (never a mid-subprocess force-kill), retry of one failed stage that
resumes the remaining pipeline on success, a full audit trail (AI Runtime
Audit Log) for every meaningful lifecycle event, a lightweight MVP readiness
checklist, a runtime audit report, reference-only test command templates, a
manually-triggered smoke test, and final MVP acceptance tracking. No new
architecture and no loosened safety — same target-path restriction, same
blocked-command list, same enable_real_development gate.

15.1.3 scope: run_controlled_development now selects a Builder agent for the
execution (ai_factory.ai_factory.assignments.select_claude_code_agent_code —
prefers an explicit "Claude Code Agent" record, then a frontend/report
specialist if the CEO command clearly calls for one, else Frappe Backend
Engineer) and sends Claude a role-based prompt compiled from that agent's
identity/permissions/guidelines plus its default Development Prompt template
(ai_factory.ai_factory.prompts.compile_agent_prompt), instead of the old flat
template. The runtime's own strict_rules are still always appended, and a
prompt-compilation failure or a fully-unavailable agent fails the step with a
friendly message (PROMPT_COMPILE_FAILED_MESSAGE) rather than a raw traceback.
No Work Order Engine, no change to execution modes, no change to any other
stage.

15.1.4 scope: every execution now (re)creates its own AI Factory Agent Memory
record at the finish line (_safe_create_memory_from_execution, called from
_safe_generate_audit_report before the report itself is generated — see
ai_factory.ai_factory.memory.create_memory_from_execution), and
compile_agent_prompt now folds up to 5 relevant, sanitized memory summaries
into the Builder's compiled prompt. No Knowledge Engine, no Project Registry,
no change to any pipeline stage's own behavior — this only adds a
"remember/recall" layer around the existing prompt compiler and finish line.

15.1.5 scope: compile_agent_prompt now also folds the Builder agent's active
skills/tools (ai_factory.ai_factory.skills — a new registry of what each
agent is good at and allowed to touch) into the compiled prompt, and
refresh_dashboard exposes a rolled-up skills/tools summary. No Work Order
Engine, no Multi-Agent Orchestrator, no change to any pipeline stage's own
behavior — this module itself only gained the one new import and the one new
refresh_dashboard key; the registry and its seeding live entirely in
ai_factory.ai_factory.skills.

15.1.6 scope: refresh_dashboard also exposes a rolled-up agent performance
summary (ai_factory.ai_factory.kpi.get_agent_performance_summary — top
performers, agents needing attention, overall success rate, total completed/
failed assignments), and generate_runtime_audit_report gained a new "Agent
Performance" section (KPI updated true/false, grade and success rate after
execution, for the execution's Builder agent). KPI recalculation itself is
triggered entirely by ai_factory_agent_assignment.py's on_update hook, not by
this module — no pipeline stage here was changed to know KPIs exist.

15.1.7 scope: run_controlled_development and run_tests now also create an
AI Factory Agent Handoff at 3 of the pipeline's existing transitions (AI CTO
Agent -> Builder, Builder -> Review & Test Agent, Review & Test Agent ->
Deployment Agent — see ai_factory.ai_factory.handoffs.create_agent_handoff),
and _safe_generate_audit_report creates the 4th (Deployment Agent ->
Knowledge Engineer) at the execution finish line. These are tracking records
only — every call is a plain, already-defensive create that never raises,
never gates the next stage from starting, and never requires acceptance for
the pipeline to proceed. refresh_dashboard also exposes the latest 5 active
handoffs system-wide (get_recent_handoffs), and generate_runtime_audit_report
gained a new "Agent Handoffs" section (created/completed/blocked/rejected
counts + a short list, see get_execution_handoff_summary).

15.1.8 scope: run_tests and run_migrate now also create a learning event on
each of their outcomes (Review Passed/Failed, Deployment Success/Failed —
see ai_factory.ai_factory.specialization.create_learning_event); the other 4
learning-event triggers (Successful/Failed Assignment, Handoff Completed/
Blocked) live entirely in ai_factory_agent_assignment.py's and handoffs.py's
own lifecycle hooks, not in this module. Every call is a plain,
already-defensive create that never raises and never gates anything.
refresh_dashboard also exposes a rolled-up learning/specialization summary
(get_specialization_dashboard_summary), and generate_runtime_audit_report
gained a new "Agent Learning" section (events created/specializations
updated/top specialization affected, see get_execution_learning_summary).

15.1.9 scope: run_controlled_development now consults
ai_factory.ai_factory.certification.check_agent_readiness_for_assignment
right after the Builder agent is resolved — the pipeline's first genuine
blocking gate, deliberately conservative: an agent with no certification
record at all always passes (Phase 1 compatibility); only a real
certification_status of Failed/Revoked actually blocks the step, with a
friendly message instead of a raw traceback. refresh_dashboard also exposes
a rolled-up certification/readiness summary
(get_certification_dashboard_summary), and generate_runtime_audit_report
gained a new "Agent Certification" section (status/readiness level/score +
an explicit Warning/Block line for the execution's Builder agent).

15.1.10 scope: content/data only — no new pipeline behavior. The default
agents' professional identity fields (description, responsibilities,
system_prompt, guidelines, allowed/blocked tools) are populated by
ai_factory.ai_factory.role_profiles, which every existing prompt-compiler
block already read except `description` (now added to
build_agent_identity_block — see ai_factory.ai_factory.prompts). This
module itself only gained the one new refresh_dashboard key
(role_profile_summary, see get_role_profile_dashboard_summary).

15.4.8 scope: Pipeline Restore — the visible execution pipeline goes back to
exactly five stages (AI CTO Agent -> Claude Code Agent -> Review & Test Agent
-> Deployment Agent -> Final Result). "Knowledge Update" is removed from
STAGE_ORDER and from the blocking pipeline dispatch in
_run_pipeline_from_stage_body; mark_ready_for_frontend_testing now decides
Final Result first (from only the blocking stages — the "Knowledge Update"
step is explicitly excluded from its Failed/Warning scan) and, only for a
non-Failed, non-Plan-Only result, enqueues run_knowledge_capture_background
as a genuine background job (_enqueue_knowledge_capture) — knowledge capture
can add a "Knowledge Capture Warning"/"Knowledge Capture Failed Non-Blocking"
Runtime Audit entry, but can never change an already-decided Final Result.
Workspace Synchronization/Validation are unchanged on the backend (still run
right after Migration) — only their dashboard grouping moves, from the
now-removed "Knowledge Engineer" card onto the existing "Deployment Agent"
card (see ai_factory_dashboard.js), so Workspace Validation still has no
pipeline card of its own. No change to enforce_workspace_validation
semantics, no historical AI Command/AI Execution Step data is rewritten.
"""

import json
import logging
import os
import re
import shlex
import subprocess
import threading
import time
import traceback
from datetime import timedelta

import frappe
from frappe.utils import cint, flt, get_bench_path, get_datetime, now_datetime

from ai_factory import __version__ as ai_factory_version
from ai_factory.api import STEP_FIELDS, get_dashboard_data
from ai_factory.ai_factory.agents import get_agent_by_code
from ai_factory.ai_factory.assignments import (
	assign_default_agents_for_execution,
	create_agent_assignment,
	get_execution_agent_assignments,
	select_claude_code_agent_code,
	update_agent_assignment_status,
)
from ai_factory.ai_factory.certification import (
	check_agent_readiness_for_assignment,
	get_agent_certification_status,
	get_certification_dashboard_summary,
)
from ai_factory.ai_factory.handoffs import (
	HANDOFF_SUMMARY_DEVELOPMENT_TO_REVIEW,
	HANDOFF_SUMMARY_PLANNING_TO_DEVELOPMENT,
	HANDOFF_SUMMARY_REVIEW_TO_DEPLOYMENT,
	create_agent_handoff,
	create_execution_finish_handoff,
	get_execution_handoff_summary,
	get_recent_handoffs,
)
from ai_factory.ai_factory.kpi import get_agent_kpi, get_agent_performance_summary
from ai_factory.ai_factory.memory import create_memory_from_execution, get_relevant_agent_memories
from ai_factory.ai_factory.prompts import compile_agent_prompt, get_default_prompt_template
from ai_factory.ai_factory.role_profiles import get_role_profile_dashboard_summary
from ai_factory.ai_factory.skills import get_skills_tools_summary
from ai_factory.ai_factory.specialization import (
	create_learning_event,
	get_execution_learning_summary,
	get_specialization_dashboard_summary,
)
from ai_factory.ai_factory.terminal import emit_terminal_lines
from ai_factory.ai_factory.workspace_sync import detect_workspace_impact_from_diff, sync_workspace_for_app, validate_workspace_sync
from ai_factory.utils.db_retry import run_with_deadlock_retry

# How recently the exact same audit-log event (command/type/message/step/
# status) must have been written for a new insert to be treated as a
# duplicate and skipped — see create_audit_log().
AUDIT_LOG_DEDUP_WINDOW_SECONDS = 5

STEP_NAMES = {
	"cto": "AI CTO Agent",
	"preflight": "Preflight Check",
	"claude": "Claude Code Agent",
	"file_capture": "File Change Capture",
	"test": "Test Runner",
	"build": "Build Runner",
	"migrate": "Migration Runner",
	"workspace_sync": "Workspace Synchronization",
	"workspace_validate": "Workspace Validation",
	"knowledge_update": "Knowledge Update",
	"result": "Final Result",
}

# Live Terminal (15.3.5): which ai_factory.ai_factory.terminal "source" a
# stream_process step's own subprocess output lines are tagged with. Anything
# not listed here (preflight, AI CTO Agent — neither runs via stream_process)
# defaults to "Runtime" rather than raising, since this is a display label,
# not a safety gate.
STEP_NAME_TO_TERMINAL_SOURCE = {
	STEP_NAMES["claude"]: "Claude Code",
	STEP_NAMES["test"]: "Test Runner",
	STEP_NAMES["build"]: "Build Runner",
	STEP_NAMES["migrate"]: "Migration Runner",
}

# Stages that make up the resumable part of the pipeline (everything after the
# AI CTO plan). Order matters — retry_failed_step / rerun_step continue from the
# stage AFTER whichever one is being retried.
#
# 15.4.8 — Pipeline Restore: "knowledge_update" is deliberately NOT a stage
# here any more — Knowledge Update now runs as background post-processing
# after mark_ready_for_frontend_testing has already decided Final Result (see
# _enqueue_knowledge_capture), never as a blocking/resumable pipeline stage.
STAGE_ORDER = [
	"preflight",
	"claude",
	"file_capture",
	"test",
	"build",
	"migrate",
	"workspace_sync",
	"workspace_validate",
]

DEFAULT_TEST_COMMAND = "bench --site all list-apps"

BLOCKED_COMMAND_PATTERNS = [
	"rm -rf",
	"sudo",
	"docker",
	"git push",
	"git reset --hard",
	"git clean",
	"bench drop-site",
	"bench uninstall-app",
	"bench destroy",
	"chmod 777",
	"chown",
	"curl | sh",
	"wget | sh",
]

# Application-level log (logs/ai_factory_safety.log) so every safety-validator
# decision is traceable without polluting the Error Log or the user-facing
# message log — see validate_safe_command(). Explicit level: frappe.logger()
# defaults to WARNING/ERROR outside the dev server, which would silently drop
# the INFO "Command validated" entries this is meant to guarantee.
_safety_logger = frappe.logger("ai_factory_safety", allow_site=True)
_safety_logger.setLevel(logging.INFO)

# Per-mode capability flags used to gate the Wave 3 pipeline.
# requires_real_dev: Claude may only modify files when AI Factory Settings.enable_real_development=1
# read_only: Claude is explicitly instructed not to touch any files
# test/build/migrate: whether this mode requests that stage (ORed with the matching settings toggle)
EXECUTION_MODES = {
	"Plan Only": {"run_claude": False, "requires_real_dev": False, "read_only": False, "test": False, "build": False, "migrate": False},
	"Read Only": {"run_claude": True, "requires_real_dev": False, "read_only": True, "test": True, "build": False, "migrate": False},
	# "Development" now runs tests (test: True) to match the AI Command
	# Center's restored Execution Mode selector, whose own "Development"
	# option is documented to run Claude Code, capture file changes, AND run
	# tests — this key was unreachable from any current UI before that
	# restore, so widening it doesn't change any observed behavior.
	"Development": {"run_claude": True, "requires_real_dev": True, "read_only": False, "test": True, "build": False, "migrate": False},
	"Development + Test": {"run_claude": True, "requires_real_dev": True, "read_only": False, "test": True, "build": False, "migrate": False},
	"Development + Test + Build": {"run_claude": True, "requires_real_dev": True, "read_only": False, "test": True, "build": True, "migrate": False},
	"Development + Test + Migrate": {"run_claude": True, "requires_real_dev": True, "read_only": False, "test": True, "build": False, "migrate": True},
	"Full Local Run": {"run_claude": True, "requires_real_dev": True, "read_only": False, "test": True, "build": True, "migrate": True},
	# AI Command Center Execution Mode selector (restored 2026-07-08) — these
	# three map to existing, already-exercised flag combinations rather than
	# introducing new pipeline behavior. Without these entries, selecting
	# them would silently fall back to DEFAULT_EXECUTION_MODE's flags instead
	# of the behavior documented for each mode.
	"Planning Only": {"run_claude": False, "requires_real_dev": False, "read_only": False, "test": False, "build": False, "migrate": False},
	"Review Only": {"run_claude": True, "requires_real_dev": False, "read_only": True, "test": True, "build": False, "migrate": False},
	# 15.0.17 (final Phase 1 patch): Full Pipeline is now the Command Center's
	# default and runs the complete Phase 1 pipeline for real — Claude Code,
	# file capture, tests, AND Deployment Agent (build + migrate, which is
	# also what installs a newly created project app on the site — see
	# run_migrate/_ensure_app_installed_on_site). No longer a Phase 2 preview.
	"Full Pipeline": {"run_claude": True, "requires_real_dev": True, "read_only": False, "test": True, "build": True, "migrate": True},
}
DEFAULT_EXECUTION_MODE = "Development + Test"

# 15.3.3 — Project Settings & Runtime Configuration: AI Factory Project App
# override field -> AI Factory Settings field it overrides when explicitly
# set (see get_effective_settings). Tri-state Selects ("" = no override,
# "Enabled"/"Disabled" = explicit 1/0) are used here instead of Check fields
# because a blank Check can't be told apart from an explicit 0.
PROJECT_SETTINGS_TRISTATE_OVERRIDES = {
	"override_enable_real_development": "enable_real_development",
	"override_enable_bench_build": "enable_bench_build",
	"override_enable_bench_migrate": "enable_bench_migrate",
	"override_enable_test_execution": "enable_test_execution",
}

# Plain "blank/zero means no override" fields — same convention already used
# by AI Factory Project App.site_name (15.3.2).
PROJECT_SETTINGS_VALUE_OVERRIDES = (
	("override_execution_mode", "default_execution_mode"),
	("override_command_timeout_seconds", "command_timeout_seconds"),
	("override_test_command", "test_command"),
	("override_build_command", "build_command"),
	("override_migrate_command", "migrate_command"),
)

CLAUDE_PROMPT_TEMPLATE = """You are Claude Code working on a Frappe app inside Docker.
Target app: {target_app}.
Use the AI CTO plan below.
Implement only the requested changes.
Do not push to git.
Do not deploy.
Do not run destructive commands.
After coding, summarize:
- files changed
- logic added
- tests recommended
- risks

AI CTO Plan:
{plan}
"""

# 15.1.3: run_controlled_development no longer formats a flat template here —
# it compiles a role-based prompt via ai_factory.ai_factory.prompts.compile_agent_prompt
# for whichever agent ai_factory.ai_factory.assignments.select_claude_code_agent_code
# resolves, then appends the CEO command, AI CTO plan, and BASE_STRICT_RULES below.
# If prompt compilation fails, this is the friendly message shown instead of a
# raw traceback — the technical detail still goes to frappe.log_error.
PROMPT_COMPILE_FAILED_MESSAGE = (
	"Agent prompt could not be compiled. Please check Agent and Prompt Template configuration."
)

# 15.1.9 — Agent Certification & Readiness (spec section 6): shown instead
# of a raw traceback when check_agent_readiness_for_assignment blocks the
# selected Builder agent (certification_status Failed/Revoked). The real
# reason (which agent, which status) still goes to frappe.log_error.
AGENT_NOT_CERTIFIED_MESSAGE = (
	"Selected agent is not certified for assignment. Please review its Agent Certification record."
)

BASE_STRICT_RULES = [
	"Modify only files inside the target app path.",
	"Do not modify frappe, erpnext, or other apps.",
	"Do not push to Git.",
	"Do not deploy.",
	"Do not delete files unless clearly necessary and explained.",
	"Do not run destructive commands.",
	"Do not change production data.",
	"Keep changes small and focused.",
	"After coding, provide a development summary.",
]

READ_ONLY_RULE = "READ ONLY MODE: Do not create, modify, or delete any files — inspect and report only."

# 15.0.16: trimmed from a 10-item checklist to these 5 — a shorter, faster
# manual pass. Only affects new commands; existing commands keep whatever
# checklist they already have (execution history is never rewritten).
DEFAULT_VALIDATION_ITEMS = [
	{"item_title": "Page loads correctly", "item_description": "Open the affected page and confirm it loads without errors."},
	{"item_title": "Layout is responsive", "item_description": "Check the layout at desktop and mobile widths."},
	{"item_title": "No browser console errors", "item_description": "Open browser dev tools console and check for errors."},
	{"item_title": "Main button/action works", "item_description": "Exercise the primary action this command was meant to add/change."},
	{"item_title": "Final frontend confirmation", "item_description": "Overall confirmation that the change works as requested."},
]

FRONTEND_STATUS_MESSAGES = {
	"Passed": "Frontend validation passed",
	"Failed": "Frontend validation failed",
	"Blocked": "Frontend validation blocked",
}

# Suggested-fix text for the Error Summary Panel, keyed by step name.
ERROR_SUGGESTIONS = {
	STEP_NAMES["preflight"]: "Check AI Factory Settings (paths, Claude CLI, bench, site_name) and fix the listed problems.",
	STEP_NAMES["claude"]: "Review the Claude Code log for the exact error. Confirm enable_real_development and claude_code_command are correct.",
	STEP_NAMES["file_capture"]: "Confirm git is available and the target app path is a valid git repository.",
	STEP_NAMES["test"]: "Review test_command in AI Factory Settings and the Test Runner log for the failing command's output.",
	STEP_NAMES["build"]: "Review build_command in AI Factory Settings and the Build Runner log.",
	STEP_NAMES["migrate"]: "Review migrate_command in AI Factory Settings and the Migration Runner log.",
	STEP_NAMES["cto"]: "Review the AI CTO Agent log — plan generation failed before any external command ran.",
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def detect_site_name():
	"""Best-effort detection of the current site from the Frappe context."""
	return getattr(frappe.local, "site", None) or None


def get_settings():
	"""Return AI Factory Settings, filling in safe defaults for any missing fields.

	Check/Int fields are cast to 0 by the ORM even when never saved, so a plain
	`is None` test can't tell "unset" from "explicitly disabled". We check the raw
	tabSingles row instead to apply JSON defaults only on true first-run.
	"""
	settings = frappe.get_single("AI Factory Settings")
	raw = frappe.db.get_singles_dict("AI Factory Settings") or {}
	dirty = False

	if not settings.get("bench_path"):
		settings.bench_path = get_bench_path()
		dirty = True

	if not settings.get("apps_path"):
		settings.apps_path = os.path.join(settings.bench_path, "apps")
		dirty = True

	if not settings.get("target_app_name"):
		settings.target_app_name = "ai_assistant"
		dirty = True

	if not settings.get("claude_code_command"):
		settings.claude_code_command = "claude"
		dirty = True

	if not settings.get("test_command"):
		settings.test_command = DEFAULT_TEST_COMMAND
		dirty = True

	if not settings.get("allowed_project_path"):
		settings.allowed_project_path = os.path.join(settings.apps_path, settings.target_app_name)
		dirty = True

	if "enable_claude_execution" not in raw:
		settings.enable_claude_execution = 0
		dirty = True

	if "enable_test_execution" not in raw:
		settings.enable_test_execution = 1
		dirty = True

	if "command_timeout_seconds" not in raw or not cint(raw.get("command_timeout_seconds")):
		settings.command_timeout_seconds = 900
		dirty = True

	if "max_log_chars" not in raw or not cint(raw.get("max_log_chars")):
		settings.max_log_chars = 50000
		dirty = True

	if not settings.get("site_name"):
		detected = detect_site_name()
		if detected:
			settings.site_name = detected
			dirty = True

	if not settings.get("build_command"):
		settings.build_command = "bench build"
		dirty = True

	if not settings.get("migrate_command"):
		site = settings.get("site_name") or detect_site_name()
		if site:
			settings.migrate_command = f"bench --site {site} migrate"
			dirty = True

	if not settings.get("restart_command"):
		settings.restart_command = "bench restart"
		dirty = True

	if not settings.get("git_status_command"):
		settings.git_status_command = "git status --short"
		dirty = True

	if not settings.get("git_diff_command"):
		settings.git_diff_command = "git diff --stat"
		dirty = True

	if "enable_real_development" not in raw:
		settings.enable_real_development = 0
		dirty = True

	if "enable_file_change_capture" not in raw:
		settings.enable_file_change_capture = 1
		dirty = True

	if "enable_bench_build" not in raw:
		settings.enable_bench_build = 0
		dirty = True

	if "enable_bench_migrate" not in raw:
		settings.enable_bench_migrate = 0
		dirty = True

	if "enable_workspace_sync" not in raw:
		settings.enable_workspace_sync = 1
		dirty = True

	if "enable_knowledge_update" not in raw:
		settings.enable_knowledge_update = 1
		dirty = True

	# 15.4.7 — temporary rollout flag: Workspace Validation still always runs
	# (see run_workspace_validate), but a failure only blocks the Knowledge
	# Engineer step / Final Result when this is explicitly enabled. Defaults
	# to disabled so the remaining Workspace Synchronization roadmap builds
	# aren't blocked by a validation gap while that work is still in flight.
	if "enforce_workspace_validation" not in raw:
		settings.enforce_workspace_validation = 0
		dirty = True

	if "enable_bench_restart" not in raw:
		settings.enable_bench_restart = 0
		dirty = True

	if "allow_parallel_executions" not in raw:
		settings.allow_parallel_executions = 0
		dirty = True

	if "allow_parallel_work_orders" not in raw:
		settings.allow_parallel_work_orders = 0
		dirty = True

	if "allow_retry_failed_step" not in raw:
		settings.allow_retry_failed_step = 1
		dirty = True

	if "allow_cancel_execution" not in raw:
		settings.allow_cancel_execution = 1
		dirty = True

	if "max_parallel_executions" not in raw or not cint(raw.get("max_parallel_executions")):
		settings.max_parallel_executions = 1
		dirty = True

	if "max_parallel_work_orders" not in raw or not cint(raw.get("max_parallel_work_orders")):
		settings.max_parallel_work_orders = 1
		dirty = True

	if not settings.get("default_execution_mode"):
		settings.default_execution_mode = DEFAULT_EXECUTION_MODE
		dirty = True

	if not settings.get("smoke_test_command"):
		settings.smoke_test_command = DEFAULT_TEST_COMMAND
		dirty = True

	if not settings.get("quick_validation_command"):
		settings.quick_validation_command = DEFAULT_TEST_COMMAND
		dirty = True

	if not settings.get("full_validation_command"):
		settings.full_validation_command = DEFAULT_TEST_COMMAND
		dirty = True

	if dirty:
		def _write():
			settings.flags.ignore_permissions = True
			settings.save(ignore_permissions=True)
			frappe.db.commit()

		run_with_deadlock_retry(_write)

	return settings


def _is_within(path, parent):
	path = os.path.realpath(path)
	parent = os.path.realpath(parent)
	return path == parent or path.startswith(parent + os.sep)


def get_target_paths(settings=None):
	"""Resolve and validate bench/app paths. Throws if the target app path escapes
	the configured allowed_project_path (Security Rule 6)."""
	settings = settings or get_settings()

	bench_path = os.path.realpath(settings.bench_path or get_bench_path())
	apps_path = os.path.realpath(settings.apps_path or os.path.join(bench_path, "apps"))
	target_app_name = settings.target_app_name or "ai_assistant"
	target_app_path = os.path.realpath(os.path.join(apps_path, target_app_name))
	allowed_project_path = os.path.realpath(settings.allowed_project_path or target_app_path)

	if not _is_within(target_app_path, allowed_project_path):
		frappe.throw(
			f"Target app path '{target_app_path}' is outside the allowed project path "
			f"'{allowed_project_path}'. Update AI Factory Settings before running Claude Code."
		)

	if not os.path.isdir(target_app_path):
		frappe.throw(f"Target app path does not exist: {target_app_path}")

	return {
		"bench_path": bench_path,
		"apps_path": apps_path,
		"target_app_name": target_app_name,
		"target_app_path": target_app_path,
		"allowed_project_path": allowed_project_path,
	}


def get_target_app_path(settings=None):
	"""Convenience accessor for just the target app path."""
	return get_target_paths(settings)["target_app_path"]


# Apps that must never become an AI Factory execution target, regardless of
# what a CEO Command's project_app is set to — Claude's own prompt already
# says "do not modify frappe, erpnext, or other apps"; this enforces the same
# rule at the path-resolution layer too (defense in depth, not a new policy).
#
# 15.2.3 — Allow Factory Core Self-Development: ai_factory is allowed
# temporarily for Phase 2 self-development automation. Re-enable stricter
# Factory Core restrictions after automation roadmap completion. frappe and
# erpnext remain permanently reserved — this does not touch either of them,
# and no other safety rule (blocked-command list, enable_real_development
# gate, execution locking, project-app-name validation, path-traversal
# checks) is affected by this change.
CORE_APPS_NEVER_TARGETABLE = {"frappe", "erpnext"}


def get_target_paths_for_app(app_name, settings=None):
	"""Like get_target_paths(), but resolves the target app path from an
	explicit app_name (an AI Command's project_app) instead of always reading
	the global AI Factory Settings.target_app_name — so a command's Claude
	Code run / file capture actually operates on the app the CEO picked for
	THAT command (including one just created via "+ Create New App"), not
	always whichever app is configured centrally. Falls back to
	get_target_paths(settings) when app_name is falsy, so every call site with
	no command-specific app (or an old AI Command from before project_app
	existed) keeps its exact previous behavior."""
	if not app_name:
		return get_target_paths(settings)

	settings = settings or get_settings()

	if app_name in CORE_APPS_NEVER_TARGETABLE:
		frappe.throw(f"'{app_name}' cannot be used as an AI Factory target app.")

	bench_path = os.path.realpath(settings.bench_path or get_bench_path())
	apps_path = os.path.realpath(settings.apps_path or os.path.join(bench_path, "apps"))
	target_app_path = os.path.realpath(os.path.join(apps_path, app_name))

	if not _is_within(target_app_path, apps_path):
		frappe.throw(f"Target app path '{target_app_path}' is outside the bench apps directory.")

	if not os.path.isdir(target_app_path):
		frappe.throw(f"Target app path does not exist: {target_app_path}")

	return {
		"bench_path": bench_path,
		"apps_path": apps_path,
		"target_app_name": app_name,
		"target_app_path": target_app_path,
		"allowed_project_path": target_app_path,
	}


def ensure_path_is_safe(path):
	"""Throw unless `path` exists and sits inside the configured allowed_project_path."""
	settings = get_settings()
	allowed = os.path.realpath(settings.allowed_project_path or get_target_app_path(settings))
	real_path = os.path.realpath(path)

	if not _is_within(real_path, allowed):
		frappe.throw(f"Path '{real_path}' is outside the allowed project path '{allowed}'")

	if not os.path.isdir(real_path):
		frappe.throw(f"Path does not exist: {real_path}")

	return real_path


def _command_executable(command):
	"""First token of a command string/argv list — logging only, never used
	for the actual safety match (that still scans the whole command text)."""
	if isinstance(command, (list, tuple)):
		return str(command[0]) if command else "(empty)"
	try:
		parts = shlex.split(command or "")
	except ValueError:
		parts = (command or "").split()
	return parts[0] if parts else "(empty)"


def _find_blocked_pattern(command_text):
	"""Pure lookup: return the first blocked pattern found in command_text, or
	None. No throwing, no logging — safe to use for self-tests/introspection
	(see the "Safety blocks enabled" check in _compute_mvp_readiness) without
	tripping frappe.throw's side effect of queuing a user-facing message even
	when the caller catches the resulting exception."""
	lowered = (command_text or "").lower()
	for pattern in BLOCKED_COMMAND_PATTERNS:
		if pattern in lowered:
			return pattern
	return None


def validate_safe_command(command):
	"""Reject empty or dangerous commands (Security Rules 3 & 4).

	`command` must be the literal command string or argv list about to be
	handed to subprocess.run/Popen (e.g. AI Factory Settings.test_command, or
	[claude_cmd, ...]) — the thing that will actually execute. Never call this
	on free-text CEO input, the AI CTO plan, prompt templates, markdown/audit
	reports, or log output: those legitimately quote these same blocked
	phrases (e.g. the plan's own "Safety Rules" section) and would otherwise
	false-positive block every run without ever running a shell command.
	"""
	command_text = " ".join(str(part) for part in command) if isinstance(command, (list, tuple)) else (command or "")
	executable = _command_executable(command)

	if not command_text.strip():
		_safety_logger.warning("Command blocked | executable=%s reason=empty-command", executable)
		frappe.throw("Command text cannot be empty")

	matched = _find_blocked_pattern(command_text)
	if matched:
		_safety_logger.warning("Command blocked | executable=%s rule=%r command=%r", executable, matched, command_text)
		frappe.throw(f"Command blocked by AI Factory safety rules (matched: '{matched}')")

	_safety_logger.info("Command validated | executable=%s command=%r", executable, command_text)
	return True


def run_process(command_args, cwd, timeout_seconds, input_text=None):
	"""Run an argv list (never shell=True) and capture output. Never raises for
	normal failures/timeouts — callers inspect the returned dict. input_text,
	if given, is written to the child's stdin and closed (used only for
	ensure_project_app's non-interactive `bench new-app` call below) — every
	other caller omits it and the child just inherits the parent's stdin
	exactly as before."""
	if not os.path.isdir(cwd):
		frappe.throw(f"Working directory does not exist: {cwd}")

	try:
		completed = subprocess.run(
			command_args,
			cwd=cwd,
			input=input_text,
			capture_output=True,
			text=True,
			timeout=timeout_seconds,
			shell=False,
		)
		return {
			"returncode": completed.returncode,
			"stdout": completed.stdout or "",
			"stderr": completed.stderr or "",
			"timed_out": False,
		}
	except subprocess.TimeoutExpired as e:
		return {
			"returncode": None,
			"stdout": e.stdout or "",
			"stderr": e.stderr or "",
			"timed_out": True,
		}
	except FileNotFoundError as e:
		return {
			"returncode": -1,
			"stdout": "",
			"stderr": f"Command not found: {e}",
			"timed_out": False,
		}


def trim_log(text, max_chars=None):
	"""Cap log text at AI Factory Settings.max_log_chars to keep Long Text fields sane."""
	if max_chars is None:
		max_chars = cint(get_settings().max_log_chars) or 50000

	if text and len(text) > max_chars:
		removed = len(text) - max_chars
		return text[:max_chars] + f"\n\n... [truncated, {removed} more characters]"
	return text or ""


def run_safe_process(command_args, cwd, timeout_seconds, step_name, ai_command):
	"""Run a command to completion (no live streaming), trim + log its captured
	output to the given step, return the raw result. Still used for quick, one-shot
	commands (git status/diff, `which`) — long-running steps use stream_process."""
	result = run_process(command_args, cwd=cwd, timeout_seconds=timeout_seconds)

	output = trim_log((result.get("stdout") or "").strip())
	error_output = trim_log((result.get("stderr") or "").strip())
	log_message = output or "(no stdout)"
	if error_output:
		log_message += f"\n\n[stderr]\n{error_output}"
	append_log(ai_command, step_name, log_message)

	return result


def get_git_status(target_path):
	"""Run the configured git_status_command inside target_path. Never mutates the repo."""
	settings = get_settings()
	command_text = (settings.git_status_command or "git status --short").strip()
	validate_safe_command(command_text)

	result = run_process(
		shlex.split(command_text), cwd=target_path, timeout_seconds=cint(settings.command_timeout_seconds) or 900
	)
	output = (result.get("stdout") or "").strip()
	if result.get("stderr"):
		output = f"{output}\n\n[stderr]\n{result['stderr'].strip()}".strip()
	return trim_log(output, cint(settings.max_log_chars) or 50000)


def get_git_diff_summary(target_path):
	"""Run the configured git_diff_command inside target_path. Never mutates the repo."""
	settings = get_settings()
	command_text = (settings.git_diff_command or "git diff --stat").strip()
	validate_safe_command(command_text)

	result = run_process(
		shlex.split(command_text), cwd=target_path, timeout_seconds=cint(settings.command_timeout_seconds) or 900
	)
	output = (result.get("stdout") or "").strip()
	if result.get("stderr"):
		output = f"{output}\n\n[stderr]\n{result['stderr'].strip()}".strip()
	return trim_log(output, cint(settings.max_log_chars) or 50000)


# ---------------------------------------------------------------------------
# 15.0.5: New App Onboarding — Command Center "+ Create New App"
# ---------------------------------------------------------------------------

PROJECT_APP_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

# frappe.utils.boilerplate._get_user_inputs() prompts interactively (App
# Title/Description/Publisher/Email/License/GitHub-workflow) — with no TTY
# attached to a background worker or web request, those prompts would abort
# on the first EOF. These are canned, non-secret defaults fed on stdin, in
# the exact order/count that function currently prompts in, so `bench
# new-app` can complete unattended. A blank line accepts that prompt's own
# default (App Title, App License, GitHub Workflow); the rest need real text.
NEW_APP_BOILERPLATE_ANSWERS = (
	"\n"  # App Title -> accept the title bench derives from the app name
	"Created by the AI Factory Runtime.\n"  # App Description
	"AI Factory\n"  # App Publisher
	"ai-factory@example.com\n"  # App Email
	"\n"  # App License -> accept default (mit)
	"\n"  # Create GitHub Workflow action for unittests -> accept default (No)
)


def validate_project_app_name(app_name):
	"""Validate a user-supplied new-app name (Command Center's "+ Create New
	App" field): required, lowercase snake_case, starts with a letter, only
	letters/digits/underscores. Raises a short, friendly, user-facing error —
	never a raw regex/traceback — on anything else."""
	app_name = (app_name or "").strip()

	if not app_name:
		frappe.throw("New App Name is required.")

	if not PROJECT_APP_NAME_PATTERN.match(app_name):
		frappe.throw(
			"New App Name must be lowercase snake_case: start with a letter, and use only "
			"lowercase letters, numbers, and underscores (e.g. my_custom_app)."
		)

	return app_name


def _upsert_project_app_registry(app_name, app_path, created_by_ai_factory):
	"""Create/update the AI Factory Project App registry record for app_name.
	A no-op if the registry doctype isn't installed — the app check/create
	flow itself never depends on this record existing."""
	if not frappe.db.exists("DocType", "AI Factory Project App"):
		return None

	def _write():
		if frappe.db.exists("AI Factory Project App", app_name):
			doc = frappe.get_doc("AI Factory Project App", app_name)
		else:
			doc = frappe.new_doc("AI Factory Project App")
			doc.app_name = app_name
			doc.created_by_ai_factory = 1 if created_by_ai_factory else 0

		doc.app_path = app_path
		doc.runtime_enabled = 1
		doc.last_checked_at = now_datetime()
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		return doc.name

	return run_with_deadlock_retry(_write)


def ensure_project_app(app_name):
	"""Resolve app_name (an AI Command's project_app) to a usable AI Factory
	target app: reuse it if a directory for it already exists under the
	configured apps_path, otherwise create it with a single controlled `bench
	new-app <app_name>` call (argv list, never shell=True — Security Rules 3 &
	4, exactly like every other runtime subprocess). Never overwrites an
	existing app, never deletes anything, and only ever runs that one
	sanctioned bench subcommand. Upserts the AI Factory Project App registry
	either way and returns a dict describing the outcome; callers are
	responsible for their own audit-log entry once they have an ai_command to
	attach it to (see api.create_ai_command)."""
	app_name = validate_project_app_name(app_name)

	if app_name in CORE_APPS_NEVER_TARGETABLE:
		frappe.throw(f"'{app_name}' is a reserved app name and cannot be used as an AI Factory project app.")

	settings = get_settings()
	bench_path = os.path.realpath(settings.bench_path or get_bench_path())
	apps_path = os.path.realpath(settings.apps_path or os.path.join(bench_path, "apps"))
	app_path = os.path.join(apps_path, app_name)

	already_existed = os.path.isdir(app_path)
	created = False

	if already_existed:
		message = f"App '{app_name}' already exists. Using existing app."
	else:
		command_args = ["bench", "new-app", app_name]
		validate_safe_command(command_args)

		timeout_seconds = cint(settings.command_timeout_seconds) or 900
		result = run_process(command_args, cwd=bench_path, timeout_seconds=timeout_seconds, input_text=NEW_APP_BOILERPLATE_ANSWERS)

		if result.get("timed_out"):
			frappe.throw(f"Creating app '{app_name}' timed out. Check the bench manually before retrying.")

		if result.get("returncode") != 0 or not os.path.isdir(app_path):
			error_output = ((result.get("stderr") or "") + "\n" + (result.get("stdout") or "")).strip()
			frappe.log_error(title="AI Factory New App Failed", message=error_output[:4000])
			frappe.throw(f"Could not create app '{app_name}'. See server logs for details.")

		created = True
		message = f"App '{app_name}' created."

	_upsert_project_app_registry(app_name, app_path, created_by_ai_factory=created)

	return {
		"app_name": app_name,
		"app_path": app_path,
		"created": created,
		"already_existed": already_existed,
		"message": message,
	}


def get_linked_project_apps(project_app):
	"""Return every AI Factory Project App Link row for project_app (15.3.2),
	as a list of {"app_name", "role"} dicts in creation order. Empty list if
	the link doctype isn't installed or no links exist — never throws, since
	having no linked apps is the normal case for a single-app project."""
	if not frappe.db.exists("DocType", "AI Factory Project App Link"):
		return []

	return frappe.get_all(
		"AI Factory Project App Link",
		filters={"project_app": project_app},
		fields=["app_name", "role"],
		order_by="creation asc",
	)


def resolve_project_environment(project_app):
	"""15.3.2 — Project Environment & App Mapping. Resolve project_app (an AI
	Factory Project App registry record's name, i.e. an AI Command's
	project_app) to a concrete environment, site, and set of bench apps.

	Purely a reader: never creates an app, never runs a bench command, and
	never writes to the registry — that remains ensure_project_app's job, and
	this function does not call it or change its behavior in any way. Falls
	back to sensible defaults when project_app has no registry record yet
	(mirroring get_settings()/get_target_paths_for_app's own fallback style),
	so it's safe to call for any app name a caller already has.

	Returns a dict:
	  project_app, environment, status, site_name, app_path, bench_path,
	  apps_path, apps (project_app's own app_name plus every linked app's
	  app_name, de-duplicated, primary app first), linked_apps (the raw
	  AI Factory Project App Link rows: app_name + role)."""
	project_app = (project_app or "").strip()
	if not project_app:
		frappe.throw("project_app is required to resolve its environment.")

	settings = get_settings()
	bench_path = os.path.realpath(settings.bench_path or get_bench_path())
	apps_path = os.path.realpath(settings.apps_path or os.path.join(bench_path, "apps"))

	registry = None
	if frappe.db.exists("AI Factory Project App", project_app):
		registry = frappe.get_doc("AI Factory Project App", project_app)

	environment = (registry.environment if registry else None) or "Development"
	status = (registry.status if registry else None) or "Active"
	site_name = (registry.site_name if registry else None) or settings.get("site_name") or detect_site_name()
	app_path = (registry.app_path if registry else None) or os.path.join(apps_path, project_app)

	linked_apps = get_linked_project_apps(project_app)
	apps = [project_app]
	for row in linked_apps:
		if row["app_name"] not in apps:
			apps.append(row["app_name"])

	return {
		"project_app": project_app,
		"environment": environment,
		"status": status,
		"site_name": site_name,
		"app_path": app_path,
		"bench_path": bench_path,
		"apps_path": apps_path,
		"apps": apps,
		"linked_apps": linked_apps,
	}


def get_effective_settings(project_app=None, settings=None):
	"""15.3.3 — Project Settings & Runtime Configuration. Resolve AI Factory
	Settings for one project, layering any AI Factory Project App override
	fields (PROJECT_SETTINGS_VALUE_OVERRIDES, PROJECT_SETTINGS_TRISTATE_OVERRIDES,
	site_name) on top of the factory-wide defaults, so different projects
	(e.g. a customer project vs. internal factory development) can run with
	different safety/execution defaults instead of every project always
	sharing one global AI Factory Settings record.

	Override resolution order (Acceptance Criteria — documented here, the
	only place it's implemented): a project's override field wins whenever
	it is explicitly set (a non-blank Data value, a non-zero Int, or
	Enabled/Disabled for a tri-state Select); an unset/blank override always
	falls back to the matching AI Factory Settings field — identical to
	today's behavior whenever project_app is falsy, has no registry row, or
	sets no overrides at all. site_name follows this same rule (already
	introduced in 15.3.2 via resolve_project_environment; applied here too so
	every effective-settings consumer sees one consistent value).

	Returns a frappe._dict snapshot, never the live AI Factory Settings
	document, so resolving one project's overrides can never mutate the
	shared global singleton that other projects/executions also read."""
	settings = settings or get_settings()
	effective = frappe._dict(settings.as_dict())

	project_app = (project_app or "").strip()
	if not project_app or not frappe.db.exists("AI Factory Project App", project_app):
		return effective

	registry = frappe.get_doc("AI Factory Project App", project_app)

	if registry.get("site_name"):
		effective.site_name = registry.site_name

	for override_field, target_field in PROJECT_SETTINGS_VALUE_OVERRIDES:
		value = registry.get(override_field)
		if override_field == "override_command_timeout_seconds":
			if cint(value):
				effective[target_field] = cint(value)
			continue
		if value:
			effective[target_field] = value

	for override_field, target_field in PROJECT_SETTINGS_TRISTATE_OVERRIDES.items():
		value = registry.get(override_field)
		if value == "Enabled":
			effective[target_field] = 1
		elif value == "Disabled":
			effective[target_field] = 0

	return effective


def publish_update(ai_command):
	"""Push the latest dashboard snapshot for ai_command over realtime."""
	data = get_dashboard_data(ai_command)
	frappe.publish_realtime("ai_factory_update", data)
	return data


def _safe_create_memory_from_execution(ai_command):
	"""15.1.4: best-effort "remember how this execution went" hook, called
	right before the audit report is (re)generated so the report's Agent
	Memory section reflects whatever was just created. Own try/except,
	independent of the report generation that follows — a memory-creation
	problem must never block the audit report, and vice versa.
	create_memory_from_execution is already internally defensive (never
	raises), so this is a second, redundant safety net rather than the only
	one."""
	try:
		create_memory_from_execution(ai_command)
	except Exception:
		frappe.log_error(title="AI Factory Execution Memory Failed", message=traceback.format_exc()[:4000])


def _safe_create_handoff_from_execution(ai_command):
	"""15.1.7: best-effort Deployment Agent -> Knowledge Engineer handoff at
	the execution finish line (spec section 5D) — own try/except, independent
	of memory creation and report generation, since a handoff-creation
	problem must never block either. create_execution_finish_handoff is
	already internally defensive (never raises), so this is a second,
	redundant safety net, matching _safe_create_memory_from_execution."""
	try:
		create_execution_finish_handoff(ai_command)
	except Exception:
		frappe.log_error(title="AI Factory Execution Handoff Failed", message=traceback.format_exc()[:4000])


def _safe_generate_audit_report(ai_command):
	"""15.0.17: generate (or refresh) the runtime audit report at every
	execution finish line — success, failure, or cancel — instead of only on
	an explicit "Generate Audit Report" click. Wrapped so a report-generation
	problem can never itself break (or re-fail) an otherwise-already-finished
	execution; generate_runtime_audit_report is still directly callable on
	its own for an on-demand refresh.

	15.1.4: also (re)creates this execution's Agent Memory record first (see
	_safe_create_memory_from_execution), so the report generated right after
	can accurately show whether a memory was created.

	15.1.7: also (re)creates this execution's Deployment Agent -> Knowledge
	Engineer handoff (see _safe_create_handoff_from_execution) before the
	report, so the report's Agent Handoffs section reflects it too."""
	_safe_create_memory_from_execution(ai_command)
	_safe_create_handoff_from_execution(ai_command)
	try:
		generate_runtime_audit_report(ai_command)
	except Exception:
		frappe.log_error(title="AI Factory Auto Audit Report Failed", message=traceback.format_exc()[:4000])


def create_audit_log(ai_command, event_type, event_message, event_details=None, step_name=None, status=None):
	"""Record one entry in the AI Runtime Audit Log timeline. Never raises —
	audit logging must never be able to break the pipeline it's observing.

	Skips the insert if a row already representing the same state — same
	command/step/status (plus event_type/event_message to avoid conflating two
	genuinely different events that happen to share a step+status) — was
	logged within AUDIT_LOG_DEDUP_WINDOW_SECONDS, and instead refreshes that
	row's event_details in place — callers like update_step() can legitimately
	fire the same transition twice in quick succession (e.g. a caller retried
	after a transient DB error, or two near-simultaneous dashboard polls raced
	the same write), and that should update the existing timeline row rather
	than insert a second identical one. The row's original timestamp is left
	untouched so it keeps its original position in the chronological display."""
	try:
		event_message = (event_message or "")[:140]

		duplicate = frappe.get_all(
			"AI Runtime Audit Log",
			filters={
				"ai_command": ai_command,
				"event_type": event_type,
				"event_message": event_message,
				"step_name": step_name,
				"status": status,
				"timestamp": [">=", now_datetime() - timedelta(seconds=AUDIT_LOG_DEDUP_WINDOW_SECONDS)],
			},
			fields=["name", "event_details"],
			limit=1,
		)
		if duplicate:
			if event_details and event_details != duplicate[0].event_details:

				def _update_existing():
					frappe.db.set_value("AI Runtime Audit Log", duplicate[0].name, "event_details", event_details)
					frappe.db.commit()

				run_with_deadlock_retry(_update_existing)
			return duplicate[0].name

		def _insert():
			doc = frappe.new_doc("AI Runtime Audit Log")
			doc.ai_command = ai_command
			doc.event_type = event_type
			doc.event_message = event_message
			doc.event_details = event_details
			doc.actor = frappe.session.user
			doc.timestamp = now_datetime()
			doc.step_name = step_name
			doc.status = status
			doc.insert(ignore_permissions=True)
			frappe.db.commit()
			return doc.name

		return run_with_deadlock_retry(_insert)
	except Exception:
		frappe.log_error(title="AI Factory Audit Log Failed", message=traceback.format_exc()[:4000])
		return None


def update_step(
	ai_command, step_name, status=None, progress=None, message=None, append_log=True, exit_code=None, error_summary=None
):
	"""Update an AI Execution Step's status/progress/message, optionally appending
	a timestamped line to its log_output, then publish a realtime update.

	Also maintains duration_seconds (from started_at to completed_at/now), is_live
	(cleared on any terminal status), has_error (set when status=Failed), exit_code,
	and error_summary. Creates a Step Started/Completed/Failed audit log entry
	whenever status actually transitions to one of those three values.
	"""
	def _write():
		matches = frappe.get_all(
			"AI Execution Step",
			filters={"ai_command": ai_command, "step_name": step_name},
			fields=["name"],
			order_by="creation desc",
			limit=1,
		)
		if not matches:
			frappe.throw(f"No AI Execution Step found for step_name={step_name} under {ai_command}")

		step_doc = frappe.get_doc("AI Execution Step", matches[0].name)
		previous_status = step_doc.status

		if status:
			step_doc.status = status
			if status == "Running" and not step_doc.started_at:
				step_doc.started_at = now_datetime()
			if status in ("Completed", "Failed", "Skipped", "Warning"):
				step_doc.completed_at = now_datetime()
				step_doc.is_live = 0
			if status == "Failed":
				step_doc.has_error = 1
			elif status in ("Completed", "Warning"):
				# A later successful retry should clear a stale error flag from an
				# earlier failed attempt of this same step. Warning is a
				# non-blocking outcome (e.g. Workspace Validation with
				# enforce_workspace_validation disabled) — not the same as
				# has_error, which is reserved for a genuine blocking failure.
				step_doc.has_error = 0

		if progress is not None:
			step_doc.progress = cint(progress)

		if exit_code is not None:
			step_doc.exit_code = cint(exit_code)

		if error_summary is not None:
			step_doc.error_summary = error_summary[:140] if error_summary else error_summary

		if message is not None:
			step_doc.current_message = message
			if append_log:
				timestamp = now_datetime().strftime("%Y-%m-%d %H:%M:%S")
				log_line = f"[{timestamp}] {message}"
				step_doc.log_output = f"{step_doc.log_output}\n{log_line}" if step_doc.log_output else log_line

		if step_doc.started_at:
			end = step_doc.completed_at or now_datetime()
			step_doc.duration_seconds = max(int((get_datetime(end) - get_datetime(step_doc.started_at)).total_seconds()), 0)

		step_doc.save(ignore_permissions=True)
		frappe.db.commit()
		return step_doc.name, previous_status

	# Retried as one unit: on a deadlock the transaction never committed, so a
	# fresh fetch + the same mutations + save is safe to redo from scratch.
	step_doc_name, previous_status = run_with_deadlock_retry(_write)

	if status and status != previous_status and status in ("Running", "Completed", "Failed"):
		event_type = {"Running": "Step Started", "Completed": "Step Completed", "Failed": "Step Failed"}[status]
		create_audit_log(ai_command, event_type, f"{step_name}: {status}", step_name=step_name, status=status)

	publish_update(ai_command)

	return step_doc_name


def append_log(ai_command, step_name, message):
	"""Append a raw log line to a step without necessarily changing its status."""
	return update_step(ai_command, step_name, message=message, append_log=True)


def append_live_log(ai_command, step_name, line, progress=None):
	"""Append one or more already-produced log lines to a step during streaming.

	Lighter than update_step: a single fetch/save/publish cycle that also bumps
	log_line_count, last_log_at, and is_live=1, optionally setting progress in the
	same write. The caller (stream_process) controls batching/frequency so we don't
	flood realtime with one event per process output line.
	"""
	def _write():
		matches = frappe.get_all(
			"AI Execution Step",
			filters={"ai_command": ai_command, "step_name": step_name},
			fields=["name"],
			order_by="creation desc",
			limit=1,
		)
		if not matches:
			return None

		step_doc = frappe.get_doc("AI Execution Step", matches[0].name)
		max_chars = cint(frappe.db.get_single_value("AI Factory Settings", "max_log_chars")) or 50000

		new_lines = (line or "").split("\n")
		appended = "\n".join(new_lines)

		step_doc.log_output = trim_log(f"{step_doc.log_output}\n{appended}" if step_doc.log_output else appended, max_chars)
		step_doc.log_line_count = cint(step_doc.log_line_count) + len(new_lines)
		step_doc.last_log_at = now_datetime()
		step_doc.is_live = 1
		if progress is not None:
			step_doc.progress = cint(progress)

		step_doc.save(ignore_permissions=True)
		frappe.db.commit()
		return step_doc.name

	# Called very frequently while a subprocess streams output — the most
	# likely place to collide with a concurrent write to the same step/command.
	step_doc_name = run_with_deadlock_retry(_write)
	if not step_doc_name:
		return None

	publish_update(ai_command)

	return step_doc_name


def update_step_duration(ai_command, step_name):
	"""Recompute and save duration_seconds for a step from started_at/completed_at (or now)."""
	matches = frappe.get_all(
		"AI Execution Step",
		filters={"ai_command": ai_command, "step_name": step_name},
		fields=["name"],
		order_by="creation desc",
		limit=1,
	)
	if not matches:
		return None

	def _write():
		step_doc = frappe.get_doc("AI Execution Step", matches[0].name)
		if step_doc.started_at:
			end = step_doc.completed_at or now_datetime()
			step_doc.duration_seconds = max(int((get_datetime(end) - get_datetime(step_doc.started_at)).total_seconds()), 0)
			step_doc.save(ignore_permissions=True)
			frappe.db.commit()
		return step_doc.name

	return run_with_deadlock_retry(_write)


def set_command_status(ai_command, status):
	"""Set AI Command.status directly and publish the update."""

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		command.status = status
		command.save(ignore_permissions=True)
		frappe.db.commit()
		return command.name

	name = run_with_deadlock_retry(_write)
	publish_update(ai_command)
	return name


def safe_update_command(ai_command, values):
	"""Update multiple fields on AI Command in one save (ignore_permissions), commit, and publish."""

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		for fieldname, value in (values or {}).items():
			command.set(fieldname, value)
		command.save(ignore_permissions=True)
		frappe.db.commit()
		return command.name

	name = run_with_deadlock_retry(_write)
	publish_update(ai_command)
	return name


def append_command_result(ai_command, fieldname, text):
	"""Append a timestamped entry to a Long Text result field on AI Command
	(files_changed, git_diff_summary, test_result, build_result, migrate_result)."""

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		timestamp = now_datetime().strftime("%Y-%m-%d %H:%M:%S")
		entry = f"[{timestamp}]\n{text if text is not None else '(empty)'}"
		existing = command.get(fieldname) or ""
		command.set(fieldname, f"{existing}\n\n{entry}".strip() if existing else entry)
		command.save(ignore_permissions=True)
		frappe.db.commit()
		return command.name

	name = run_with_deadlock_retry(_write)
	publish_update(ai_command)
	return name


def _short(text, limit=800):
	if not text:
		return "(not run)"
	text = text.strip()
	return text if len(text) <= limit else text[:limit] + "\n... [see full log in step output]"


# ---------------------------------------------------------------------------
# Wave 5: execution locking + cancellation
# ---------------------------------------------------------------------------


EXECUTION_BUSY_MESSAGE = "Another AI Factory execution is currently running. Please wait or cancel the running execution."
RUNTIME_LOCK_ACTIVE_MESSAGE = "Execution could not start because the runtime lock is active. Please wait or cancel the running execution."


def check_execution_lock(ai_command=None):
	"""Return (allowed: bool, message: str|None). Never allows two runtime
	executions to update the same command — if ai_command itself already has
	is_running=1, that's blocked outright regardless of allow_parallel_executions
	(two background jobs writing the same AI Command row concurrently is a
	direct route to lost updates and DB deadlocks). Beyond that: if
	allow_parallel_executions=0, blocks whenever any OTHER AI Command has
	is_running=1; if enabled, allows up to max_parallel_executions concurrent
	runs across different commands."""
	settings = get_settings()
	running = frappe.get_all("AI Command", filters={"is_running": 1}, fields=["name"])

	if ai_command and any(r.name == ai_command for r in running):
		return False, EXECUTION_BUSY_MESSAGE

	other_running = [r.name for r in running if r.name != ai_command]

	if not cint(settings.allow_parallel_executions):
		if other_running:
			return False, EXECUTION_BUSY_MESSAGE
		return True, None

	max_parallel = cint(settings.max_parallel_executions) or 1
	if len(other_running) >= max_parallel:
		return False, f"Maximum parallel executions ({max_parallel}) reached."
	return True, None


def set_execution_lock(ai_command, is_running):
	"""Acquire/release the is_running lock for ai_command. Releasing also clears
	cancel_requested so a later fresh run on the same command doesn't inherit a
	stale cancel flag."""

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		command.is_running = 1 if is_running else 0
		if not is_running:
			command.cancel_requested = 0
		command.save(ignore_permissions=True)
		frappe.db.commit()
		return command.name

	return run_with_deadlock_retry(_write)


def should_cancel(ai_command):
	"""True if the user has requested cancellation for this command."""
	return bool(frappe.db.get_value("AI Command", ai_command, "cancel_requested"))


def stop_if_cancel_requested(ai_command, step_name):
	"""Cooperative cancellation checkpoint, called between pipeline stages (never
	mid-subprocess — a running Claude/Test/Build/Migrate call is always allowed to
	finish naturally). If cancellation was requested, mark the next step Skipped
	(it never started), finalize the command as cancelled, release the execution
	lock, and return True so the caller stops immediately."""
	if not should_cancel(ai_command):
		return False

	update_step(ai_command, step_name, status="Skipped", progress=0, message="Skipped — execution cancelled by user")

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		command.status = "Failed"
		command.is_running = 0
		command.cancel_requested = 0
		command.completed_at = now_datetime()
		command.final_result = f"Execution cancelled by user before {step_name} could start."
		command.requires_manual_review = 1
		command.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	update_step(ai_command, STEP_NAMES["result"], status="Failed", progress=100, message="Execution cancelled by user")

	create_audit_log(ai_command, "Execution Cancelled", f"Execution stopped before {step_name} started", step_name=step_name)

	publish_update(ai_command)
	_safe_generate_audit_report(ai_command)

	return True


# ---------------------------------------------------------------------------
# Wave 5: error summary + readiness + audit report helpers
# ---------------------------------------------------------------------------


def get_failed_step(ai_command):
	"""Return AI Command.failed_step if set, else the most recently Failed step's name."""
	failed_step = frappe.db.get_value("AI Command", ai_command, "failed_step")
	if failed_step:
		return failed_step

	failed = frappe.get_all(
		"AI Execution Step",
		filters={"ai_command": ai_command, "status": "Failed"},
		fields=["step_name"],
		order_by="modified desc",
		limit=1,
	)
	return failed[0].step_name if failed else None


def summarize_errors(ai_command):
	"""Return a concise dict describing the most relevant failure for this command:
	failed step, cause, suggested fix, and whether retry is allowed. None if the
	command hasn't failed."""
	failed_step_name = get_failed_step(ai_command)
	if not failed_step_name:
		return None

	step_matches = frappe.get_all(
		"AI Execution Step",
		filters={"ai_command": ai_command, "step_name": failed_step_name},
		fields=["name", "error_summary", "current_message", "exit_code", "retry_count", "can_retry"],
		order_by="creation desc",
		limit=1,
	)
	step = step_matches[0] if step_matches else frappe._dict()

	cause = step.get("error_summary") or step.get("current_message") or "Unknown error"
	suggested_fix = ERROR_SUGGESTIONS.get(failed_step_name, "Review the step log output for details.")

	settings = get_settings()
	retryable = failed_step_name in (
		STEP_NAMES["preflight"],
		STEP_NAMES["claude"],
		STEP_NAMES["file_capture"],
		STEP_NAMES["test"],
		STEP_NAMES["build"],
		STEP_NAMES["migrate"],
	)
	retry_allowed = bool(cint(settings.allow_retry_failed_step)) and retryable and bool(step.get("can_retry", 1))

	return {
		"failed_step": failed_step_name,
		"cause": cause,
		"suggested_fix": suggested_fix,
		"retry_allowed": retry_allowed,
		"exit_code": step.get("exit_code"),
		"retry_count": cint(step.get("retry_count")),
	}


def summarize_warnings(ai_command):
	"""15.4.7: return a concise dict describing a current non-blocking
	Workspace Validation warning for this command, or None if there isn't
	one. Deliberately independent of summarize_errors/get_failed_step — a
	command can have a warning_summary without ever having a failed_step, and
	the two are never both populated for the same command (a genuine blocking
	failure always takes the error_summary path instead — see
	mark_ready_for_frontend_testing)."""
	step_matches = frappe.get_all(
		"AI Execution Step",
		filters={"ai_command": ai_command, "step_name": STEP_NAMES["workspace_validate"], "status": "Warning"},
		fields=["error_summary", "current_message"],
		order_by="creation desc",
		limit=1,
	)
	if not step_matches:
		return None

	step = step_matches[0]
	return {
		"step": STEP_NAMES["workspace_validate"],
		"cause": step.get("error_summary") or step.get("current_message") or "Workspace validation failed",
		"suggested_fix": (
			"Review the listed Workspace items in the Workspace Validation step log and Runtime Audit, "
			"then re-run Workspace Synchronization/Validation once corrected. Enforce Workspace Validation "
			"is currently disabled, so this did not block the build."
		),
	}


def _compute_mvp_readiness():
	"""Static/lightweight readiness checklist. Never actually runs the pipeline —
	only verifies the prerequisites each stage needs to have a chance of working,
	so this stays a fast, side-effect-free button click."""
	settings = get_settings()
	bench_path = settings.get("bench_path") or get_bench_path()

	system_checks = []
	execution_checks = []

	def add(bucket, label, ok, message):
		bucket.append({"label": label, "ok": bool(ok), "message": message})

	add(system_checks, "AI Factory Settings exists", True, "Settings singleton is available")

	bench_ok = bool(bench_path) and os.path.isdir(bench_path)
	add(system_checks, "Bench path valid", bench_ok, bench_path or "Not configured")

	target_ok = False
	target_path = None
	try:
		target_path = get_target_app_path(settings)
		target_ok = os.path.isdir(target_path)
	except Exception as e:
		target_path = str(e)
	add(system_checks, "Target app path valid", target_ok, target_path or "Not configured")

	claude_binary = settings.get("claude_code_command") or "claude"
	claude_which = run_process(["which", claude_binary], cwd=bench_path, timeout_seconds=15)
	claude_ok = claude_which.get("returncode") == 0
	add(system_checks, "Claude CLI available", claude_ok, claude_binary)

	bench_which = run_process(["which", "bench"], cwd=bench_path, timeout_seconds=15)
	bench_cmd_ok = bench_which.get("returncode") == 0
	add(system_checks, "Bench command available", bench_cmd_ok, "bench")

	site_name = settings.get("site_name") or detect_site_name()
	add(system_checks, "Site name configured/detected", bool(site_name), site_name or "Not detected")

	realtime_ok = bool(frappe.conf.get("redis_socketio") or frappe.conf.get("socketio_port"))
	add(
		system_checks,
		"Realtime dashboard available",
		realtime_ok,
		"redis_socketio configured" if realtime_ok else "socketio config not found",
	)

	add(system_checks, "Test command configured", bool(settings.get("test_command")), settings.get("test_command") or "Not configured")

	# Pure introspection — _find_blocked_pattern never throws/logs, so this
	# never triggers a real safety block or leaks a message to the caller of
	# "Check MVP Readiness" (validate_safe_command's frappe.throw queues a
	# user-facing message the moment it's called, even if the exception is
	# then caught — so it must never be exercised just to self-test here).
	safety_ok = _find_blocked_pattern("rm -rf test") == "rm -rf"
	add(system_checks, "Safety blocks enabled", safety_ok, f"{len(BLOCKED_COMMAND_PATTERNS)} blocked patterns active")

	add(
		system_checks,
		"Parallel execution lock active",
		True,
		"Single execution enforced"
		if not cint(settings.allow_parallel_executions)
		else f"Up to {cint(settings.max_parallel_executions) or 1} parallel",
	)

	add(execution_checks, "Can create AI Command", frappe.db.exists("DocType", "AI Command"), "AI Command doctype available")
	add(
		execution_checks,
		"Can generate AI CTO Plan",
		bool(settings.get("target_app_name")) and bool(settings.get("test_command")),
		"Settings sufficient to draft a plan",
	)
	add(execution_checks, "Can run preflight", claude_ok and bench_cmd_ok, "Claude CLI + bench both resolve")

	step_meta = frappe.get_meta("AI Execution Step")
	step_fields_ok = all(step_meta.has_field(f) for f in ("is_live", "log_line_count", "last_log_at"))
	add(execution_checks, "Can stream logs", step_fields_ok, "Streaming fields present on AI Execution Step")

	git_ok = bool(target_path) and os.path.isdir(os.path.join(target_path, ".git"))
	add(execution_checks, "Can capture file changes", git_ok, ".git found in target app path" if git_ok else "Target app path is not a git repo")

	add(execution_checks, "Can run tests", bool(settings.get("test_command")), settings.get("test_command") or "Not configured")
	add(
		execution_checks,
		"Can generate frontend checklist",
		frappe.db.exists("DocType", "AI Frontend Validation Item"),
		"AI Frontend Validation Item doctype available",
	)
	add(
		execution_checks,
		"Can mark frontend validation",
		frappe.db.exists("DocType", "AI Frontend Validation Item"),
		"AI Frontend Validation Item doctype available",
	)
	add(
		execution_checks,
		"Can record audit logs",
		frappe.db.exists("DocType", "AI Runtime Audit Log"),
		"AI Runtime Audit Log doctype available",
	)

	all_checks = system_checks + execution_checks
	score = round(100 * sum(1 for c in all_checks if c["ok"]) / len(all_checks), 1) if all_checks else 0

	return {"system_checks": system_checks, "execution_checks": execution_checks, "readiness_score": score}


def calculate_readiness_score(ai_command):
	"""Compute the current MVP readiness score and save it onto AI Command.readiness_score."""
	result = _compute_mvp_readiness()

	def _write():
		frappe.db.set_value("AI Command", ai_command, "readiness_score", result["readiness_score"])
		frappe.db.commit()

	run_with_deadlock_retry(_write)
	return result["readiness_score"]


def create_default_validation_items(ai_command):
	"""Create the standard (15.0.16: 5-item) checklist as AI Frontend Validation
	Item records. Idempotent — clears prior items for this command first so
	regenerating the plan doesn't duplicate the checklist. Always exactly
	DEFAULT_VALIDATION_ITEMS — no plan-derived extras — so the checklist stays
	at its fixed, capped length."""
	frappe.db.delete("AI Frontend Validation Item", {"ai_command": ai_command})

	items = list(DEFAULT_VALIDATION_ITEMS)

	for idx, item in enumerate(items, start=1):
		doc = frappe.new_doc("AI Frontend Validation Item")
		doc.ai_command = ai_command
		doc.sequence = idx
		doc.item_title = item["item_title"]
		doc.item_description = item.get("item_description")
		doc.insert(ignore_permissions=True)

	frappe.db.commit()
	return len(items)


def _recalculate_frontend_validation_status(ai_command):
	"""Recompute AI Command.frontend_validation_status from its checklist items:
	any Failed -> Failed; else any Blocked -> Blocked; else any Passed/Skipped ->
	In Progress; else Not Started.

	15.0.16: this never reaches "Passed" on its own, even once every item is
	checked off — the final status only becomes Passed when a human explicitly
	clicks "Mark Frontend Passed" (mark_frontend_validation), never as a side
	effect of finishing the checklist."""
	items = frappe.get_all("AI Frontend Validation Item", filters={"ai_command": ai_command}, fields=["status"])
	statuses = [i.status for i in items]

	if not statuses:
		new_status = "Not Started"
	elif any(s == "Failed" for s in statuses):
		new_status = "Failed"
	elif any(s == "Blocked" for s in statuses):
		new_status = "Blocked"
	elif any(s in ("Passed", "Skipped") for s in statuses):
		new_status = "In Progress"
	else:
		new_status = "Not Started"

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		command.frontend_validation_status = new_status
		command.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	_update_final_result_message_for_validation(ai_command, new_status)

	return new_status


def _update_final_result_message_for_validation(ai_command, status):
	message = FRONTEND_STATUS_MESSAGES.get(status)
	if not message:
		return
	update_step(ai_command, STEP_NAMES["result"], message=message, append_log=True)


def update_command_runtime_health(ai_command, status, message):
	"""Save the latest runtime health snapshot onto the AI Command record. Called
	on every dashboard poll (via get_runtime_health) whenever the snapshot
	changes, so it's a frequent point of contention with the runtime engine
	writing the same row — retried the same way as every other AI Command write."""

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		command.runtime_health_status = status
		command.last_runtime_message = (message or "")[:140]
		command.save(ignore_permissions=True)
		frappe.db.commit()
		return command.name

	return run_with_deadlock_retry(_write)


def summarize_step_logs(ai_command):
	"""Return a compact per-step summary: status, line count, last log line, duration."""
	steps = frappe.get_all(
		"AI Execution Step",
		filters={"ai_command": ai_command},
		fields=["step_name", "status", "log_line_count", "duration_seconds", "is_live", "has_error", "log_output"],
		order_by="creation asc",
	)
	summary = []
	for s in steps:
		last_line = ""
		if s.log_output:
			lines = [l for l in s.log_output.splitlines() if l.strip()]
			last_line = lines[-1] if lines else ""
		summary.append(
			{
				"step_name": s.step_name,
				"status": s.status,
				"log_line_count": cint(s.log_line_count),
				"duration_seconds": cint(s.duration_seconds),
				"is_live": cint(s.is_live),
				"has_error": cint(s.has_error),
				"last_log_line": last_line,
			}
		)
	return summary


def _looks_like_unsupported_flag(result):
	combined = f"{result.get('stdout') or ''} {result.get('stderr') or ''}".lower()
	if result.get("returncode") in (0, None):
		return False
	markers = ("unknown option", "unrecognized", "--print", "unknown argument")
	return any(marker in combined for marker in markers)


def _tail_lines(text, limit=100):
	"""Return the last `limit` lines of text, noting how many earlier lines were
	dropped. Safety cap for embedding raw process output in a failure report —
	the untruncated output still lives in the step's own log_output field."""
	if not text:
		return "(no output captured)"
	lines = text.splitlines()
	if len(lines) <= limit:
		return text
	dropped = len(lines) - limit
	return f"... [{dropped} earlier line(s) omitted — see step log for full output] ...\n" + "\n".join(lines[-limit:])


def _display_command(command_args, prompt_text):
	"""Render a subprocess argv list as a readable command line for diagnostics,
	swapping the (potentially huge) compiled prompt argument for its length
	instead of dumping the whole prompt into the command line too."""
	display_args = []
	for arg in command_args:
		display_args.append(f"<prompt: {len(prompt_text)} chars>" if arg == prompt_text else shlex.quote(str(arg)))
	return " ".join(display_args)


def _format_claude_failure_report(reason, result, command_args, prompt, cwd, agent_code, agent_name, prompt_template_used, compiled_prompt):
	"""Build the full Claude Code Agent failure diagnostic (exit code, the exact
	command/cwd, the selected agent, the prompt template + a compiled-prompt
	preview, and the last 100 lines of output) so a failed execution's audit
	timeline, Runtime Error section, Build Controller failure_reason, and Agent
	Memory error record all show the real underlying reason instead of just an
	exit code. Handed to _handle_failure unchanged by the caller — this only
	adds detail, it never suppresses or replaces the failure itself."""
	returncode = result.get("returncode")
	combined_output = f"{result.get('stdout') or ''}\n{result.get('stderr') or ''}".strip()

	return (
		f"{reason}\n\n"
		f"Return Code: {returncode if returncode is not None else '(timed out — process killed)'}\n"
		f"Command Executed: {_display_command(command_args, prompt)}\n"
		f"Working Directory: {cwd}\n"
		f"Selected Agent Code: {agent_code or '(none)'}\n"
		f"Selected Agent Name: {agent_name or '(none)'}\n"
		f"Prompt Template Used: {prompt_template_used or '(none — identity/permissions only)'}\n"
		f"Compiled Prompt Preview:\n{_short(compiled_prompt or prompt, 800)}\n\n"
		f"Last 100 lines of Claude Code output (stdout/stderr combined):\n{_tail_lines(combined_output, 100)}"
	)


def _handle_failure(ai_command, step_name, error_message):
	frappe.log_error(title="AI Factory Pipeline Failed", message=error_message[:4000])

	update_step(ai_command, step_name, status="Failed", message=error_message[:1900], error_summary=error_message[:140])
	update_step(
		ai_command,
		STEP_NAMES["result"],
		status="Failed",
		progress=100,
		message="Execution failed — see step logs for details",
	)

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		command.status = "Failed"
		command.completed_at = now_datetime()
		command.final_result = f"Failed at step: {step_name}\n\n{error_message}"
		command.failed_step = step_name
		command.error_summary = error_message[:1900]
		command.requires_manual_review = 1
		command.is_running = 0
		command.cancel_requested = 0
		command.save(ignore_permissions=True)
		frappe.db.commit()

	# This is the pipeline's normal failure-path lock release (is_running=0) —
	# retried so a transient deadlock here can never leave the lock stuck on.
	run_with_deadlock_retry(_write)

	update_command_runtime_health(ai_command, "Failed", f"Failed at step: {step_name}")
	create_audit_log(
		ai_command, "Runtime Error", f"Failed at {step_name}", event_details=error_message[:4000], step_name=step_name, status="Failed"
	)
	publish_update(ai_command)
	_safe_generate_audit_report(ai_command)


def _release_lock_on_unexpected_error(ai_command, error_message):
	"""Last-resort execution-lock release for a bug that escapes every per-stage
	try/except above (_handle_failure, stop_if_cancel_requested,
	mark_ready_for_frontend_testing all already release the lock on their own
	expected paths). Wrapped around the whole body of each background pipeline
	entry point so is_running can never be left stuck on regardless of where an
	unhandled exception originates."""
	frappe.log_error(title="AI Factory Unexpected Runtime Error", message=error_message[:4000])

	try:
		def _write():
			doc = frappe.get_doc("AI Command", ai_command)
			if not cint(doc.is_running):
				return False
			doc.status = "Failed"
			doc.is_running = 0
			doc.cancel_requested = 0
			doc.completed_at = now_datetime()
			doc.final_result = f"Execution stopped due to an unexpected runtime error.\n\n{error_message}"[:1900]
			doc.error_summary = error_message[:1900]
			doc.requires_manual_review = 1
			doc.save(ignore_permissions=True)
			frappe.db.commit()
			return True

		if run_with_deadlock_retry(_write):
			create_audit_log(
				ai_command,
				"Runtime Error",
				"Unexpected runtime error — execution lock released",
				event_details=error_message[:4000],
				status="Failed",
			)
			publish_update(ai_command)
			_safe_generate_audit_report(ai_command)
	except Exception:
		frappe.log_error(title="AI Factory Lock Release Failed", message=traceback.format_exc()[:4000])


def _finalize_success(ai_command):
	"""Wave 2 finalizer — kept for the legacy start_execution pipeline."""
	update_step(ai_command, STEP_NAMES["result"], status="Completed", progress=100, message="Execution completed")

	steps = frappe.get_all(
		"AI Execution Step",
		filters={"ai_command": ai_command},
		fields=["step_name", "status"],
		order_by="creation asc",
	)
	summary_lines = [f"- {s.step_name}: {s.status}" for s in steps]
	final_result = "AI Factory execution completed.\n\n" + "\n".join(summary_lines)

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		command.final_result = final_result
		command.status = "Completed"
		command.completed_at = now_datetime()
		command.is_running = 0
		command.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	publish_update(ai_command)


def _run_pipeline(ai_command):
	"""Wave 2 background job body: AI CTO Plan -> Claude Code -> Tests -> Final Result.
	Kept for backward compatibility with start_execution."""
	try:
		_run_pipeline_body(ai_command)
	except Exception:
		# Safety net only — every expected failure inside _run_pipeline_body
		# already releases the lock itself via _handle_failure. This only fires
		# for a genuinely unexpected bug in the glue code around those calls.
		_release_lock_on_unexpected_error(ai_command, traceback.format_exc())


def _run_pipeline_body(ai_command):
	try:
		create_cto_plan(ai_command)
	except Exception:
		_handle_failure(ai_command, STEP_NAMES["cto"], traceback.format_exc())
		return

	settings = get_settings()

	if cint(settings.enable_claude_execution):
		try:
			run_claude_code(ai_command)
		except Exception:
			_handle_failure(ai_command, STEP_NAMES["claude"], traceback.format_exc())
			return
	else:
		update_step(
			ai_command,
			STEP_NAMES["claude"],
			status="Skipped",
			progress=0,
			message="Claude execution disabled in settings",
		)

	if cint(settings.enable_test_execution):
		try:
			run_tests(ai_command)
		except Exception:
			_handle_failure(ai_command, STEP_NAMES["test"], traceback.format_exc())
			return
	else:
		update_step(ai_command, STEP_NAMES["test"], status="Skipped", progress=0, message="Test execution disabled in settings")

	_finalize_success(ai_command)


def _run_pipeline_from_stage(ai_command, start_stage="preflight"):
	"""Run the resumable Wave 3-5 stage sequence starting at start_stage
	('preflight'|'claude'|'file_capture'|'test'|'build'|'migrate'). Used both for
	the normal first run (start_stage='preflight', includes preflight itself) and
	to continue after a successful step retry (start_stage=<next stage>). Checks
	should_cancel() between every stage — never mid-subprocess."""
	try:
		_run_pipeline_from_stage_body(ai_command, start_stage)
	except Exception:
		# Safety net only — every expected failure inside the body already
		# releases the lock itself (_handle_failure / stop_if_cancel_requested /
		# mark_ready_for_frontend_testing). This only fires for a genuinely
		# unexpected bug in the glue code around those calls.
		_release_lock_on_unexpected_error(ai_command, traceback.format_exc())


def _run_pipeline_from_stage_body(ai_command, start_stage="preflight"):
	command = frappe.get_doc("AI Command", ai_command)
	execution_mode = command.execution_mode or DEFAULT_EXECUTION_MODE
	mode_flags = EXECUTION_MODES.get(execution_mode, EXECUTION_MODES[DEFAULT_EXECUTION_MODE])
	# 15.3.3: resolved once here so the enable_test_execution/enable_bench_build/
	# enable_bench_migrate gates below (and every stage function called from
	# this loop, which each resolve their own effective settings the same way)
	# see this command's project_app overrides, not just the factory-wide default.
	settings = get_effective_settings(command.project_app)

	if start_stage not in STAGE_ORDER:
		start_stage = "preflight"
	start_index = STAGE_ORDER.index(start_stage)

	if start_index <= STAGE_ORDER.index("preflight"):
		if stop_if_cancel_requested(ai_command, STEP_NAMES["preflight"]):
			return
		try:
			preflight = run_preflight_check(ai_command)
		except Exception:
			_handle_failure(ai_command, STEP_NAMES["preflight"], traceback.format_exc())
			return

		if not preflight.get("passed"):
			_handle_failure(
				ai_command,
				STEP_NAMES["preflight"],
				"Preflight checks failed:\n- " + "\n- ".join(preflight.get("problems") or ["Unknown preflight failure"]),
			)
			return

		if execution_mode == "Plan Only":
			for key in ("claude", "file_capture", "test", "build", "migrate", "workspace_sync", "workspace_validate", "knowledge_update"):
				update_step(ai_command, STEP_NAMES[key], status="Skipped", progress=0, message="Not applicable for Plan Only mode")
			mark_ready_for_frontend_testing(ai_command)
			return

	if start_index <= STAGE_ORDER.index("claude"):
		if stop_if_cancel_requested(ai_command, STEP_NAMES["claude"]):
			return
		try:
			claude_result = run_controlled_development(ai_command)
		except Exception:
			_handle_failure(ai_command, STEP_NAMES["claude"], traceback.format_exc())
			return
		# run_controlled_development already called _handle_failure itself (with a
		# detailed message, not a raw traceback) for a prompt-compilation failure or
		# a Claude Code exit/timeout failure — see PROMPT_COMPILE_FAILED_MESSAGE and
		# _format_claude_failure_report — so stop here rather than re-handling.
		if (claude_result or {}).get("status") == "Failed":
			return

	if start_index <= STAGE_ORDER.index("file_capture"):
		if stop_if_cancel_requested(ai_command, STEP_NAMES["file_capture"]):
			return
		if cint(settings.enable_file_change_capture):
			try:
				capture_file_changes(ai_command)
			except Exception:
				_handle_failure(ai_command, STEP_NAMES["file_capture"], traceback.format_exc())
				return
		else:
			update_step(
				ai_command, STEP_NAMES["file_capture"], status="Skipped", progress=0, message="File change capture disabled in settings"
			)

	if start_index <= STAGE_ORDER.index("test"):
		if stop_if_cancel_requested(ai_command, STEP_NAMES["test"]):
			return
		if cint(settings.enable_test_execution):
			try:
				run_tests(ai_command)
			except Exception:
				_handle_failure(ai_command, STEP_NAMES["test"], traceback.format_exc())
				return
		else:
			update_step(ai_command, STEP_NAMES["test"], status="Skipped", progress=0, message="Test execution disabled in settings")

	if start_index <= STAGE_ORDER.index("build"):
		if stop_if_cancel_requested(ai_command, STEP_NAMES["build"]):
			return
		wants_build = cint(settings.enable_bench_build) or mode_flags["build"]
		if wants_build:
			try:
				run_build(ai_command)
			except Exception:
				_handle_failure(ai_command, STEP_NAMES["build"], traceback.format_exc())
				return
		else:
			update_step(
				ai_command, STEP_NAMES["build"], status="Skipped", progress=0, message="Build not requested for this execution mode/settings"
			)

	if start_index <= STAGE_ORDER.index("migrate"):
		if stop_if_cancel_requested(ai_command, STEP_NAMES["migrate"]):
			return
		wants_migrate = cint(settings.enable_bench_migrate) or mode_flags["migrate"]
		if wants_migrate:
			try:
				run_migrate(ai_command)
			except Exception:
				_handle_failure(ai_command, STEP_NAMES["migrate"], traceback.format_exc())
				return
		else:
			update_step(
				ai_command,
				STEP_NAMES["migrate"],
				status="Skipped",
				progress=0,
				message="Migration not requested for this execution mode/settings",
			)

	# 15.4.6 — Workspace Synchronization: Claude Code -> File Change Capture ->
	# Migration -> Workspace Synchronization -> Workspace Validation -> Final
	# Result. workspace_validate shares enable_workspace_sync with
	# workspace_sync (validating a step that didn't run makes no sense as an
	# independent toggle). Whether a failed run_workspace_validate raises
	# (blocking, routed through _handle_failure like every other stage) or
	# returns a non-blocking warning is controlled by
	# AI Factory Settings.enforce_workspace_validation — see
	# run_workspace_validate.
	#
	# 15.4.8 — Pipeline Restore: Knowledge Update is deliberately NOT in this
	# sequence any more. It used to run here, before mark_ready_for_frontend_
	# testing, as its own visible "Knowledge Engineer" pipeline stage — that
	# made a slow/warning/failed knowledge capture look like it was blocking
	# the build. Knowledge capture is now a background, post-processing
	# activity kicked off from mark_ready_for_frontend_testing itself, strictly
	# AFTER Final Result has already been decided and committed — see
	# _enqueue_knowledge_capture / run_knowledge_capture_background. The
	# underlying run_knowledge_update() function and its AI Execution Step
	# ("Knowledge Update") row are unchanged and still fully audited; they are
	# simply no longer part of this blocking dispatch sequence or of
	# STAGE_ORDER.
	if start_index <= STAGE_ORDER.index("workspace_sync"):
		if stop_if_cancel_requested(ai_command, STEP_NAMES["workspace_sync"]):
			return
		if cint(settings.enable_workspace_sync):
			try:
				run_workspace_sync(ai_command)
			except Exception:
				_handle_failure(ai_command, STEP_NAMES["workspace_sync"], traceback.format_exc())
				return
		else:
			update_step(
				ai_command,
				STEP_NAMES["workspace_sync"],
				status="Skipped",
				progress=0,
				message="Workspace synchronization disabled in settings",
			)

	if start_index <= STAGE_ORDER.index("workspace_validate"):
		if stop_if_cancel_requested(ai_command, STEP_NAMES["workspace_validate"]):
			return
		if cint(settings.enable_workspace_sync):
			try:
				run_workspace_validate(ai_command)
			except Exception:
				_handle_failure(ai_command, STEP_NAMES["workspace_validate"], traceback.format_exc())
				return
		else:
			update_step(
				ai_command,
				STEP_NAMES["workspace_validate"],
				status="Skipped",
				progress=0,
				message="Workspace synchronization disabled in settings",
			)

	mark_ready_for_frontend_testing(ai_command)


def _run_development_pipeline(ai_command):
	"""Wave 3-5 background job body: AI CTO Plan (+ checklist) -> resumable stage
	sequence starting at Preflight."""
	try:
		if stop_if_cancel_requested(ai_command, STEP_NAMES["cto"]):
			return
		try:
			create_cto_plan(ai_command)
		except Exception:
			_handle_failure(ai_command, STEP_NAMES["cto"], traceback.format_exc())
			return

		_run_pipeline_from_stage(ai_command, "preflight")
	except Exception:
		# Safety net only — see _run_pipeline_from_stage's own wrapper for why.
		_release_lock_on_unexpected_error(ai_command, traceback.format_exc())


# Maps a resumable stage key to its runner function. Populated after the runner
# functions are defined further down (see bottom of file) to avoid forward-reference
# issues, since Python needs the names bound before building the dict.


def rerun_step(ai_command, step_name):
	"""Re-run exactly one supported step by name, then continue the pipeline from
	the NEXT stage onward if the retry succeeds (mirrors the normal pipeline order).
	Returns True on success (including a clean Plan Only short-circuit), False if
	the retry itself failed (in which case _handle_failure has already run)."""
	try:
		return _rerun_step_body(ai_command, step_name)
	except Exception:
		# Safety net only — see _run_pipeline_from_stage's own wrapper for why.
		_release_lock_on_unexpected_error(ai_command, traceback.format_exc())
		return False


def _rerun_step_body(ai_command, step_name):
	key = _STEP_NAME_TO_STAGE_KEY.get(step_name)
	if not key:
		frappe.throw(f"{step_name} does not support retry")

	command = frappe.get_doc("AI Command", ai_command)
	execution_mode = command.execution_mode or DEFAULT_EXECUTION_MODE

	runner = _STAGE_KEY_TO_RUNNER[key]
	try:
		result = runner(ai_command)
	except Exception:
		_handle_failure(ai_command, step_name, traceback.format_exc())
		return False

	if key == "preflight":
		if not (result or {}).get("passed"):
			_handle_failure(
				ai_command,
				step_name,
				"Preflight checks failed:\n- " + "\n- ".join((result or {}).get("problems") or ["Unknown preflight failure"]),
			)
			return False
		if execution_mode == "Plan Only":
			for skip_key in ("claude", "file_capture", "test", "build", "migrate"):
				update_step(ai_command, STEP_NAMES[skip_key], status="Skipped", progress=0, message="Not applicable for Plan Only mode")
			mark_ready_for_frontend_testing(ai_command)
			return True

	# run_controlled_development already called _handle_failure itself (with a
	# friendly message, not a raw traceback) for a prompt-compilation failure —
	# see PROMPT_COMPILE_FAILED_MESSAGE — so stop here rather than re-handling.
	if key == "claude" and (result or {}).get("status") == "Failed":
		return False

	next_index = STAGE_ORDER.index(key) + 1
	if next_index < len(STAGE_ORDER):
		_run_pipeline_from_stage(ai_command, STAGE_ORDER[next_index])
	else:
		mark_ready_for_frontend_testing(ai_command)
	return True


# ---------------------------------------------------------------------------
# Whitelisted API — Wave 2 (kept for backward compatibility)
# ---------------------------------------------------------------------------


@frappe.whitelist()
def start_execution(ai_command):
	"""Wave 2 pipeline: AI CTO -> Claude Code -> Test Runner. Superseded by
	start_development_execution but kept working for existing integrations."""
	if not frappe.db.exists("AI Command", ai_command):
		frappe.throw(f"AI Command {ai_command} not found")

	settings = get_settings()

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		command.status = "Planning"
		if not command.started_at:
			command.started_at = now_datetime()
		command.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	update_step(ai_command, STEP_NAMES["cto"], status="Running", progress=10, message="Starting AI CTO planning...")

	timeout_seconds = cint(settings.command_timeout_seconds) or 900
	job_timeout = max(3600, timeout_seconds * 2 + 300)

	frappe.enqueue(
		"ai_factory.ai_factory.runtime._run_pipeline",
		queue="long",
		timeout=job_timeout,
		enqueue_after_commit=True,
		ai_command=ai_command,
	)

	return {"ai_command": ai_command, "status": "Planning"}


@frappe.whitelist()
def run_claude_code(ai_command):
	"""Wave 2 simple Claude invocation (no execution_mode awareness, no streaming).
	Kept for backward compatibility — Wave 3/4 use run_controlled_development instead."""
	settings = get_settings()

	if not cint(settings.enable_claude_execution):
		update_step(
			ai_command,
			STEP_NAMES["claude"],
			status="Skipped",
			progress=0,
			message="Claude execution disabled in settings",
		)
		return {"status": "Skipped"}

	command = frappe.get_doc("AI Command", ai_command)

	def _write():
		doc = frappe.get_doc("AI Command", ai_command)
		doc.status = "Running Claude Code"
		doc.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	update_step(ai_command, STEP_NAMES["claude"], status="Running", progress=10, message="Starting Claude Code Agent...")

	paths = get_target_paths(settings)
	claude_cmd = settings.claude_code_command or "claude"
	validate_safe_command(claude_cmd)

	prompt = CLAUDE_PROMPT_TEMPLATE.format(
		target_app=paths["target_app_name"],
		plan=command.ai_cto_plan or "(no plan available)",
	)

	update_step(ai_command, STEP_NAMES["claude"], progress=30, message="Sending plan to Claude Code...")

	timeout_seconds = cint(settings.command_timeout_seconds) or 900

	update_step(ai_command, STEP_NAMES["claude"], progress=60, message="Claude Code running...")

	result = run_process([claude_cmd, "--print", prompt], cwd=paths["target_app_path"], timeout_seconds=timeout_seconds)

	if _looks_like_unsupported_flag(result):
		append_log(ai_command, STEP_NAMES["claude"], "--print not supported by installed Claude Code CLI, retrying without it")
		result = run_process([claude_cmd, prompt], cwd=paths["target_app_path"], timeout_seconds=timeout_seconds)

	update_step(ai_command, STEP_NAMES["claude"], progress=90, message="Capturing result...")

	output = (result.get("stdout") or "").strip()
	error_output = (result.get("stderr") or "").strip()
	log_message = output or "(no stdout)"
	if error_output:
		log_message += f"\n\n[stderr]\n{error_output}"
	append_log(ai_command, STEP_NAMES["claude"], log_message)

	if result.get("timed_out"):
		update_step(ai_command, STEP_NAMES["claude"], status="Failed", progress=100, message="Claude Code execution timed out")
		frappe.throw("Claude Code execution timed out")

	if result.get("returncode") != 0:
		update_step(ai_command, STEP_NAMES["claude"], status="Failed", progress=100, message="Claude Code exited with an error")
		frappe.throw(f"Claude Code exited with code {result.get('returncode')}")

	update_step(ai_command, STEP_NAMES["claude"], status="Completed", progress=100, message="Claude Code Agent completed")

	return {"status": "Completed", "stdout": output, "stderr": error_output}


# ---------------------------------------------------------------------------
# Whitelisted API — Wave 4: streaming process execution
# ---------------------------------------------------------------------------


@frappe.whitelist()
def stream_process(command_args, cwd, timeout_seconds, step_name, ai_command):
	"""Run a command via Popen, streaming its merged stdout/stderr into the step's
	log_output as it produces output (batched — up to 20 lines or 1 second between
	writes — to avoid flooding realtime), tracking log_line_count/last_log_at/
	is_live, and finalizing status/progress/duration/exit_code/has_error when it exits.

	Progress milestones per Wave 4 spec: 10 (start) -> 30 (first output) ->
	60 (still running) -> 90 (process finished) -> 100 (final, saved).

	Used for the long-running steps: Claude Code Agent, Test Runner, Build Runner,
	Migration Runner. A background `threading.Timer` enforces timeout_seconds even
	if the process never produces output (a plain post-hoc deadline check can't —
	it would never run while blocked inside a line read).
	"""
	if isinstance(command_args, str):
		command_args = shlex.split(command_args)
	timeout_seconds = cint(timeout_seconds) or 900

	# Live Terminal (15.3.5): source is a display label derived from step_name
	# (defaults to "Runtime" for anything not in the map — defensive, not a
	# gate), controller_name is looked up once here rather than per flush.
	terminal_source = STEP_NAME_TO_TERMINAL_SOURCE.get(step_name, "Runtime")
	terminal_controller_name = frappe.db.get_value("AI Command", ai_command, "build_controller")

	if not os.path.isdir(cwd):
		update_step(ai_command, step_name, status="Failed", progress=100, message=f"Working directory does not exist: {cwd}")
		return {"returncode": -1, "stdout": "", "stderr": "", "timed_out": False}

	update_step(ai_command, step_name, status="Running", progress=10, message=f"Starting {step_name}...")
	emit_terminal_lines(
		ai_command, terminal_controller_name, "Runtime", "command", [f"$ {_display_command(command_args, None)}"]
	)

	try:
		process = subprocess.Popen(
			command_args,
			cwd=cwd,
			stdout=subprocess.PIPE,
			stderr=subprocess.STDOUT,
			text=True,
			bufsize=1,
			shell=False,
		)
	except FileNotFoundError as e:
		update_step(ai_command, step_name, status="Failed", progress=100, message=f"Command not found: {e}", error_summary=str(e))
		emit_terminal_lines(ai_command, terminal_controller_name, "Runtime", "status", [f"Command not found: {e}"])
		return {"returncode": -1, "stdout": "", "stderr": str(e), "timed_out": False}

	timed_out_event = threading.Event()

	def _kill_on_timeout():
		if process.poll() is None:
			timed_out_event.set()
			try:
				process.kill()
			except Exception:
				pass

	timer = threading.Timer(timeout_seconds, _kill_on_timeout)
	timer.daemon = True
	timer.start()

	batch = []
	first_line_seen = False
	last_flush = time.monotonic()

	def flush_batch(progress=None):
		nonlocal batch, last_flush
		if batch:
			append_live_log(ai_command, step_name, "\n".join(batch), progress=progress)
			emit_terminal_lines(ai_command, terminal_controller_name, terminal_source, "stdout", batch)
			batch = []
		elif progress is not None:
			update_step(ai_command, step_name, progress=progress, append_log=False)
		last_flush = time.monotonic()

	try:
		for raw_line in iter(process.stdout.readline, ""):
			line = raw_line.rstrip("\n")
			batch.append(line)

			if not first_line_seen:
				first_line_seen = True
				flush_batch(progress=30)
				continue

			now = time.monotonic()
			if len(batch) >= 20 or (now - last_flush) >= 1.0:
				flush_batch(progress=60)
	finally:
		timer.cancel()

	flush_batch(progress=90 if first_line_seen else None)

	try:
		process.stdout.close()
	except Exception:
		pass

	try:
		returncode = process.wait(timeout=10)
	except subprocess.TimeoutExpired:
		process.kill()
		returncode = process.wait()

	timed_out = timed_out_event.is_set()

	matches = frappe.get_all(
		"AI Execution Step",
		filters={"ai_command": ai_command, "step_name": step_name},
		fields=["name", "log_output"],
		order_by="creation desc",
		limit=1,
	)
	full_log = matches[0].log_output if matches else ""

	if matches:

		def _write():
			step_doc = frappe.get_doc("AI Execution Step", matches[0].name)
			step_doc.is_live = 0
			step_doc.save(ignore_permissions=True)
			frappe.db.commit()

		run_with_deadlock_retry(_write)

	update_step_duration(ai_command, step_name)

	if timed_out:
		timeout_message = f"{step_name} timed out after {timeout_seconds}s"
		update_step(
			ai_command,
			step_name,
			status="Failed",
			progress=100,
			message=timeout_message,
			error_summary=f"Timed out after {timeout_seconds}s",
		)
		emit_terminal_lines(ai_command, terminal_controller_name, "Runtime", "status", [timeout_message])
		return {"returncode": None, "stdout": full_log or "", "stderr": "", "timed_out": True}

	if returncode == 0:
		completed_message = f"{step_name} completed"
		update_step(ai_command, step_name, status="Completed", progress=100, message=completed_message, exit_code=returncode)
		emit_terminal_lines(ai_command, terminal_controller_name, "Runtime", "status", [f"{completed_message} (exit code 0)"])
	else:
		tail = "\n".join((full_log or "").splitlines()[-5:])
		exit_message = f"{step_name} exited with code {returncode}"
		update_step(
			ai_command,
			step_name,
			status="Failed",
			progress=100,
			message=exit_message,
			exit_code=returncode,
			error_summary=(f"Exit code {returncode}. {tail}" if tail else f"Exit code {returncode}"),
		)
		emit_terminal_lines(
			ai_command,
			terminal_controller_name,
			"Runtime",
			"status",
			[exit_message] + (["Last output before exit:"] + tail.splitlines() if tail else []),
		)

	return {"returncode": returncode, "stdout": full_log or "", "stderr": "", "timed_out": False}


# ---------------------------------------------------------------------------
# Whitelisted API — shared (create_cto_plan) and Wave 3/4
# ---------------------------------------------------------------------------


@frappe.whitelist()
def create_cto_plan(ai_command):
	"""Generate a deterministic AI CTO development plan (no external LLM yet),
	then generate the frontend validation checklist from it."""
	command = frappe.get_doc("AI Command", ai_command)
	settings = get_settings()

	update_step(ai_command, STEP_NAMES["cto"], status="Running", progress=25, message="Analyzing CEO command...")

	plan = _build_cto_plan(command, settings)

	update_step(ai_command, STEP_NAMES["cto"], progress=50, message="Drafting development plan...")

	def _write():
		doc = frappe.get_doc("AI Command", ai_command)
		doc.ai_cto_plan = plan
		if doc.status in (None, "", "Draft"):
			doc.status = "Planning"
		doc.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	update_step(ai_command, STEP_NAMES["cto"], progress=65, message="Generating frontend validation checklist...")
	generate_frontend_validation_checklist(ai_command)

	update_step(ai_command, STEP_NAMES["cto"], progress=85, message="Finalizing plan...")
	update_step(ai_command, STEP_NAMES["cto"], status="Completed", progress=100, message="AI CTO plan ready")

	return {"ai_command": ai_command, "ai_cto_plan": plan}


def _build_cto_plan(command, settings):
	# 15.2.2 — Autonomous Build Controller: an execution the Build Controller
	# started (command.roadmap_build set) gets its plan text from the
	# roadmap build + its AI Factory CTO Plan instead of the generic
	# CEO-command-based plan below — see
	# ai_factory.ai_factory.build_controller.build_roadmap_execution_plan.
	# Every other AI Command (roadmap_build empty — every freehand CEO
	# Command, unaffected) takes the exact same path as before. Falls
	# through to the generic plan on any failure, so a roadmap-plan bug can
	# never break plan generation outright.
	if command.roadmap_build:
		try:
			from ai_factory.ai_factory.build_controller import build_roadmap_execution_plan

			roadmap_build_doc = frappe.get_doc("AI Factory Roadmap Build", command.roadmap_build)
			cto_plan_doc = frappe.get_doc("AI Factory CTO Plan", command.cto_plan) if command.cto_plan else None
			roadmap_plan = build_roadmap_execution_plan(roadmap_build_doc, cto_plan_doc, command.automation_mode)
			if roadmap_plan:
				return roadmap_plan
		except Exception:
			frappe.log_error(title="Roadmap Execution Plan Generation Failed", message=traceback.format_exc()[:4000])

	site = frappe.local.site
	target_app = command.project_app or settings.target_app_name or "ai_assistant"

	goal = (command.command_message or "").strip() or "(no details provided)"
	dev_instructions = (
		f'Implement the following request inside the `{target_app}` app only:\n\n'
		f'"{goal}"\n\n'
		"Guidelines:\n"
		"- Make the smallest change set that satisfies the request.\n"
		f"- Follow existing Frappe app conventions already used in {target_app}.\n"
		f"- Do not touch files outside the {target_app} app.\n"
		"- Do not run destructive commands (rm -rf, sudo, docker, git push, "
		"bench drop-site, bench uninstall-app, bench destroy, chmod 777, chown)."
	)

	return f"""# AI CTO Execution Plan

## CEO Command
{command.command_title}

{command.command_message}

## Target App
{target_app}

## Goal
Implement the CEO command above: {goal}

## Likely Areas
- DocTypes
- Pages
- Backend Methods
- Frontend JS/CSS
- Tests

## Development Instructions for Claude Code
{dev_instructions}

## Test Plan
- bench --site {site} migrate
- bench build
- {settings.test_command or DEFAULT_TEST_COMMAND}
- Manually verify the affected pages/forms in the browser after the commands above pass

## Safety Rules
- Do not delete existing business logic
- Do not push to git
- Do not deploy
- Do not modify unrelated apps
"""


@frappe.whitelist()
def start_development_execution(ai_command, execution_mode=None):
	"""Kick off the Wave 3-5 pipeline in the background:
	AI CTO Plan -> Preflight -> Claude Development -> File Capture -> Tests ->
	Build/Migrate (optional) -> Final Result -> Ready for frontend testing.

	execution_mode, if given, overrides the command's stored mode (e.g. the
	dashboard's "Start Plan Only" button forces "Plan Only" here rather than
	via a direct client-side doctype write, since AI Command is read-only for
	non-System-Manager roles).

	Blocked with a clear error if another execution is already running and
	allow_parallel_executions is disabled (Wave 5 execution lock).
	"""
	if not frappe.db.exists("AI Command", ai_command):
		frappe.throw(f"AI Command {ai_command} not found")

	allowed, lock_message = check_execution_lock(ai_command)
	if not allowed:
		create_audit_log(ai_command, "Safety Blocked", lock_message)
		frappe.throw(RUNTIME_LOCK_ACTIVE_MESSAGE)

	# 15.3.3: resolved for this command's own project_app so a project with a
	# longer override_command_timeout_seconds also gets a job_timeout ceiling
	# generous enough to cover it (see timeout_seconds/job_timeout below).
	project_app = frappe.db.get_value("AI Command", ai_command, "project_app")
	settings = get_effective_settings(project_app)

	def _write():
		# Re-checked here, right before the lock is actually acquired, to close
		# most of the window between the check above and this write — two
		# concurrent start requests could otherwise both pass the check above
		# and both flip is_running=1 on different commands past the configured
		# limit (Security/Reliability: no conflicting runtime execution requests).
		allowed, lock_message = check_execution_lock(ai_command)
		if not allowed:
			frappe.throw(RUNTIME_LOCK_ACTIVE_MESSAGE)

		doc = frappe.get_doc("AI Command", ai_command)
		if execution_mode and execution_mode in EXECUTION_MODES:
			doc.execution_mode = execution_mode
		doc.status = "Planning"
		doc.runtime_health_status = "Unknown"
		doc.is_running = 1
		doc.cancel_requested = 0
		doc.failed_step = ""
		doc.error_summary = ""
		if not doc.started_at:
			doc.started_at = now_datetime()
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		return doc.execution_mode

	resolved_execution_mode = run_with_deadlock_retry(_write)

	create_audit_log(ai_command, "Execution Started", f"Execution started in {resolved_execution_mode} mode")

	# 15.1.1: assignment-tracking only — records which AI Factory Agent is
	# notionally responsible for each pipeline stage on this execution. Never
	# allowed to block or affect the actual pipeline below: assign_default_agents_for_execution
	# already never raises on its own, but this is wrapped anyway since
	# nothing about starting the real execution may depend on it succeeding.
	try:
		command_info = frappe.db.get_value(
			"AI Command", ai_command, ["project_app", "command_title", "command_message"], as_dict=True
		) or {}
		assign_default_agents_for_execution(
			ai_command,
			command_info.get("project_app"),
			command_title=command_info.get("command_title"),
			command_message=command_info.get("command_message"),
		)
	except Exception:
		frappe.log_error(title="AI Factory Agent Assignment Failed", message=traceback.format_exc()[:4000])

	update_step(ai_command, STEP_NAMES["cto"], status="Running", progress=10, message="Starting AI CTO planning...")

	timeout_seconds = cint(settings.command_timeout_seconds) or 900
	job_timeout = max(3600, timeout_seconds * 4 + 900)

	frappe.enqueue(
		"ai_factory.ai_factory.runtime._run_development_pipeline",
		queue="long",
		timeout=job_timeout,
		enqueue_after_commit=True,
		ai_command=ai_command,
	)

	return {"ai_command": ai_command, "status": "Planning"}


@frappe.whitelist()
def run_preflight_check(ai_command):
	"""Verify settings/paths/executables/site are ready before Claude ever runs.
	Command-safety validation happens per-executable, right before each real
	subprocess call (run_controlled_development/run_tests/run_build/run_migrate)
	— not here, since nothing here executes a shell command."""
	command = frappe.get_doc("AI Command", ai_command)
	execution_mode = command.execution_mode or DEFAULT_EXECUTION_MODE
	mode_flags = EXECUTION_MODES.get(execution_mode, EXECUTION_MODES[DEFAULT_EXECUTION_MODE])

	update_step(ai_command, STEP_NAMES["preflight"], status="Running", progress=20, message="Running preflight safety checks...")

	settings = get_effective_settings(command.project_app)
	problems = []

	if not settings.get("target_app_name"):
		problems.append("target_app_name is not configured")

	bench_path = settings.get("bench_path") or get_bench_path()
	if not bench_path or not os.path.isdir(bench_path):
		problems.append(f"bench_path does not exist: {bench_path}")

	apps_path = settings.get("apps_path")
	if not apps_path or not os.path.isdir(apps_path):
		problems.append(f"apps_path does not exist: {apps_path}")

	allowed_project_path = settings.get("allowed_project_path")
	if not allowed_project_path or not os.path.isdir(allowed_project_path):
		problems.append(f"allowed_project_path does not exist: {allowed_project_path}")

	if not settings.get("claude_code_command"):
		problems.append("claude_code_command is not configured")

	target_app_path = None
	try:
		paths = get_target_paths_for_app(command.project_app, settings)
		target_app_path = paths["target_app_path"]
	except Exception as e:
		problems.append(str(e))

	claude_binary = settings.get("claude_code_command") or "claude"
	claude_which = run_process(["which", claude_binary], cwd=bench_path, timeout_seconds=15)
	if claude_which.get("returncode") != 0:
		problems.append(f"Claude Code executable not found on PATH: {claude_binary}")

	bench_which = run_process(["which", "bench"], cwd=bench_path, timeout_seconds=15)
	if bench_which.get("returncode") != 0:
		problems.append("bench executable not found on PATH")

	site_name = settings.get("site_name") or detect_site_name()
	if not site_name:
		problems.append("site_name is not configured and could not be detected")

	if mode_flags["requires_real_dev"] and not cint(settings.get("enable_real_development")):
		problems.append(
			f"enable_real_development is disabled in AI Factory Settings but execution mode "
			f"'{execution_mode}' requires real development"
		)

	passed = not problems

	if passed:
		update_step(ai_command, STEP_NAMES["preflight"], status="Completed", progress=100, message="Preflight checks passed")
	else:
		message = "Preflight checks failed:\n- " + "\n- ".join(problems)
		update_step(ai_command, STEP_NAMES["preflight"], status="Failed", progress=100, message=message, error_summary="; ".join(problems))

	return {"passed": passed, "problems": problems, "target_app_path": target_app_path, "site_name": site_name}


def _select_builder_assignment(ai_command, command):
	"""Resolve (assignment_name, agent_code) for this execution's Builder role,
	preferring the assignment already created at execution start (see
	start_development_execution) so the two always agree. Re-validates that
	assignment's agent is still active — an agent disabled after the
	assignment was created falls back through select_claude_code_agent_code's
	normal chain (down to Frappe Backend Engineer). There is always at most
	one Builder assignment per execution: if the fallback resolves to a
	different agent than the existing assignment, that assignment is
	re-pointed to the new agent in place rather than leaving the stale one
	behind and creating a second Builder record (which would make later
	lookups — the audit report, a subsequent retry — ambiguous about which
	one reflects what actually ran). If no assignment exists yet (e.g. a
	legacy command, or assignment creation failed at start) one is created
	now via create_agent_assignment. Returns (None, None) only if no active
	agent exists anywhere in the chain — callers must treat that as fatal,
	not proceed with no agent."""
	builder_assignment = next(
		(a for a in get_execution_agent_assignments(ai_command) if a.role_in_execution == "Builder"),
		None,
	)

	agent_code = builder_assignment.agent_code if builder_assignment else None
	if agent_code and not get_agent_by_code(agent_code):
		agent_code = None

	if not agent_code:
		agent_code = select_claude_code_agent_code(command.command_title, command.command_message)

	if not agent_code:
		return None, None

	if not builder_assignment:
		return create_agent_assignment(ai_command, command.project_app, agent_code, "Builder"), agent_code

	if builder_assignment.agent_code == agent_code:
		return builder_assignment.name, agent_code

	# The originally assigned agent is no longer active — re-point this
	# execution's one Builder assignment to the newly resolved agent instead
	# of creating a second Builder record for the same execution.
	try:
		agent = get_agent_by_code(agent_code)
		doc = frappe.get_doc("AI Factory Agent Assignment", builder_assignment.name)
		doc.agent = agent["name"]
		doc.assignment_status = "Assigned"
		doc.started_at = None
		doc.completed_at = None
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		return doc.name, agent_code
	except Exception:
		frappe.log_error(title="AI Factory Agent Assignment Failed", message=traceback.format_exc()[:4000])
		return None, agent_code


@frappe.whitelist()
def run_controlled_development(ai_command):
	"""Run Claude Code (streamed) against the target app path only, gated by
	enable_real_development for any mode that isn't Plan Only / Read Only.

	15.1.3: sends a role-based prompt compiled for this execution's Builder
	agent (see _select_builder_assignment / compile_agent_prompt) instead of
	a flat template, and tracks that agent's AI Factory Agent Assignment
	through Working -> Completed/Failed. A prompt-compilation failure or a
	fully-unavailable agent fails this step with PROMPT_COMPILE_FAILED_MESSAGE
	(returning {"status": "Failed"} after calling _handle_failure directly, so
	callers must stop the pipeline on that status — see
	_run_pipeline_from_stage_body / _rerun_step_body) rather than raising a raw
	traceback into the generic per-stage exception handler.

	15.3.2A: a non-zero Claude Code exit or a timeout follows the exact same
	pattern — see _format_claude_failure_report — so the real return code,
	command executed, cwd, selected agent, prompt template/preview, and last
	100 lines of output all reach the audit timeline, Runtime Error section,
	Build Controller failure_reason, and Agent Memory error record instead of
	a bare "Claude Code exited with code N"."""
	command = frappe.get_doc("AI Command", ai_command)
	settings = get_effective_settings(command.project_app)
	execution_mode = command.execution_mode or DEFAULT_EXECUTION_MODE
	mode_flags = EXECUTION_MODES.get(execution_mode, EXECUTION_MODES[DEFAULT_EXECUTION_MODE])

	if not mode_flags["run_claude"]:
		update_step(ai_command, STEP_NAMES["claude"], status="Skipped", progress=0, message=f"Not applicable for {execution_mode} mode")
		return {"status": "Skipped"}

	if mode_flags["requires_real_dev"] and not cint(settings.enable_real_development):
		update_step(
			ai_command,
			STEP_NAMES["claude"],
			status="Skipped",
			progress=0,
			message="Real development disabled in AI Factory Settings (enable_real_development=0)",
		)
		frappe.throw("Real development requires enable_real_development=1 in AI Factory Settings")

	def _write():
		doc = frappe.get_doc("AI Command", ai_command)
		doc.status = "Running Claude Code"
		doc.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	paths = get_target_paths_for_app(command.project_app, settings)
	claude_cmd = settings.claude_code_command or "claude"
	validate_safe_command(claude_cmd)

	strict_rules = list(BASE_STRICT_RULES)
	if mode_flags.get("read_only"):
		strict_rules.insert(0, READ_ONLY_RULE)

	assignment_name, agent_code = _select_builder_assignment(ai_command, command)

	if not agent_code:
		frappe.log_error(
			title="AI Factory Prompt Compilation Failed",
			message=f"No active agent available (including Frappe Backend Engineer fallback) for execution {ai_command}",
		)
		_handle_failure(ai_command, STEP_NAMES["claude"], PROMPT_COMPILE_FAILED_MESSAGE)
		return {"status": "Failed"}

	agent_record = get_agent_by_code(agent_code)
	agent_name = agent_record["agent_name"] if agent_record else agent_code
	prompt_template_used = None

	# 15.1.9 — Agent Certification & Readiness (spec section 6): only ever
	# blocks when a real certification record explicitly says Failed/Revoked
	# — an agent with no certification data yet always passes (Phase 1
	# compatibility). This is the one place in the pipeline this gate is
	# consulted; nothing else about the pipeline changes.
	readiness_allowed, readiness_reason = check_agent_readiness_for_assignment(agent_code)
	if not readiness_allowed:
		frappe.log_error(title="AI Factory Agent Readiness Blocked", message=readiness_reason or f"agent_code={agent_code}")
		_handle_failure(ai_command, STEP_NAMES["claude"], readiness_reason or AGENT_NOT_CERTIFIED_MESSAGE)
		return {"status": "Failed"}

	# 15.1.7 — Agent Collaboration & Handoffs (spec 5A): AI CTO Agent has
	# planned, and a Builder agent is now selected — record the handoff
	# regardless of whether prompt compilation/Claude execution itself later
	# succeeds. Tracking only; never gates or pauses this step.
	create_agent_handoff(
		execution_id=ai_command,
		project_app=paths["target_app_name"],
		from_agent_code="ai_cto_agent",
		to_agent_code=agent_code,
		handoff_type="Planning to Development",
		summary=HANDOFF_SUMMARY_PLANNING_TO_DEVELOPMENT,
	)

	try:
		if not agent_record:
			raise RuntimeError(f"Agent '{agent_code}' is not active")

		template = get_default_prompt_template(agent_code, "Development Prompt")
		prompt_template_used = template.template_code if template else None

		context = {
			"execution_id": ai_command,
			"project_app": paths["target_app_name"],
			"execution_mode": execution_mode,
			"target_path": paths["target_app_path"],
			"current_version": ai_factory_version,
			"command": command.command_title or "",
			"pipeline_step": STEP_NAMES["claude"],
			"assigned_role": "Builder",
			"selected_agent_code": agent_code,
		}

		compiled_prompt = compile_agent_prompt(agent_code, context=context, template_type="Development Prompt")
		if not compiled_prompt:
			raise RuntimeError(f"compile_agent_prompt returned no prompt for agent_code={agent_code}")
	except Exception:
		frappe.log_error(title="AI Factory Prompt Compilation Failed", message=traceback.format_exc()[:4000])
		if assignment_name:
			update_agent_assignment_status(
				assignment_name,
				"Failed",
				error_message=PROMPT_COMPILE_FAILED_MESSAGE,
				timeline_message=f"{agent_name} failed Claude Code execution",
			)
		_handle_failure(ai_command, STEP_NAMES["claude"], PROMPT_COMPILE_FAILED_MESSAGE)
		return {"status": "Failed"}

	prompt = (
		compiled_prompt
		+ f"\n\n## CEO Command\n\n{command.command_title or ''}\n{command.command_message or ''}"
		+ f"\n\n## AI CTO Plan\n\n{command.ai_cto_plan or '(no plan available)'}"
		+ "\n\n## Runtime Safety Rules\n\n"
		+ "\n".join(f"- {r}" for r in strict_rules)
	)

	if assignment_name:
		update_agent_assignment_status(
			assignment_name,
			"Working",
			timeline_message=f"Claude Code executing as {agent_name}",
			prompt_template_used=prompt_template_used,
			compiled_prompt_generated=True,
		)

	timeout_seconds = cint(settings.command_timeout_seconds) or 900

	# Claude Code's file-edit tools require interactive approval by default, which
	# never arrives in a non-interactive background job — so a real (non read-only)
	# development run would otherwise always stall asking for permission. We only
	# pass --permission-mode acceptEdits (auto-approve Edit/Write, nothing else)
	# when the operator has explicitly opted in via enable_real_development=1 AND
	# the mode isn't Read Only; that setting is the human authorization gate for
	# this exact capability (confirmed explicitly by the user for Wave 3). cwd
	# stays pinned to target_app_path throughout, and no other tool category
	# (Bash, WebFetch, etc.) is pre-approved by this flag.
	real_dev_args = []
	if mode_flags["requires_real_dev"] and cint(settings.enable_real_development):
		real_dev_args = ["--permission-mode", "acceptEdits"]

	executed_command_args = [claude_cmd, "--print", *real_dev_args, prompt]
	result = stream_process(
		executed_command_args,
		cwd=paths["target_app_path"],
		timeout_seconds=timeout_seconds,
		step_name=STEP_NAMES["claude"],
		ai_command=ai_command,
	)

	if _looks_like_unsupported_flag(result):
		append_log(ai_command, STEP_NAMES["claude"], "--print not supported by installed Claude Code CLI, retrying without it")
		executed_command_args = [claude_cmd, *real_dev_args, prompt]
		result = stream_process(
			executed_command_args,
			cwd=paths["target_app_path"],
			timeout_seconds=timeout_seconds,
			step_name=STEP_NAMES["claude"],
			ai_command=ai_command,
		)

	# 15.3.2A — Claude Code failure diagnostics: a non-zero exit or a timeout no
	# longer just raises a bare "Claude Code exited with code N" — that string is
	# all _run_pipeline_from_stage_body's generic exception handler ever had to
	# work with, so it's all the audit report, Build Controller failure_reason,
	# and Agent Memory error record ever showed. Instead, build the full
	# diagnostic (return code, command executed, cwd, selected agent, prompt
	# template/preview, last 100 lines of output — see
	# _format_claude_failure_report) and route it through _handle_failure
	# directly, exactly like the prompt-compilation-failure branch above. This
	# does not replace or swallow the failure — the step still ends Failed,
	# requires_manual_review is still set, and a Runtime Error audit entry is
	# still created — it only ensures the real cause travels with it instead of
	# being discarded in favor of the exit code alone.
	if result.get("timed_out") or result.get("returncode") != 0:
		if result.get("timed_out"):
			reason = f"Claude Code execution timed out after {timeout_seconds}s while running as {agent_name} ({agent_code})."
		else:
			reason = f"Claude Code exited with code {result.get('returncode')} while running as {agent_name} ({agent_code})."

		failure_report = _format_claude_failure_report(
			reason=reason,
			result=result,
			command_args=executed_command_args,
			prompt=prompt,
			cwd=paths["target_app_path"],
			agent_code=agent_code,
			agent_name=agent_name,
			prompt_template_used=prompt_template_used,
			compiled_prompt=compiled_prompt,
		)

		if assignment_name:
			update_agent_assignment_status(
				assignment_name,
				"Failed",
				error_message=failure_report[:4000],
				output=_short(result.get("stdout"), 4000),
				timeline_message=f"{agent_name} failed Claude Code execution",
			)

		# Live Terminal (15.3.5): stream the real diagnostic — not just the
		# bare exit code — before _handle_failure runs, so anyone watching the
		# terminal live sees exactly what the audit report/error_summary get,
		# in real time, tagged source="System" to distinguish it from Claude's
		# own raw stdout (already streamed by stream_process above).
		emit_terminal_lines(
			ai_command,
			frappe.db.get_value("AI Command", ai_command, "build_controller"),
			"System",
			"status",
			failure_report.splitlines(),
		)

		_handle_failure(ai_command, STEP_NAMES["claude"], failure_report)
		return {"status": "Failed"}

	if assignment_name:
		update_agent_assignment_status(
			assignment_name,
			"Completed",
			summary=f"Claude Code completed as {agent_name}",
			output=_short(result.get("stdout"), 4000),
			timeline_message=f"{agent_name} completed Claude Code execution",
		)

	# 15.1.7 — Agent Collaboration & Handoffs (spec 5B): the Builder finished
	# — hand off to Review & Test Agent. Tracking only; never gates the next
	# stage from starting.
	create_agent_handoff(
		execution_id=ai_command,
		project_app=paths["target_app_name"],
		from_agent_code=agent_code,
		to_agent_code="review_test_agent",
		handoff_type="Development to Review",
		summary=HANDOFF_SUMMARY_DEVELOPMENT_TO_REVIEW,
	)

	return {
		"status": "Completed",
		"selected_agent_code": agent_code,
		"selected_agent_name": agent_name,
		"prompt_template_used": prompt_template_used,
		"compiled_prompt_generated": True,
	}


@frappe.whitelist()
def capture_file_changes(ai_command):
	"""Capture git status/diff --stat inside the target app path. Never runs
	git add/commit/push — read-only inspection only."""
	settings = get_settings()

	if not cint(settings.enable_file_change_capture):
		update_step(ai_command, STEP_NAMES["file_capture"], status="Skipped", progress=0, message="File change capture disabled in settings")
		return {"status": "Skipped"}

	update_step(ai_command, STEP_NAMES["file_capture"], status="Running", progress=30, message="Capturing file changes...")

	project_app = frappe.db.get_value("AI Command", ai_command, "project_app")
	target_app_path = get_target_paths_for_app(project_app, settings)["target_app_path"]

	status_text = get_git_status(target_app_path)
	update_step(ai_command, STEP_NAMES["file_capture"], progress=60, message="git status captured")

	diff_text = get_git_diff_summary(target_app_path)
	update_step(ai_command, STEP_NAMES["file_capture"], progress=90, message="git diff captured")

	append_log(
		ai_command,
		STEP_NAMES["file_capture"],
		f"git status:\n{status_text or '(clean — no changes)'}\n\ngit diff --stat:\n{diff_text or '(no diff)'}",
	)

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		command.files_changed = status_text or "(no file changes detected)"
		command.git_diff_summary = diff_text or "(no diff)"
		command.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	update_step(ai_command, STEP_NAMES["file_capture"], status="Completed", progress=100, message="File change capture completed")

	return {"status": "Completed", "files_changed": status_text, "git_diff_summary": diff_text}


@frappe.whitelist()
def run_tests(ai_command):
	"""Run the configured test command (from AI Factory Settings, or the
	command's project_app override — see get_effective_settings) from
	bench_path, streaming its output live into the Test Runner step."""
	project_app = frappe.db.get_value("AI Command", ai_command, "project_app")
	settings = get_effective_settings(project_app)

	def _write():
		doc = frappe.get_doc("AI Command", ai_command)
		doc.status = "Testing"
		doc.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	test_command_text = (settings.test_command or DEFAULT_TEST_COMMAND).strip()
	validate_safe_command(test_command_text)

	paths = get_target_paths(settings)
	command_args = shlex.split(test_command_text)

	timeout_seconds = cint(settings.command_timeout_seconds) or 900
	result = stream_process(
		command_args, cwd=paths["bench_path"], timeout_seconds=timeout_seconds, step_name=STEP_NAMES["test"], ai_command=ai_command
	)

	output = trim_log((result.get("stdout") or "").strip(), cint(settings.max_log_chars) or 50000)
	append_command_result(ai_command, "test_result", output or "(no output)")

	if result.get("timed_out"):
		create_learning_event(
			agent_code="review_test_agent",
			learning_type="Review Failed",
			specialization_category="Testing",
			summary="Test Runner timed out",
			project_app=project_app,
			execution_id=ai_command,
			is_positive=False,
		)
		frappe.throw("Test command timed out")

	if result.get("returncode") != 0:
		create_learning_event(
			agent_code="review_test_agent",
			learning_type="Review Failed",
			specialization_category="Testing",
			summary="Test Runner failed",
			project_app=project_app,
			execution_id=ai_command,
			is_positive=False,
		)
		frappe.throw(f"Test command exited with code {result.get('returncode')}")

	# 15.1.8 — Agent Learning & Specialization (spec 5C): tests passed —
	# positive learning signal for Review & Test Agent's Testing
	# specialization. Tracking only; never gates anything.
	create_learning_event(
		agent_code="review_test_agent",
		learning_type="Review Passed",
		specialization_category="Testing",
		summary="Test Runner passed",
		project_app=project_app,
		execution_id=ai_command,
		is_positive=True,
	)

	# 15.1.7 — Agent Collaboration & Handoffs (spec 5C): Review & Test Agent's
	# work (File Change Capture + Test Runner) is done — hand off to
	# Deployment Agent. Tracking only; never gates Build/Migrate from
	# running, and fires regardless of whether this execution's mode actually
	# builds/migrates afterward.
	create_agent_handoff(
		execution_id=ai_command,
		project_app=project_app,
		from_agent_code="review_test_agent",
		to_agent_code="deployment_agent",
		handoff_type="Review to Deployment",
		summary=HANDOFF_SUMMARY_REVIEW_TO_DEPLOYMENT,
	)

	return {"status": "Completed", "stdout": output}


@frappe.whitelist()
def run_build(ai_command):
	"""Run AI Factory Settings.build_command (default: bench build) from bench_path,
	streaming its output live into the Build Runner step. 15.3.3: resolves the
	command's own project_app override_build_command/override_command_timeout_seconds
	first, if set — see get_effective_settings."""
	project_app = frappe.db.get_value("AI Command", ai_command, "project_app")
	settings = get_effective_settings(project_app)

	build_command_text = (settings.build_command or "bench build").strip()
	validate_safe_command(build_command_text)

	paths = get_target_paths(settings)
	command_args = shlex.split(build_command_text)

	timeout_seconds = cint(settings.command_timeout_seconds) or 900
	result = stream_process(
		command_args, cwd=paths["bench_path"], timeout_seconds=timeout_seconds, step_name=STEP_NAMES["build"], ai_command=ai_command
	)

	output = trim_log((result.get("stdout") or "").strip(), cint(settings.max_log_chars) or 50000)
	append_command_result(ai_command, "build_result", output or "(no output)")

	if result.get("timed_out"):
		frappe.throw("Build command timed out")

	if result.get("returncode") != 0:
		frappe.throw(f"Build command exited with code {result.get('returncode')}")

	return {"status": "Completed", "stdout": output}


def _ensure_app_workspace(app_name):
	"""Make sure a public Workspace named after app_name exists in the desk
	sidebar. Many freshly generated apps (including ones Claude Code writes
	for AI Factory) don't ship their own workspace fixture, so without this
	an installed app's doctypes are live but invisible/unreachable from the
	desk. Idempotent (no-op if a workspace by this title already exists) and
	a no-op if the app has no doctypes of its own to link to.

	frappe.flags.in_migrate=True is the same bypass frappe's own fixture sync
	uses (see frappe.desk.doctype.workspace.workspace.disable_saving_as_public)
	to save a *public* workspace without requiring the current user to hold
	the Workspace Manager role — this can run as whichever user's session
	enqueued the pipeline, not necessarily an admin."""
	title = app_name.replace("_", " ").title()

	if frappe.db.exists("Workspace", title):
		return False

	modules = frappe.get_all("Module Def", filters={"app_name": app_name}, pluck="name")
	if not modules:
		return False

	doctypes = frappe.get_all(
		"DocType",
		filters={"module": ["in", modules], "istable": 0, "issingle": 0},
		fields=["name"],
		order_by="name asc",
	)
	if not doctypes:
		return False

	content_blocks = [
		{"id": "hdr-shortcuts", "type": "header", "data": {"text": f'<span class="h4"><b>{title}</b></span>', "col": 12}},
		{"id": "card-records", "type": "card", "data": {"card_name": title, "col": 4}},
	]

	def _write():
		frappe.flags.in_migrate = True
		try:
			doc = frappe.new_doc("Workspace")
			doc.title = title
			doc.label = title
			doc.module = modules[0]
			doc.public = 1
			doc.for_user = ""
			doc.icon = "folder-normal"
			doc.is_hidden = 0
			doc.content = frappe.as_json(content_blocks)
			doc.append(
				"links",
				{
					"type": "Card Break",
					"label": title,
					"link_type": "DocType",
					"link_count": len(doctypes),
					"onboard": 1,
				},
			)
			for d in doctypes:
				doc.append(
					"links",
					{"type": "Link", "label": d.name, "link_type": "DocType", "link_to": d.name, "onboard": 1},
				)
			doc.insert(ignore_permissions=True)
			frappe.db.commit()
			return doc.name
		finally:
			frappe.flags.in_migrate = False

	return run_with_deadlock_retry(_write)


def _ensure_app_installed_on_site(ai_command, app_name, site_name, settings):
	"""Explicitly check whether app_name is already installed on site_name
	before doing anything — only runs `bench --site <site_name> install-app
	<app_name>` when it's genuinely missing, so an already-installed app is
	never reinstalled. `bench new-app` (see ensure_project_app) only
	scaffolds an app under bench/apps, it never installs it on any site, so
	without this a brand-new app's doctypes/hooks/pages would never actually
	take effect even after Claude Code writes real code into it and Build
	Runner builds its assets.

	Either way (already installed, or just installed), also makes sure the
	app has a public Workspace in the desk sidebar (_ensure_app_workspace)
	and records the outcome into AI Command.migrate_result so it shows up in
	the runtime audit report's deployment/install result."""
	already_installed = app_name in frappe.get_installed_apps()

	if already_installed:
		append_log(ai_command, STEP_NAMES["migrate"], f"Deployment Agent: '{app_name}' is already installed on site '{site_name}' — skipping install.")
		create_audit_log(
			ai_command, "App Verified", f"Deployment Agent: '{app_name}' already installed on site '{site_name}'", step_name=STEP_NAMES["migrate"]
		)
		append_command_result(ai_command, "migrate_result", f"[Deployment Agent] '{app_name}' already installed on site '{site_name}' — skipped.")
	else:
		install_args = ["bench", "--site", site_name, "install-app", app_name]
		validate_safe_command(install_args)

		bench_path = os.path.realpath(settings.bench_path or get_bench_path())
		timeout_seconds = cint(settings.command_timeout_seconds) or 900

		install_message = "Deployment Agent: Installing new app on localhost"
		append_log(ai_command, STEP_NAMES["migrate"], install_message)
		create_audit_log(ai_command, "App Created", install_message, step_name=STEP_NAMES["migrate"])

		result = run_process(install_args, cwd=bench_path, timeout_seconds=timeout_seconds)

		output = trim_log((result.get("stdout") or "").strip(), cint(settings.max_log_chars) or 50000)
		if result.get("stderr"):
			output += f"\n\n[stderr]\n{trim_log(result['stderr'].strip(), cint(settings.max_log_chars) or 50000)}"
		append_log(ai_command, STEP_NAMES["migrate"], output or "(no output)")

		failed = result.get("timed_out") or result.get("returncode") != 0
		if failed:
			failure_message = f"Deployment Agent: Could not install new app '{app_name}' on localhost. Please review the Migration Runner log and try again."
			append_log(ai_command, STEP_NAMES["migrate"], failure_message)
			create_audit_log(ai_command, "App Provisioning Failed", failure_message, step_name=STEP_NAMES["migrate"])
			append_command_result(ai_command, "migrate_result", f"[Deployment Agent] FAILED to install '{app_name}' on site '{site_name}'.\n\n{output}")
			frappe.throw(failure_message)

		success_message = "Deployment Agent: New app installed successfully"
		append_log(ai_command, STEP_NAMES["migrate"], success_message)
		create_audit_log(ai_command, "App Created", success_message, step_name=STEP_NAMES["migrate"])
		append_command_result(ai_command, "migrate_result", f"[Deployment Agent] '{app_name}' installed successfully on site '{site_name}'.")

	try:
		if _ensure_app_workspace(app_name):
			create_audit_log(
				ai_command,
				"App Created",
				f"Deployment Agent: Workspace '{app_name.replace('_', ' ').title()}' added to the desk",
				step_name=STEP_NAMES["migrate"],
			)
	except Exception:
		# Never let a workspace-creation hiccup fail an otherwise-successful
		# app install — the app is installed and usable either way.
		frappe.log_error(title="AI Factory Workspace Creation Failed", message=traceback.format_exc()[:4000])


@frappe.whitelist()
def run_migrate(ai_command):
	"""Run AI Factory Settings.migrate_command (or bench --site [site_name] migrate)
	from bench_path, streaming its output live into the Migration Runner step.

	First makes sure the command's own project_app is actually installed on
	the target site (see _ensure_app_installed_on_site) — this is the
	"Deployment Agent" step that turns a newly created-but-inert app into one
	that's really running on the site, for any execution mode that reaches
	Migration Runner (Full Pipeline in particular).

	15.3.3: resolves the command's own project_app overrides first, if
	set — see get_effective_settings. In particular, site_name now honors
	AI Factory Project App.site_name (added in 15.3.2 but, until now, only
	ever read by the read-only resolve_project_environment helper — never by
	an actual migrate/install-app run)."""
	command = frappe.get_doc("AI Command", ai_command)
	settings = get_effective_settings(command.project_app)

	site_name = settings.get("site_name") or detect_site_name()
	if command.project_app and command.project_app not in CORE_APPS_NEVER_TARGETABLE and site_name:
		_ensure_app_installed_on_site(ai_command, command.project_app, site_name, settings)

	migrate_command_text = (settings.migrate_command or "").strip()
	if not migrate_command_text and site_name:
		migrate_command_text = f"bench --site {site_name} migrate"

	if not migrate_command_text:
		update_step(
			ai_command,
			STEP_NAMES["migrate"],
			status="Skipped",
			progress=0,
			message="No migrate_command configured and site_name could not be detected",
		)
		return {"status": "Skipped"}

	validate_safe_command(migrate_command_text)

	paths = get_target_paths(settings)
	command_args = shlex.split(migrate_command_text)

	timeout_seconds = cint(settings.command_timeout_seconds) or 900
	result = stream_process(
		command_args, cwd=paths["bench_path"], timeout_seconds=timeout_seconds, step_name=STEP_NAMES["migrate"], ai_command=ai_command
	)

	output = trim_log((result.get("stdout") or "").strip(), cint(settings.max_log_chars) or 50000)
	append_command_result(ai_command, "migrate_result", output or "(no output)")

	if result.get("timed_out"):
		create_learning_event(
			agent_code="deployment_agent",
			learning_type="Deployment Failed",
			specialization_category="Deployment",
			summary="Migration Runner timed out",
			project_app=command.project_app,
			execution_id=ai_command,
			is_positive=False,
		)
		frappe.throw("Migrate command timed out")

	if result.get("returncode") != 0:
		create_learning_event(
			agent_code="deployment_agent",
			learning_type="Deployment Failed",
			specialization_category="Deployment",
			summary="Migration Runner failed",
			project_app=command.project_app,
			execution_id=ai_command,
			is_positive=False,
		)
		frappe.throw(f"Migrate command exited with code {result.get('returncode')}")

	# 15.1.8 — Agent Learning & Specialization (spec 5E): migration succeeded
	# — positive learning signal for Deployment Agent's Deployment
	# specialization. Tracking only; never gates anything.
	create_learning_event(
		agent_code="deployment_agent",
		learning_type="Deployment Success",
		specialization_category="Deployment",
		summary="Migration Runner succeeded",
		project_app=command.project_app,
		execution_id=ai_command,
		is_positive=True,
	)

	# 15.4.9 — Workspace Synchronization for New Features (Requirement 7):
	# `bench migrate` is also what re-syncs every app's Workspace JSON
	# fixture from disk into the DB (frappe.model.sync) — recorded here,
	# distinct from "Workspace Updated" (workspace_sync.py's own DB->fixture
	# direction), so the Runtime Audit timeline shows both halves of the
	# round trip explicitly.
	create_audit_log(ai_command, "Workspace Migration Completed", "bench migrate completed — Workspace fixtures re-synced from disk")

	return {"status": "Completed", "stdout": output}


# 15.4.6 — Workspace Synchronization. Detection/sync/validate logic itself
# lives in ai_factory.ai_factory.workspace_sync (leaf module); these three
# functions are the pipeline-stage wrappers, shaped like run_migrate above —
# resolve command state, do the work, write a result field, don't self-wrap
# in try/except (the caller in _run_pipeline_from_stage_body already does).


def run_workspace_sync(ai_command):
	"""Detect real workspace impact from THIS execution's actual file changes
	(AI Command.files_changed, captured by capture_file_changes after Claude
	Code + Migration have run) and add whatever's missing to the target
	app's Workspace. Never gated on the linked CTO Plan's own
	workspace_impact_expected prediction — that flag is advisory-only (see
	workspace_sync.py's module docstring); this always re-checks the real
	diff, which is strictly more reliable than a pre-execution guess."""
	command = frappe.get_doc("AI Command", ai_command)
	update_step(ai_command, STEP_NAMES["workspace_sync"], status="Running", progress=20, message="Detecting workspace impact...")

	detected = detect_workspace_impact_from_diff(command.files_changed or "")

	if not detected:
		append_command_result(ai_command, "workspace_sync_result", "No workspace-relevant files changed.")
		update_step(
			ai_command, STEP_NAMES["workspace_sync"], status="Completed", progress=100, message="No workspace-relevant files changed"
		)
		return {"status": "Completed", "detected": []}

	create_audit_log(
		ai_command,
		"Workspace Impact Detected",
		f"{len(detected)} workspace-relevant change(s) detected",
		event_details=json.dumps(detected)[:4000],
	)
	create_audit_log(ai_command, "Workspace Synchronization Started", f"Synchronizing {command.project_app}'s Workspace")
	update_step(ai_command, STEP_NAMES["workspace_sync"], progress=60, message="Updating workspace...")

	result = sync_workspace_for_app(command.project_app, detected)

	summary = (
		f"Workspace: {result.get('workspace') or '(none found)'}\n"
		f"Added: {len(result.get('added') or [])}\n"
		f"Already present: {len(result.get('skipped_duplicate') or [])}\n"
	)
	if result.get("reason"):
		summary += f"Reason: {result['reason']}\n"
	append_command_result(ai_command, "workspace_sync_result", summary)

	create_audit_log(
		ai_command,
		"Workspace Updated",
		f"{len(result.get('added') or [])} entrie(s) added, {len(result.get('skipped_duplicate') or [])} already present",
		event_details=json.dumps(result)[:4000],
	)

	update_step(ai_command, STEP_NAMES["workspace_sync"], status="Completed", progress=100, message="Workspace synchronization completed")
	return {"status": "Completed", "detected": detected, "result": result}


def run_workspace_validate(ai_command):
	"""Re-derives `detected` itself from AI Command.files_changed, fresh —
	does not rely on in-process state from run_workspace_sync, since every
	stage in this pipeline is independently resumable/retryable by design
	(rerun_step can invoke this stage on its own)."""
	command = frappe.get_doc("AI Command", ai_command)
	update_step(
		ai_command, STEP_NAMES["workspace_validate"], status="Running", progress=30, message="Validating workspace synchronization..."
	)
	create_audit_log(ai_command, "Workspace Validation Started", f"Validating {command.project_app}'s Workspace")

	def _set_validation_status(status):
		def _write():
			doc = frappe.get_doc("AI Command", ai_command)
			doc.workspace_validation_status = status
			doc.save(ignore_permissions=True)
			frappe.db.commit()

		run_with_deadlock_retry(_write)

	detected = detect_workspace_impact_from_diff(command.files_changed or "")

	if not detected:
		_set_validation_status("Not Required")
		create_audit_log(ai_command, "Workspace Validation Passed", "No workspace impact detected — nothing to validate")
		update_step(
			ai_command,
			STEP_NAMES["workspace_validate"],
			status="Completed",
			progress=100,
			message="No workspace impact — validation not required",
		)
		return {"status": "Completed", "passed": True}

	# 15.4.9: pass the driving CTO Plan (if any) so validate_workspace_sync
	# can also check Requirement 5's "Role visibility is correct" against
	# that plan's AI Factory CTO Plan Workspace Item records — a no-op for
	# any command with no linked CTO Plan (freehand CEO Commands).
	result = validate_workspace_sync(command.project_app, detected, cto_plan=command.cto_plan)

	if result["passed"]:
		_set_validation_status("Passed")
		create_audit_log(ai_command, "Workspace Validation Passed", "Workspace validation passed")
		update_step(ai_command, STEP_NAMES["workspace_validate"], status="Completed", progress=100, message="Workspace validation passed")
		return {"status": "Completed", "passed": True}

	problems_text = "\n- ".join(result["problems"])
	corrective_action = (
		"Recommended corrective action: run Workspace Synchronization again for "
		f"{command.project_app}, add the missing/invalid items listed above to its "
		"Workspace, then re-run Workspace Validation."
	)
	error_message = f"Workspace validation failed:\n- {problems_text}\n\n{corrective_action}"

	create_audit_log(
		ai_command,
		"Workspace Validation Failed",
		"; ".join(result["problems"])[:140],
		event_details=f"{error_message}"[:4000],
	)

	settings = get_effective_settings(command.project_app)

	if cint(settings.get("enforce_workspace_validation")):
		_set_validation_status("Failed")
		frappe.throw(error_message)

	# 15.4.7 — enforce_workspace_validation is disabled: the failure is fully
	# recorded (status field, step, audit trail) but must not fail Final
	# Result, and must not raise — the caller (the pipeline dispatcher)
	# continues on exactly as if this stage had returned normally. (15.4.8:
	# the next stage after this is Final Result itself — see STAGE_ORDER —
	# not Knowledge Update, which no longer runs here at all.)
	_set_validation_status("Failed (Non-Blocking)")
	create_audit_log(
		ai_command,
		"Workspace Validation Non-Blocking",
		"Enforce Workspace Validation is disabled — build allowed to continue",
		event_details=error_message[:4000],
		step_name=STEP_NAMES["workspace_validate"],
		status="Warning",
	)
	update_step(
		ai_command,
		STEP_NAMES["workspace_validate"],
		status="Warning",
		progress=100,
		message="Completed With Warning — workspace validation failed but did not block build completion",
		error_summary=error_message[:140],
	)
	return {
		"status": "Warning",
		"passed": False,
		"blocking": False,
		"message": error_message,
	}


WORKSPACE_SYNC_POLICY_MEMORY_CODE = "workspace_synchronization_policy"


def run_knowledge_update(ai_command):
	"""Idempotent upsert of one evergreen AI Factory Agent Memory record
	(memory_scope=Global) capturing the Workspace Synchronization Policy /
	Builder Completion Rules / Definition of Done / Future Workspace
	Standards this build establishes — deliberately an upsert, not a fresh
	insert per execution (every other create_agent_memory call site in this
	app inserts a new row each time; this one evergreen policy note is the
	documented exception, see workspace_sync.py's module docstring — must
	not be copied as a general pattern elsewhere). A narrow update-vs-insert
	race between two concurrent executions both hitting this step is
	accepted as low-frequency and contained, not engineered around.

	15.4.8 — Pipeline Restore: called only from run_knowledge_capture_background,
	strictly AFTER mark_ready_for_frontend_testing has already decided and
	committed Final Result — never from the blocking pipeline dispatch. Still
	never raises (matches memory.py's own explicit principle that
	memory-keeping must never be able to break anything it's observing), but
	now also reports whether the write actually succeeded via its return value
	(status "Completed" vs "Warning") so the caller can log an accurate
	Knowledge Capture Completed/Warning audit event — this function's own
	AI Execution Step row is background/informational either way and never
	feeds back into Final Result."""
	from ai_factory.ai_factory.memory import _contains_sensitive_content

	update_step(ai_command, STEP_NAMES["knowledge_update"], status="Running", progress=50, message="Updating AI Factory knowledge...")

	summary = (
		"Workspace Synchronization Policy, Builder Completion Rules, Definition of Done, and Future "
		"Workspace Standards (Roadmap Build 15.4.6)."
	)
	details = (
		"Workspace Synchronization Policy: every roadmap build that creates or modifies a DocType, "
		"Report, Page, Dashboard, Settings doctype, Number Card, or other user-facing navigation must "
		"synchronize the target app's Workspace before the build is marked complete.\n\n"
		"Builder Completion Rules: a user-facing feature is not complete until it is reachable from the "
		"Workspace — Workspace Synchronization and Workspace Validation both run automatically after "
		"Migration (as part of the Deployment Agent stage). Knowledge capture runs afterward, as a "
		"background/post-processing activity — it never blocks or changes Final Result.\n\n"
		"Definition of Done: every user-facing feature visible from the Workspace; workspace "
		"synchronization completed; migration completed; Runtime Audit updated; Knowledge Center "
		"(Agent Memory) updated in the background after Final Result.\n\n"
		"Future Workspace Standards: add new DocTypes/Reports/Pages into the target app's existing "
		"Workspace via its existing links/shortcuts — never a second Workspace architecture; prefer one "
		"well-known catch-all card over guessing which existing card an item belongs in; drift "
		"reconciliation runs on an hourly sweep, not on every build."
	)

	error_text = None
	try:
		if _contains_sensitive_content(details):
			details = None

		if frappe.db.exists("AI Factory Agent Memory", WORKSPACE_SYNC_POLICY_MEMORY_CODE):

			def _update():
				doc = frappe.get_doc("AI Factory Agent Memory", WORKSPACE_SYNC_POLICY_MEMORY_CODE)
				doc.memory_summary = summary
				doc.memory_details = details
				doc.last_used_at = now_datetime()
				doc.usage_count = cint(doc.usage_count) + 1
				doc.save(ignore_permissions=True)
				frappe.db.commit()

			run_with_deadlock_retry(_update)
		else:

			def _insert():
				doc = frappe.new_doc("AI Factory Agent Memory")
				doc.memory_title = "Workspace Synchronization Policy"
				doc.memory_code = WORKSPACE_SYNC_POLICY_MEMORY_CODE
				doc.agent_code = "knowledge_engineer"
				doc.memory_type = "Coding Standard"
				doc.memory_scope = "Global"
				doc.memory_summary = summary
				doc.memory_details = details
				doc.source_type = "Execution"
				doc.source_reference = ai_command
				doc.is_active = 1
				doc.created_from_execution = 1
				doc.insert(ignore_permissions=True)
				frappe.db.commit()

			run_with_deadlock_retry(_insert)
	except Exception:
		error_text = traceback.format_exc()
		frappe.log_error(title="AI Factory Knowledge Update Failed", message=error_text[:4000])

	if error_text:
		update_step(
			ai_command,
			STEP_NAMES["knowledge_update"],
			status="Warning",
			progress=100,
			message="Knowledge update finished with a warning — memory record could not be fully saved",
			error_summary=error_text[:140],
		)
		return {"status": "Warning", "blocking": False, "error": error_text}

	update_step(ai_command, STEP_NAMES["knowledge_update"], status="Completed", progress=100, message="Knowledge updated")
	return {"status": "Completed", "blocking": False}


@frappe.whitelist()
def mark_ready_for_frontend_testing(ai_command):
	"""Build the execution_summary, mark Final Result Completed, release the
	execution lock, and flag the command for mandatory manual review — this app
	never self-certifies as done."""
	command = frappe.get_doc("AI Command", ai_command)

	steps = frappe.get_all(
		"AI Execution Step", filters={"ai_command": ai_command}, fields=["step_name", "status"], order_by="creation asc"
	)
	# Exclude Final Result itself — it's the outcome reporter we're about to set,
	# not a pipeline stage, and after a successful retry_failed_step it can still
	# carry a stale "Failed" status from the earlier failed attempt.
	#
	# 15.4.8 — Pipeline Restore: also exclude Knowledge Update — it now runs as
	# background post-processing strictly AFTER this function returns (see
	# _enqueue_knowledge_capture), so on first pass its step is just sitting at
	# the doctype default ("Waiting") anyway; the exclusion is what guarantees
	# that on a LATER retry of some earlier stage, a stale Warning/Completed
	# status left behind by a previous background knowledge-capture run can
	# never retroactively flip this execution's Final Result.
	non_blocking_steps = (STEP_NAMES["result"], STEP_NAMES["knowledge_update"])
	failed = [s for s in steps if s.status == "Failed" and s.step_name not in non_blocking_steps]
	# 15.4.7: a step left at "Warning" (currently only ever Workspace
	# Validation, with enforce_workspace_validation disabled) is a recorded,
	# non-blocking problem — genuine blocking failures (Claude Code, tests,
	# build, migrate, safety, any other runtime exception) still always land
	# in `failed` above and always win, regardless of any warning also present.
	warned = [s for s in steps if s.status == "Warning" and s.step_name not in non_blocking_steps]

	if failed:
		final_status = "Failed"
	elif warned:
		final_status = "Completed With Warnings"
	else:
		final_status = "Completed"

	warning_note = (
		"\n\n## Warnings\nWorkspace Validation failed but did not block build completion "
		"(Enforce Workspace Validation is disabled). See the Workspace Validation step log "
		"and Runtime Audit for the full validation error.\n"
		if final_status == "Completed With Warnings"
		else ""
	)

	summary = f"""# Execution {final_status}

## Status
{final_status}
{warning_note}
## Files Changed
{_short(command.files_changed)}

## Test Result
{_short(command.test_result)}

## Build Result
{_short(command.build_result)}

## Migration Result
{_short(command.migrate_result)}

## Frontend Manual Testing
Open Frappe/ERPNext frontend and verify the requested feature.

## Manual Review Required
Yes
"""

	def _write():
		doc = frappe.get_doc("AI Command", ai_command)
		doc.execution_summary = summary
		doc.final_result = summary
		doc.requires_manual_review = 1
		doc.status = final_status
		doc.completed_at = now_datetime()
		doc.is_running = 0
		doc.cancel_requested = 0
		doc.save(ignore_permissions=True)
		frappe.db.commit()

	# This is the pipeline's normal lock-release point (is_running=0) — retried
	# like every other AI Command write so a transient deadlock here can never
	# leave the execution lock stuck on.
	run_with_deadlock_retry(_write)

	if final_status == "Completed":
		health_status, health_message = "Healthy", "Execution completed"
	elif final_status == "Completed With Warnings":
		health_status, health_message = "Warning", "Execution completed with a non-blocking Workspace Validation warning"
	else:
		health_status, health_message = "Warning", "Execution finished with a failed step"

	update_command_runtime_health(ai_command, health_status, health_message)

	update_step(
		ai_command,
		STEP_NAMES["result"],
		status="Completed",
		progress=100,
		message="Ready for frontend manual testing"
		if final_status != "Completed With Warnings"
		else "Ready for frontend manual testing — completed with a non-blocking Workspace Validation warning",
	)

	if final_status == "Completed":
		create_audit_log(ai_command, "Execution Completed", "Execution completed — ready for frontend manual testing")
	elif final_status == "Completed With Warnings":
		create_audit_log(
			ai_command,
			"Execution Completed",
			"Execution completed with warnings — Workspace Validation did not block build completion",
			status="Completed With Warnings",
		)

	calculate_readiness_score(ai_command)
	_safe_generate_audit_report(ai_command)

	# 15.4.8 — Pipeline Restore: knowledge capture runs strictly AFTER Final
	# Result above has already been decided and committed — a background,
	# post-processing activity, never a visible pipeline stage or a blocking
	# dependency. Skipped for a genuinely Failed execution (nothing useful to
	# capture) and for Plan Only mode (nothing was built/changed) — both
	# already matched the pre-15.4.8 behavior for this step.
	if final_status != "Failed" and command.execution_mode != "Plan Only":
		_enqueue_knowledge_capture(ai_command)

	return {"ai_command": ai_command, "status": final_status}


def _enqueue_knowledge_capture(ai_command):
	"""15.4.8 — Pipeline Restore: schedule run_knowledge_capture_background as
	a genuine background job (queue="short", enqueue_after_commit=True) rather
	than calling it inline — so a slow, warning, or failing knowledge capture
	can never delay or retroactively affect the Final Result that
	mark_ready_for_frontend_testing already committed before this is called.
	Best-effort: an enqueue failure (e.g. queue backend down) is logged, never
	raised — it must not be able to turn an otherwise-successful build into
	anything else."""
	try:
		frappe.enqueue(
			"ai_factory.ai_factory.runtime.run_knowledge_capture_background",
			queue="short",
			timeout=300,
			enqueue_after_commit=True,
			ai_command=ai_command,
		)
	except Exception:
		frappe.log_error(title="AI Factory Knowledge Capture Enqueue Failed", message=traceback.format_exc()[:4000])


@frappe.whitelist()
def run_knowledge_capture_background(ai_command):
	"""15.4.8 — Pipeline Restore: the Knowledge Engineer's actual work
	(run_knowledge_update), run as a background/post-processing job strictly
	after Final Result has already been decided (see
	mark_ready_for_frontend_testing / _enqueue_knowledge_capture) — never a
	visible pipeline stage, never counted in overall progress, and never able
	to change a Completed/Completed With Warnings build to anything else.

	Records its own outcome in the Runtime Audit timeline (Knowledge Capture
	Started/Completed/Warning/Failed Non-Blocking) independently of the
	execution's own audit trail. Never raises — an uncaught exception here
	would only fail this one background job, but the outer try/except plus
	run_knowledge_update's own internal one mean a queue-level or DB hiccup
	still always produces a "Failed Non-Blocking" audit entry instead of a
	silent, unexplained gap."""
	if not frappe.db.exists("AI Command", ai_command):
		return {"status": "Skipped", "reason": "AI Command not found"}

	settings = get_settings()
	if not cint(settings.enable_knowledge_update):
		update_step(
			ai_command, STEP_NAMES["knowledge_update"], status="Skipped", progress=0, message="Knowledge update disabled in settings"
		)
		return {"status": "Skipped"}

	create_audit_log(
		ai_command,
		"Knowledge Capture Started",
		"Starting background knowledge capture",
		step_name=STEP_NAMES["knowledge_update"],
	)

	try:
		result = run_knowledge_update(ai_command) or {}
	except Exception:
		error_text = traceback.format_exc()
		frappe.log_error(title="AI Factory Knowledge Capture Failed", message=error_text[:4000])
		update_step(
			ai_command,
			STEP_NAMES["knowledge_update"],
			status="Warning",
			progress=100,
			message="Knowledge capture failed (non-blocking) — see Runtime Audit",
			error_summary=error_text[:140],
		)
		create_audit_log(
			ai_command,
			"Knowledge Capture Failed Non-Blocking",
			"Knowledge capture failed but did not affect Final Result",
			event_details=error_text[:4000],
			step_name=STEP_NAMES["knowledge_update"],
			status="Warning",
		)
		return {"status": "Failed Non-Blocking", "blocking": False}

	if result.get("status") == "Warning":
		create_audit_log(
			ai_command,
			"Knowledge Capture Warning",
			"Knowledge capture completed with a warning — did not affect Final Result",
			event_details=(result.get("error") or "")[:4000],
			step_name=STEP_NAMES["knowledge_update"],
			status="Warning",
		)
	else:
		create_audit_log(
			ai_command,
			"Knowledge Capture Completed",
			"Background knowledge capture completed",
			step_name=STEP_NAMES["knowledge_update"],
		)

	return result


@frappe.whitelist()
def recalculate_final_result(ai_command):
	"""15.4.7 — safe administrative recovery for a command that was marked
	Failed solely because Workspace Validation was still being enforced as
	blocking at the time (e.g. Enforce Workspace Validation has since been
	turned off). Never touches the original audit trail — the Runtime Error /
	Workspace Validation Failed entries from that run are left exactly as
	they were; this only adds one new audit entry and updates the command's
	current status/final_result.

	Deliberately narrow: only ever fires when every stage other than
	Workspace Validation (and Final Result itself) already Completed/Skipped,
	the command's recorded failed_step is Workspace Validation, and
	Enforce Workspace Validation is currently disabled — never touches a
	command that failed for any other reason, and never runs while
	enforcement is on."""
	settings = get_settings()
	if cint(settings.enforce_workspace_validation):
		frappe.throw("Cannot recalculate: Enforce Workspace Validation is currently enabled.")

	command = frappe.get_doc("AI Command", ai_command)
	if command.status != "Failed":
		frappe.throw("Recalculate Final Result is only available for a Failed execution.")

	if command.failed_step != STEP_NAMES["workspace_validate"]:
		frappe.throw("Recalculate Final Result is only available when Workspace Validation was the recorded failure.")

	steps = frappe.get_all(
		"AI Execution Step", filters={"ai_command": ai_command}, fields=["step_name", "status"], order_by="creation asc"
	)
	# 15.4.8: Knowledge Update is excluded too — it's background post-processing
	# that never even runs for a Failed command (see mark_ready_for_frontend_
	# testing), so it's still sitting at its untouched default status here and
	# must not block recalculation.
	other_stages = [
		s
		for s in steps
		if s.step_name not in (STEP_NAMES["workspace_validate"], STEP_NAMES["result"], STEP_NAMES["knowledge_update"])
	]
	if any(s.status not in ("Completed", "Skipped") for s in other_stages):
		frappe.throw("Recalculate Final Result is only available once every other stage has completed successfully.")

	original_error = command.error_summary or ""

	def _write():
		doc = frappe.get_doc("AI Command", ai_command)
		doc.status = "Completed With Warnings"
		doc.workspace_validation_status = "Failed (Non-Blocking)"
		doc.failed_step = None
		doc.final_result = (
			"# Execution Completed With Warnings (Recalculated)\n\n"
			"Workspace Validation failed but did not block build completion "
			"(Enforce Workspace Validation is disabled).\n\n"
			f"## Original Error\n{original_error}"
		)
		doc.requires_manual_review = 1
		doc.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	update_step(
		ai_command,
		STEP_NAMES["workspace_validate"],
		status="Warning",
		progress=100,
		message="Completed With Warning — recalculated: workspace validation failed but does not block this build",
	)
	update_step(
		ai_command,
		STEP_NAMES["result"],
		status="Completed",
		progress=100,
		message="Recalculated: Completed With Warnings",
	)

	create_audit_log(
		ai_command,
		"Final Result Recalculated",
		"Final Result recalculated to Completed With Warnings (Workspace Validation non-blocking)",
		event_details=original_error[:4000],
		status="Completed With Warnings",
	)

	update_command_runtime_health(ai_command, "Warning", "Execution completed with a non-blocking Workspace Validation warning")
	publish_update(ai_command)
	_safe_generate_audit_report(ai_command)

	return {"ai_command": ai_command, "status": "Completed With Warnings"}


@frappe.whitelist()
def get_execution_result(ai_command):
	"""Return the command, plan, steps, and per-agent logs/results for a single AI Command."""
	if not frappe.db.exists("AI Command", ai_command):
		frappe.throw(f"AI Command {ai_command} not found")

	command = frappe.get_doc("AI Command", ai_command).as_dict()
	steps = frappe.get_all(
		"AI Execution Step",
		filters={"ai_command": ai_command},
		fields=STEP_FIELDS,
		order_by="creation asc",
	)

	def _step_log(name):
		for s in steps:
			if s.step_name == name:
				return s.log_output
		return None

	settings = get_settings()

	return {
		"ai_command": command,
		"ai_cto_plan": command.get("ai_cto_plan"),
		"steps": steps,
		"claude_logs": _step_log(STEP_NAMES["claude"]),
		"test_logs": _step_log(STEP_NAMES["test"]),
		"build_logs": _step_log(STEP_NAMES["build"]),
		"migrate_logs": _step_log(STEP_NAMES["migrate"]),
		"files_changed": command.get("files_changed"),
		"git_diff_summary": command.get("git_diff_summary"),
		"final_result": command.get("final_result"),
		"execution_summary": command.get("execution_summary"),
		"settings": {
			"enable_claude_execution": cint(settings.enable_claude_execution),
			"enable_test_execution": cint(settings.enable_test_execution),
			"enable_real_development": cint(settings.enable_real_development),
			"enable_bench_build": cint(settings.enable_bench_build),
			"enable_bench_migrate": cint(settings.enable_bench_migrate),
		},
	}


# ---------------------------------------------------------------------------
# Whitelisted API — Wave 4: frontend validation checklist
# ---------------------------------------------------------------------------


@frappe.whitelist()
def generate_frontend_validation_checklist(ai_command):
	"""Create the AI Frontend Validation Item records and save a readable checklist
	into AI Command.frontend_validation_checklist. Called from create_cto_plan right
	after the AI CTO plan is generated — never at command creation time."""
	create_default_validation_items(ai_command)

	items = frappe.get_all(
		"AI Frontend Validation Item",
		filters={"ai_command": ai_command},
		fields=["sequence", "item_title", "item_description"],
		order_by="sequence asc",
	)

	lines = ["# Frontend Validation Checklist", ""]
	for item in items:
		lines.append(f"{item.sequence}. {item.item_title}")
		if item.item_description:
			lines.append(f"   - {item.item_description}")
	checklist_text = "\n".join(lines)

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		command.frontend_validation_checklist = checklist_text
		if not command.frontend_validation_status:
			command.frontend_validation_status = "Not Started"
		command.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	publish_update(ai_command)

	return {"ai_command": ai_command, "items": len(items), "checklist": checklist_text}


@frappe.whitelist()
def get_frontend_validation_items(ai_command):
	"""Return the checklist items for a command, in sequence order."""
	return frappe.get_all(
		"AI Frontend Validation Item",
		filters={"ai_command": ai_command},
		fields=["name", "sequence", "item_title", "item_description", "status", "tested_by", "tested_at", "notes"],
		order_by="sequence asc",
	)


@frappe.whitelist()
def update_frontend_validation_item(item_name, status, notes=None):
	"""Update one checklist item's status/notes, then recalculate the parent
	AI Command's overall frontend_validation_status."""

	def _write():
		item = frappe.get_doc("AI Frontend Validation Item", item_name)
		item.status = status
		if notes is not None:
			item.notes = notes
		item.tested_by = frappe.session.user
		item.tested_at = now_datetime()
		item.save(ignore_permissions=True)
		frappe.db.commit()
		return item

	item = run_with_deadlock_retry(_write)

	ai_command = item.ai_command
	new_status = _recalculate_frontend_validation_status(ai_command)

	create_audit_log(ai_command, "Frontend Validated", f"{item.item_title}: {status}", step_name=STEP_NAMES["result"])

	publish_update(ai_command)

	return {"name": item.name, "status": item.status, "frontend_validation_status": new_status}


@frappe.whitelist()
def mark_frontend_validation(ai_command, status, notes=None):
	"""Manually set the OVERALL frontend validation status/notes for a command
	(independent of per-item statuses) — the dashboard's Mark Frontend Passed/
	Failed/Blocked buttons."""

	def _write():
		command = frappe.get_doc("AI Command", ai_command)
		command.frontend_validation_status = status
		if notes is not None:
			command.frontend_validation_notes = notes
		command.frontend_tested_by = frappe.session.user
		command.frontend_tested_at = now_datetime()
		command.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	_update_final_result_message_for_validation(ai_command, status)

	create_audit_log(ai_command, "Frontend Validated", f"Overall frontend validation set to {status}", event_details=notes)

	publish_update(ai_command)

	return {"ai_command": ai_command, "frontend_validation_status": status}


# ---------------------------------------------------------------------------
# Whitelisted API — Wave 4: runtime health + consolidated dashboard refresh
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_runtime_health(ai_command=None):
	"""Lightweight liveness check: bench/target path/Claude CLI/bench command
	availability, plus the last command's status and any live/failed steps."""
	settings = get_settings()
	checks = []

	def add_check(label, ok, detail=None):
		checks.append({"label": label, "ok": bool(ok), "detail": detail})

	bench_path = settings.get("bench_path") or get_bench_path()
	add_check("Bench Path", bench_path and os.path.isdir(bench_path), bench_path)

	target_app_path = None
	target_ok = False
	try:
		target_app_path = get_target_app_path(settings)
		target_ok = os.path.isdir(target_app_path)
	except Exception as e:
		target_app_path = str(e)
	add_check("Target App Path", target_ok, target_app_path)

	claude_binary = settings.get("claude_code_command") or "claude"
	claude_which = run_process(["which", claude_binary], cwd=bench_path, timeout_seconds=15)
	add_check("Claude CLI", claude_which.get("returncode") == 0, claude_binary)

	bench_which = run_process(["which", "bench"], cwd=bench_path, timeout_seconds=15)
	add_check("Bench", bench_which.get("returncode") == 0, "bench")

	target_command = ai_command
	if not target_command:
		latest = frappe.get_all("AI Command", fields=["name"], order_by="creation desc", limit=1)
		target_command = latest[0].name if latest else None

	last_status = frappe.db.get_value("AI Command", target_command, "status") if target_command else None
	add_check("Last Execution", last_status != "Failed", last_status or "No commands yet")

	live_filters = {"is_live": 1}
	if target_command:
		live_filters["ai_command"] = target_command
	live_steps = frappe.get_all("AI Execution Step", filters=live_filters, fields=["name", "step_name", "ai_command"])
	# Not added via add_check: this is informational (Yes/No), not a pass/fail
	# dependency check, and the dashboard renders it separately from live_steps.

	failed_filters = {"status": "Failed"}
	if target_command:
		failed_filters["ai_command"] = target_command
	failed_steps = frappe.get_all("AI Execution Step", filters=failed_filters, fields=["name"])

	hard_failures = [c for c in checks if not c["ok"] and c["label"] in ("Bench Path", "Target App Path", "Claude CLI", "Bench")]

	if hard_failures:
		health_status = "Failed"
		message = "Critical runtime dependency missing: " + ", ".join(c["label"] for c in hard_failures)
	elif failed_steps or last_status == "Failed":
		health_status = "Warning"
		message = "Last execution reported a failure — review step logs."
	else:
		health_status = "Healthy"
		message = "All runtime checks passed."

	# This is called on every dashboard poll (every few seconds) — only persist
	# when the health snapshot actually changed, so steady-state polling stops
	# writing to the AI Command row on every single refresh (a direct source of
	# concurrent-write/deadlock pressure, since the runtime engine is very
	# likely writing to that same row at the same time).
	if target_command:
		current_status, current_message = frappe.db.get_value(
			"AI Command", target_command, ["runtime_health_status", "last_runtime_message"]
		) or (None, None)
		if current_status != health_status or (current_message or "") != (message or "")[:140]:
			update_command_runtime_health(target_command, health_status, message)

	return {
		"health_status": health_status,
		"message": message,
		"checks": checks,
		"live_steps": live_steps,
		"failed_steps": len(failed_steps),
		"ai_command": target_command,
	}


@frappe.whitelist()
def refresh_dashboard(ai_command=None):
	"""One-call dashboard payload: base command/steps/logs/summary (same as
	ai_factory.api.get_dashboard_data) plus frontend validation items, runtime
	health, a compact per-step log summary, active executions, the error summary
	(if the command has failed), reference-only test command templates, this
	execution's agent assignments, the latest active Agent Memory records
	(system-wide, not scoped to target_command — see get_relevant_agent_memories),
	a rolled-up skills/tools registry summary (see get_skills_tools_summary),
	a rolled-up agent performance summary (see get_agent_performance_summary),
	the latest active Agent Handoffs (see get_recent_handoffs), a rolled-up
	learning/specialization summary (see get_specialization_dashboard_summary),
	a rolled-up certification/readiness summary (see
	get_certification_dashboard_summary), a rolled-up role-profile
	completeness summary (see get_role_profile_dashboard_summary), and a
	rolled-up per-project health summary (see get_project_health_summary)."""
	data = get_dashboard_data(ai_command)
	target_command = (data.get("command") or {}).get("name") or ai_command

	data["validation_items"] = get_frontend_validation_items(target_command) if target_command else []
	data["runtime_health"] = get_runtime_health(target_command)
	data["step_summary"] = summarize_step_logs(target_command) if target_command else []
	data["active_executions"] = get_active_executions()
	data["error_summary"] = summarize_errors(target_command) if target_command else None
	# 15.4.7 — non-blocking Workspace Validation warning, when there is no
	# blocking failure at all (error_summary above already covers that case).
	data["warning_summary"] = summarize_warnings(target_command) if target_command else None
	data["test_command_templates"] = get_test_command_templates()
	data["agent_assignments"] = get_execution_agent_assignments(target_command) if target_command else []
	# 15.1.4 — latest active memories overall (not scoped to target_command),
	# same "recent highlights" convention as recent_commands/active_executions.
	data["agent_memories"] = get_relevant_agent_memories(limit=5)
	# 15.1.5 — rolled-up counts only (see get_skills_tools_summary's own
	# docstring for why it's permission-agnostic); never raw skill/tool rows.
	data["skills_tools_summary"] = get_skills_tools_summary()
	# 15.1.6 — rolled-up counts + top/attention agent lists only (see
	# get_agent_performance_summary's own docstring for why it's
	# permission-agnostic); never a raw AI Factory Agent KPI listing.
	data["agent_performance_summary"] = get_agent_performance_summary()
	# 15.1.7 — latest active handoffs overall (not scoped to target_command),
	# same "recent highlights" convention as agent_memories above.
	data["agent_handoffs"] = get_recent_handoffs(limit=5)
	# 15.1.8 — rolled-up counts + top/improved/low-confidence agent lists
	# only (see get_specialization_dashboard_summary's own docstring for why
	# it's permission-agnostic); never a raw Specialization/Learning Event
	# listing.
	data["specialization_summary"] = get_specialization_dashboard_summary()
	# 15.1.9 — rolled-up counts + latest readiness checks only (see
	# get_certification_dashboard_summary's own docstring for why it's
	# permission-agnostic); never a raw Certification/Readiness Check
	# listing.
	data["certification_summary"] = get_certification_dashboard_summary()
	# 15.1.10 — rolled-up counts only (see get_role_profile_dashboard_summary's
	# own docstring for why it's permission-agnostic); never a raw agent
	# listing.
	data["role_profile_summary"] = get_role_profile_dashboard_summary()
	# 15.2.0 — Roadmap Runner foundation: rolled-up progress only (see
	# get_roadmap_progress's own docstring for why it never raises); purely
	# informational for the Development Roadmap card, never executes anything.
	from ai_factory.ai_factory.roadmap import get_roadmap_progress

	data["roadmap_progress"] = get_roadmap_progress()

	# 15.2.1 — AI CTO Planning Engine: attach the latest plan for the
	# roadmap's next build (if any) onto the same roadmap_progress payload.
	# Wrapped defensively — a planning-lookup failure must never break the
	# rest of the dashboard.
	try:
		next_build = (data["roadmap_progress"] or {}).get("next_build")
		if next_build:
			from ai_factory.ai_factory.cto_planning import get_latest_cto_plan

			data["roadmap_progress"]["latest_plan"] = get_latest_cto_plan(build_version=next_build.get("build_version"))
		else:
			data["roadmap_progress"]["latest_plan"] = None
	except Exception:
		data["roadmap_progress"]["latest_plan"] = None

	# 15.2.2 — Autonomous Build Controller: rolled-up controller status only
	# (see get_build_controller_summary's own docstring for why it never
	# raises); purely informational for the Build Controller card, never
	# executes anything itself.
	try:
		from ai_factory.ai_factory.build_controller import get_build_controller_summary

		data["build_controller_summary"] = get_build_controller_summary()
	except Exception:
		data["build_controller_summary"] = None

	# 15.3.4 — Project Health Summary: rolled-up per-project health only
	# (see get_project_health_summary's own docstring for why it never
	# raises); never a raw per-execution listing.
	try:
		from ai_factory.ai_factory.project_health import get_project_health_summary

		data["project_health_summary"] = get_project_health_summary()
	except Exception:
		data["project_health_summary"] = []

	# 15.4.4 — Work Order Dashboard: this execution's own Work Orders (15.4.0),
	# same "scoped to target_command" convention as agent_assignments above —
	# a status-count summary (see get_work_order_summary's own docstring for
	# why it never raises) plus the ordered list itself for the card's table.
	try:
		from ai_factory.ai_factory.work_order import get_work_order_summary, get_work_orders_for_command

		data["work_order_summary"] = get_work_order_summary(target_command) if target_command else {"total": 0}
		data["work_orders"] = get_work_orders_for_command(target_command) if target_command else []
	except Exception:
		data["work_order_summary"] = {"total": 0}
		data["work_orders"] = []

	# 15.5.5 — Orchestrator Dashboard Summary: rolled-up, system-wide
	# active/queued/completed orchestrated multi-agent run counts only (see
	# get_orchestrator_dashboard_summary's own docstring for why it never
	# raises and never leaks a raw Work Order listing) — not scoped to
	# target_command, same "system-wide rollup" convention as
	# skills_tools_summary/project_health_summary above.
	try:
		from ai_factory.ai_factory.orchestrator import get_orchestrator_dashboard_summary

		data["orchestrator_summary"] = get_orchestrator_dashboard_summary()
	except Exception:
		data["orchestrator_summary"] = None

	# 15.5.7 — Workspace Live Reconciliation and Certification: re-verifies
	# every Phase 2.5 Build Controller's recorded workspace_validation_status
	# against the Workspace's actual, live contents (see
	# workspace_sync.reconcile_phase_2_5_build_controllers's own docstring —
	# read-only, never writes to a Build Controller record). Purely
	# informational for the Dashboard card; never raises.
	try:
		from ai_factory.ai_factory.workspace_sync import reconcile_phase_2_5_build_controllers

		data["phase_2_5_workspace_reconciliation"] = reconcile_phase_2_5_build_controllers()
	except Exception:
		data["phase_2_5_workspace_reconciliation"] = None

	return data


# ---------------------------------------------------------------------------
# Whitelisted API — Wave 5: execution locking, cancel, retry
# ---------------------------------------------------------------------------


@frappe.whitelist()
def cancel_execution(ai_command):
	"""Request cancellation of a running AI Command. Cooperative only — an
	already-running subprocess (Claude/Test/Build/Migrate) is never force-killed
	this wave; the pipeline checks should_cancel() between stages and stops the
	NEXT one from starting."""
	settings = get_settings()
	if not cint(settings.allow_cancel_execution):
		create_audit_log(ai_command, "Safety Blocked", "Cancel execution blocked — allow_cancel_execution is disabled")
		frappe.throw("Cancelling execution is disabled in AI Factory Settings")

	command = frappe.get_doc("AI Command", ai_command)
	if not cint(command.is_running):
		frappe.throw("This AI Command is not currently running")

	safe_update_command(
		ai_command,
		{"cancel_requested": 1, "cancelled_by": frappe.session.user, "cancelled_at": now_datetime()},
	)

	create_audit_log(ai_command, "Execution Cancelled", f"Cancellation requested by {frappe.session.user}")

	return {"ai_command": ai_command, "cancel_requested": 1}


@frappe.whitelist()
def retry_failed_step(ai_command):
	"""Retry the AI Command's most recently failed step, then continue the
	remaining pipeline stages if the retry succeeds. Only supports the resumable
	stages (Preflight Check, Claude Code Agent, File Change Capture, Test Runner,
	Build Runner, Migration Runner) — AI CTO Agent is never auto-retried; start a
	new execution instead if plan generation itself failed."""
	settings = get_settings()
	if not cint(settings.allow_retry_failed_step):
		create_audit_log(ai_command, "Safety Blocked", "Retry blocked — allow_retry_failed_step is disabled")
		frappe.throw("Retrying failed steps is disabled in AI Factory Settings")

	allowed, lock_message = check_execution_lock(ai_command)
	if not allowed:
		create_audit_log(ai_command, "Safety Blocked", lock_message)
		frappe.throw(EXECUTION_BUSY_MESSAGE)

	failed_step_name = get_failed_step(ai_command)
	if not failed_step_name:
		frappe.throw("No failed step found to retry")

	if failed_step_name not in _STEP_NAME_TO_STAGE_KEY:
		frappe.throw(f"{failed_step_name} cannot be retried directly. Start a new execution instead.")

	def _write_command():
		# Same double-check-before-acquire as start_development_execution — closes
		# most of the check/write race window right before is_running flips to 1.
		allowed, lock_message = check_execution_lock(ai_command)
		if not allowed:
			frappe.throw(EXECUTION_BUSY_MESSAGE)

		command = frappe.get_doc("AI Command", ai_command)
		command.retry_count = cint(command.retry_count) + 1
		command.cancel_requested = 0
		command.is_running = 1
		command.failed_step = ""
		command.error_summary = ""
		command.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_write_command)

	step_matches = frappe.get_all(
		"AI Execution Step",
		filters={"ai_command": ai_command, "step_name": failed_step_name},
		fields=["name"],
		order_by="creation desc",
		limit=1,
	)
	if step_matches:

		def _write_step():
			step_doc = frappe.get_doc("AI Execution Step", step_matches[0].name)
			step_doc.retry_count = cint(step_doc.retry_count) + 1
			step_doc.status = "Waiting"
			step_doc.has_error = 0
			step_doc.error_summary = ""
			step_doc.save(ignore_permissions=True)
			frappe.db.commit()

		run_with_deadlock_retry(_write_step)

	# Final Result may still carry a stale Failed status from the original failed
	# attempt — reset it so the dashboard doesn't show "Failed" while the retry is
	# actually in progress (mark_ready_for_frontend_testing sets its real outcome
	# once the retried pipeline finishes).
	update_step(ai_command, STEP_NAMES["result"], status="Waiting", progress=0, message="Retrying — awaiting new result", append_log=False)

	create_audit_log(ai_command, "Step Retried", f"Retrying {failed_step_name}", step_name=failed_step_name)
	publish_update(ai_command)

	timeout_seconds = cint(settings.command_timeout_seconds) or 900
	job_timeout = max(3600, timeout_seconds * 4 + 900)

	frappe.enqueue(
		"ai_factory.ai_factory.runtime.rerun_step",
		queue="long",
		timeout=job_timeout,
		enqueue_after_commit=True,
		ai_command=ai_command,
		step_name=failed_step_name,
	)

	return {"ai_command": ai_command, "retrying": failed_step_name}


@frappe.whitelist()
def get_active_executions():
	"""Return all AI Commands currently marked is_running=1, for the dashboard's
	active-execution indicator and the Command Center's running-warning banner."""
	return frappe.get_all(
		"AI Command",
		filters={"is_running": 1},
		fields=["name", "command_title", "status", "execution_mode", "cancel_requested", "started_at"],
		order_by="started_at desc",
	)


def clear_stale_execution_locks():
	"""Scheduled safety net (hourly — see hooks.scheduler_events): release
	AI Command.is_running for any command that's been "running" for far longer
	than any legitimately configured execution could take — the background
	worker that owned the lock almost certainly crashed or was killed, so
	nothing else will ever release it. Every normal finish path already
	releases the lock itself (mark_ready_for_frontend_testing / _handle_failure
	/ stop_if_cancel_requested / _release_lock_on_unexpected_error); this only
	catches the case where none of those ever got to run at all.

	Never touches a command still inside its own configured timeout window: the
	threshold mirrors (with extra headroom) the job_timeout used when the
	execution was enqueued, and `modified` keeps advancing throughout a real
	run (stage transitions, health snapshots, log batches all save the row), so
	a genuinely active execution's AI Command never goes this long untouched."""
	settings = get_settings()
	timeout_seconds = cint(settings.command_timeout_seconds) or 900
	stale_after_seconds = max(3600, timeout_seconds * 4 + 1800)
	cutoff = now_datetime() - timedelta(seconds=stale_after_seconds)

	stale = frappe.get_all(
		"AI Command",
		filters={"is_running": 1, "modified": ["<", cutoff]},
		fields=["name"],
	)

	for row in stale:
		def _write(name=row.name):
			doc = frappe.get_doc("AI Command", name)
			if not cint(doc.is_running):
				return False
			doc.status = "Failed"
			doc.is_running = 0
			doc.cancel_requested = 0
			doc.requires_manual_review = 1
			doc.error_summary = (
				f"Execution lock cleared automatically after being stuck for over {stale_after_seconds // 60} "
				"minutes (the background worker running it likely stopped)."
			)[:1900]
			doc.save(ignore_permissions=True)
			frappe.db.commit()
			return True

		try:
			if run_with_deadlock_retry(_write):
				create_audit_log(row.name, "Runtime Error", "Stale execution lock automatically cleared", status="Failed")
				publish_update(row.name)
		except Exception:
			frappe.log_error(title="AI Factory Stale Lock Clear Failed", message=traceback.format_exc()[:4000])


# ---------------------------------------------------------------------------
# Whitelisted API — Wave 5: MVP readiness, audit report, test templates
# ---------------------------------------------------------------------------


@frappe.whitelist()
def check_mvp_readiness(ai_command=None):
	"""Run the MVP readiness checklist (system + execution readiness) and, if
	ai_command is given, save the resulting score onto it."""
	result = _compute_mvp_readiness()
	if ai_command:
		def _write():
			frappe.db.set_value("AI Command", ai_command, "readiness_score", result["readiness_score"])
			frappe.db.commit()

		run_with_deadlock_retry(_write)
	return result


@frappe.whitelist()
def generate_runtime_audit_report(ai_command):
	"""Build a human-readable audit report (timeline + steps + safety + output
	summary + errors + readiness score) and save it into AI Command.runtime_audit_report."""
	command = frappe.get_doc("AI Command", ai_command)

	logs = frappe.get_all(
		"AI Runtime Audit Log",
		filters={"ai_command": ai_command},
		fields=["event_type", "event_message", "event_details", "step_name", "status", "actor", "timestamp"],
		order_by="timestamp asc",
	)

	def _timeline_line(l):
		line = (
			f"- [{frappe.utils.format_datetime(l.timestamp, 'yyyy-MM-dd HH:mm:ss') if l.timestamp else ''}] "
			f"{l.event_type}{' (' + l.step_name + ')' if l.step_name else ''}: {l.event_message or ''}"
		)
		# Runtime Error entries (and any other event carrying event_details, e.g. a
		# roadmap prompt preview) are otherwise silently dropped from this report —
		# only event_message (140 chars) was ever interpolated here, so a failed
		# Claude Code Agent step used to show just its short summary even though
		# the full diagnostic (_format_claude_failure_report) was sitting right
		# there in event_details. Indent it as a sub-block under the timeline entry.
		if l.event_details:
			indented = "\n".join(f"    {row}" for row in l.event_details[:4000].splitlines())
			line += f"\n{indented}"
		return line

	timeline = (
		"\n".join(_timeline_line(l) for l in logs)
		or "(no audit events recorded)"
	)

	steps = frappe.get_all(
		"AI Execution Step",
		filters={"ai_command": ai_command},
		fields=["step_name", "status", "duration_seconds", "retry_count", "has_error"],
		order_by="creation asc",
	)
	steps_text = (
		"\n".join(
			f"- {s.step_name}: {s.status} (duration: {s.duration_seconds or 0}s, retries: {s.retry_count or 0}"
			f"{', ERROR' if s.has_error else ''})"
			for s in steps
		)
		or "(no steps found)"
	)

	assignments = get_execution_agent_assignments(ai_command)
	assignments_text = (
		"\n".join(
			f"- {a.agent_name} — {a.role_in_execution or '(no role)'}: {a.assignment_status}" for a in assignments
		)
		or "(no agent assignments recorded)"
	)

	# 15.1.3 — role-based Claude Code execution: which agent Claude ran as
	# for the Builder role, whether a prompt actually got compiled for it,
	# and how that step/assignment finished. Debug-only: this never stores
	# the full compiled prompt text, only the resolved template's code.
	builder_assignment = next((a for a in assignments if a.role_in_execution == "Builder"), None)
	claude_step_status = next((s.status for s in steps if s.step_name == STEP_NAMES["claude"]), "(not run)")
	if builder_assignment:
		claude_execution_text = (
			f"- Selected Agent Code: {builder_assignment.agent_code or '(none)'}\n"
			f"- Selected Agent Name: {builder_assignment.agent_name or '(none)'}\n"
			f"- Prompt Template Used: {builder_assignment.prompt_template_used or '(none — identity/permissions only)'}\n"
			f"- Compiled Prompt Generated: {'true' if cint(builder_assignment.compiled_prompt_generated) else 'false'}\n"
			f"- Claude Code Execution Status: {claude_step_status}\n"
			f"- Assignment Status: {builder_assignment.assignment_status}"
		)
	else:
		claude_execution_text = "(no Builder agent assignment recorded for this execution)"

	# 15.4.6 — Workspace Synchronization. workspace_impact_expected is the
	# CTO Plan's advisory-only, pre-execution prediction (never a gate — see
	# workspace_sync.py); workspace_sync_result/workspace_validation_status
	# are this execution's real, diff-based outcome.
	cto_plan_impact_text = "(no linked CTO Plan for this execution)"
	if command.cto_plan:
		plan_impact = frappe.db.get_value(
			"AI Factory CTO Plan", command.cto_plan, ["workspace_impact_expected", "workspace_impact_notes"], as_dict=True
		)
		if plan_impact:
			cto_plan_impact_text = (
				f"{'Yes' if cint(plan_impact.workspace_impact_expected) else 'No'}"
				f"{' — ' + plan_impact.workspace_impact_notes if plan_impact.workspace_impact_notes else ''}"
			)
	workspace_sync_text = (
		f"- Workspace Impact Expected (CTO Plan, advisory-only): {cto_plan_impact_text}\n"
		f"- Workspace Sync Result: {_short(command.workspace_sync_result, 500)}\n"
		f"- Workspace Validation Status: {command.workspace_validation_status or 'Not Required'}"
	)

	# 15.1.4 — Agent Memory & Runtime Context Foundation. Looked up fresh here
	# rather than passed in, so this reports the truth regardless of whether
	# _safe_create_memory_from_execution ran moments ago or this report is a
	# manual on-demand refresh long after the execution finished.
	memory_match = frappe.get_all(
		"AI Factory Agent Memory",
		filters={"execution_id": ai_command},
		fields=["name", "memory_type"],
		order_by="creation desc",
		limit=1,
	)
	memory_created = bool(memory_match)
	memory_reference = memory_match[0].name if memory_match else None
	memory_text = (
		f"- Memory Created: true\n- Memory Reference: {memory_reference}"
		if memory_created
		else "- Memory Created: false\n- Memory Reference: (none)"
	)

	# 15.1.6 — Agent Performance & KPIs. Looked up fresh here (not passed
	# through in-process state), same convention as the Agent Memory section
	# above — this reports the truth whether the KPI recalculation triggered
	# moments ago by the Builder assignment's on_update hook, or this report
	# is a manual on-demand refresh long after the execution finished.
	agent_kpi = get_agent_kpi(builder_assignment.agent_code, "All Time") if builder_assignment and builder_assignment.agent_code else None
	agent_performance_text = (
		f"- Agent KPI Updated: {'true' if agent_kpi else 'false'}\n"
		f"- Performance Grade After Execution: {agent_kpi.get('performance_grade') if agent_kpi else '(not rated yet)'}\n"
		f"- Success Rate After Execution: {flt(agent_kpi.get('success_rate')) if agent_kpi else 0}%"
	)

	# 15.1.7 — Agent Collaboration & Handoffs. Looked up fresh here, same
	# convention as the Agent Memory/Agent Performance sections above.
	handoff_summary = get_execution_handoff_summary(ai_command)
	handoffs_list_text = (
		"\n".join(
			f"- {h.handoff_type}: {h.get('from_agent_name') or 'System'} -> {h.get('to_agent_name')} "
			f"({h.handoff_status}, {h.priority}) — {h.summary}"
			for h in handoff_summary["handoffs"]
		)
		or "(no handoffs recorded)"
	)
	handoffs_text = (
		f"- Handoffs Created: {handoff_summary['handoffs_created']}\n"
		f"- Handoffs Completed: {handoff_summary['handoffs_completed']}\n"
		f"- Blocked Handoffs: {handoff_summary['blocked_handoffs']}\n"
		f"- Rejected Handoffs: {handoff_summary['rejected_handoffs']}\n\n"
		f"{handoffs_list_text}"
	)

	# 15.1.8 — Agent Learning & Specialization. Looked up fresh here, same
	# convention as the Agent Memory/Performance/Handoffs sections above.
	learning_summary = get_execution_learning_summary(ai_command)
	top_specialization = learning_summary.get("top_specialization_affected")
	learning_text = (
		f"- Learning Events Created: {learning_summary['learning_events_created']}\n"
		f"- Updated Specializations: {learning_summary['updated_specializations']}\n"
		f"- Top Specialization Affected: "
		+ (
			f"{top_specialization['agent_code']} — {top_specialization['specialization_category']} "
			f"({top_specialization['event_count']} event(s))"
			if top_specialization
			else "(none)"
		)
	)

	# 15.1.9 — Agent Certification & Readiness. Looked up fresh here, same
	# convention as the Agent Performance section above — this reports the
	# Builder agent's certification as it stands right now, not a snapshot
	# taken earlier in the pipeline.
	builder_certification = (
		get_agent_certification_status(builder_assignment.agent_code) if builder_assignment and builder_assignment.agent_code else None
	)
	if not builder_certification:
		certification_warning = "None (no certification data yet — Phase 1 compatibility)"
		certification_text = (
			"- Certification Status: (not certified yet)\n"
			"- Readiness Level: (not certified yet)\n"
			"- Certification Score: 0%\n"
			f"- Warning/Block: {certification_warning}"
		)
	else:
		cert_status = builder_certification.get("certification_status")
		if cert_status in ("Failed", "Revoked"):
			certification_warning = f"BLOCKED — certification status is {cert_status}"
		elif cert_status == "Certified with Conditions":
			certification_warning = "Conditions apply — see certification record"
		else:
			certification_warning = "None"
		certification_text = (
			f"- Certification Status: {cert_status}\n"
			f"- Readiness Level: {builder_certification.get('readiness_level')}\n"
			f"- Certification Score: {flt(builder_certification.get('certification_score'))}%\n"
			f"- Warning/Block: {certification_warning}"
		)

	score = calculate_readiness_score(ai_command)
	settings = get_settings()

	report = f"""# AI Factory Runtime Audit Report

## Execution ID
{command.name}

## Command
{command.command_title}

## Target App
{command.project_app or "(not set)"}

## Execution Mode
{command.execution_mode or "(not set)"}

## Started At
{frappe.utils.format_datetime(command.started_at, "yyyy-MM-dd HH:mm:ss") if command.started_at else "(not started)"}

## Completed At
{frappe.utils.format_datetime(command.completed_at, "yyyy-MM-dd HH:mm:ss") if command.completed_at else "(not completed)"}

## Final Status
{command.status}

## Timeline
{timeline}

## Steps
{steps_text}

## Agent Assignments
{assignments_text}

## Claude Code Execution
{claude_execution_text}

## Workspace Synchronization
{workspace_sync_text}

## Agent Memory
{memory_text}

## Agent Performance
{agent_performance_text}

## Agent Handoffs
{handoffs_text}

## Agent Learning
{learning_text}

## Agent Certification
{certification_text}

## Safety
- Target app path restricted to: {settings.get("allowed_project_path") or "(not configured)"}
- Blocked command patterns: {", ".join(BLOCKED_COMMAND_PATTERNS)}
- Git push: disabled (never invoked)
- Deployment: disabled (never invoked)
- Real development: {"enabled" if cint(settings.enable_real_development) else "disabled"}

## Output Summary
- Files Changed: {_short(command.files_changed, 300)}
- Test Result: {_short(command.test_result, 300)}
- Build Result: {_short(command.build_result, 300)}
- Deployment / Install Result: {_short(command.migrate_result, 300)}
- Frontend Validation: {command.frontend_validation_status or "Not Started"}

## Errors
{command.error_summary or "(no errors recorded)"}

## MVP Readiness Score
{score}%
"""

	def _write():
		frappe.db.set_value("AI Command", ai_command, "runtime_audit_report", report)
		frappe.db.commit()

	run_with_deadlock_retry(_write)

	publish_update(ai_command)

	return {"ai_command": ai_command, "report": report}


@frappe.whitelist()
def get_test_command_templates():
	"""Reference-only command templates for the dashboard. Never executed
	automatically — only via configured settings or an explicit safe method call
	(run_smoke_test, run_tests, run_build, run_migrate)."""
	settings = get_settings()
	site = settings.get("site_name") or detect_site_name() or "[site_name]"
	return [
		{"label": "Smoke Test", "command": "bench --site all list-apps"},
		{"label": "App Test", "command": f"bench --site {site} test-app ai_assistant"},
		{"label": "Build", "command": "bench build"},
		{"label": "Migrate", "command": f"bench --site {site} migrate"},
		{"label": "Clear Cache", "command": f"bench --site {site} clear-cache"},
		{"label": "Restart", "command": "bench restart"},
	]


@frappe.whitelist()
def run_smoke_test(ai_command):
	"""Run AI Factory Settings.smoke_test_command (a manually-triggered, read-only
	sanity check independent of the main pipeline), streamed into the Test Runner
	step, saved into test_result."""
	settings = get_settings()

	smoke_command_text = (settings.get("smoke_test_command") or DEFAULT_TEST_COMMAND).strip()
	validate_safe_command(smoke_command_text)

	paths = get_target_paths(settings)
	command_args = shlex.split(smoke_command_text)

	timeout_seconds = cint(settings.command_timeout_seconds) or 900
	result = stream_process(
		command_args, cwd=paths["bench_path"], timeout_seconds=timeout_seconds, step_name=STEP_NAMES["test"], ai_command=ai_command
	)

	output = trim_log((result.get("stdout") or "").strip(), cint(settings.max_log_chars) or 50000)
	append_command_result(ai_command, "test_result", f"[Smoke Test]\n{output or '(no output)'}")

	passed = result.get("returncode") == 0 and not result.get("timed_out")
	create_audit_log(
		ai_command,
		"Step Completed" if passed else "Step Failed",
		f"Smoke test {'passed' if passed else 'failed'}",
		step_name=STEP_NAMES["test"],
	)

	if result.get("timed_out"):
		frappe.throw("Smoke test timed out")
	if result.get("returncode") != 0:
		frappe.throw(f"Smoke test exited with code {result.get('returncode')}")

	return {"status": "Completed", "stdout": output}


# ---------------------------------------------------------------------------
# Whitelisted API — Wave 5: MVP testing status
# ---------------------------------------------------------------------------


@frappe.whitelist()
def mark_mvp_test_status(ai_command, status, notes=None):
	"""Set AI Command.mvp_test_status/mvp_test_notes. When status=Passed, also
	records accepted_by/accepted_at and an MVP Accepted audit log."""
	values = {"mvp_test_status": status}
	if notes is not None:
		values["mvp_test_notes"] = notes
	if status == "Passed":
		values["accepted_by"] = frappe.session.user
		values["accepted_at"] = now_datetime()

	safe_update_command(ai_command, values)

	if status == "Passed":
		create_audit_log(ai_command, "MVP Accepted", f"MVP accepted by {frappe.session.user}", event_details=notes)

	return {"ai_command": ai_command, "mvp_test_status": status}


@frappe.whitelist()
def accept_mvp_result(ai_command, notes=None):
	"""Convenience wrapper for the dashboard's "Mark MVP Passed" button —
	equivalent to mark_mvp_test_status(ai_command, "Passed", notes)."""
	return mark_mvp_test_status(ai_command, "Passed", notes)


# ---------------------------------------------------------------------------
# Stage-key <-> runner/step-name lookup tables (built after all runners exist)
# ---------------------------------------------------------------------------

_STAGE_KEY_TO_RUNNER = {
	"preflight": run_preflight_check,
	"claude": run_controlled_development,
	"file_capture": capture_file_changes,
	"test": run_tests,
	"build": run_build,
	"migrate": run_migrate,
	"workspace_sync": run_workspace_sync,
	"workspace_validate": run_workspace_validate,
	# 15.4.8 — Pipeline Restore: "knowledge_update" is deliberately absent —
	# it's no longer a resumable/retryable pipeline stage (see STAGE_ORDER).
	# run_knowledge_update is still called, just from
	# run_knowledge_capture_background instead of from here.
}

_STEP_NAME_TO_STAGE_KEY = {
	STEP_NAMES["preflight"]: "preflight",
	STEP_NAMES["claude"]: "claude",
	STEP_NAMES["file_capture"]: "file_capture",
	STEP_NAMES["test"]: "test",
	STEP_NAMES["build"]: "build",
	STEP_NAMES["migrate"]: "migrate",
	STEP_NAMES["workspace_sync"]: "workspace_sync",
	STEP_NAMES["workspace_validate"]: "workspace_validate",
	# 15.4.8: "Knowledge Update" intentionally omitted — retry_failed_step /
	# rerun_step now correctly refuse to retry it ("does not support retry")
	# instead of trying to resume a STAGE_ORDER index it's no longer part of.
}
