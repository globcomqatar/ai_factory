# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Memory & Runtime Context Foundation (v15.1.4).

Lets AI Factory Agents remember short, safe project/runtime context and
surface it back into future compiled prompts (ai_factory.ai_factory.prompts).
This is a memory *foundation* — not the Knowledge Engine and not the Project
Registry: there is no retrieval-ranking model, no cross-execution reasoning,
and nothing here schedules or drives execution. It only records short
summaries and hands back a small, capped, sanitized set of them on request.

Every write helper here is defensive by design, mirroring
ai_factory.ai_factory.assignments: bad input (missing summary/type, a scope
whose required companion field is missing) is logged and skipped (returns
None), never raised into the caller — memory-keeping must never be able to
break the pipeline it's observing. Every read helper uses plain
frappe.get_all (no ignore_permissions), so the DocType's own permission rule
(System Manager full access, "All" read-only — see ai_factory_agent_memory.json)
is what actually gates a caller, not a second access-control layer.

Sensitive-content handling: _contains_sensitive_content is a keyword/pattern
heuristic, not a secret scanner — it catches the obvious, common shapes
(private key blocks, "password:"/"api_key=" assignments, bearer tokens, a
handful of well-known token prefixes) but is not exhaustive. A flagged
memory_summary (required field — can't just be dropped) is replaced with a
safe placeholder; a flagged memory_details is dropped entirely, keeping only
the (already-checked) summary."""

import logging
import re
import traceback

import frappe
from frappe.utils import cint, now_datetime

from ai_factory.ai_factory.agents import get_agent_by_code

# Application-level log (logs/ai_factory_memory.log), matching the same
# per-concern logger pattern already used for agents/assignments/prompts.
# Explicit level: frappe.logger() defaults to WARNING/ERROR outside the dev
# server, which would otherwise silently drop these INFO entries.
MEMORY_LOGGER = frappe.logger("ai_factory_memory", allow_site=True)
MEMORY_LOGGER.setLevel(logging.INFO)

MEMORY_SCOPES = {"Global", "Project", "Agent", "Execution"}

# Hard ceiling regardless of what a caller asks for — "Limit prompt memory to
# maximum 5 records" is a safety/prompt-size rule, not a caller preference.
MAX_RELEVANT_MEMORIES = 5

MEMORY_FIELDS = [
	"name",
	"memory_title",
	"memory_code",
	"agent",
	"agent_code",
	"project_app",
	"execution_id",
	"memory_type",
	"memory_scope",
	"memory_priority",
	"memory_summary",
	"memory_details",
	"is_verified",
	"source_type",
	"created_from_execution",
	"usage_count",
	"last_used_at",
	"creation",
]

SAFE_SUMMARY_PLACEHOLDER = "(summary omitted — sensitive-looking content detected)"

# Keyword/pattern heuristics for "this text looks like it contains a secret".
# Deliberately over-inclusive (a false positive just means a memory keeps
# less detail than it could have) rather than under-inclusive.
SENSITIVE_PATTERNS = [
	re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
	re.compile(r"(?i)\b(api[_-]?key|secret[_-]?key|access[_-]?key|private[_-]?key|client[_-]?secret)\b\s*[:=]\s*\S+"),
	re.compile(r"(?i)\b(password|passwd|pwd)\b\s*[:=]\s*\S+"),
	re.compile(r"(?i)\bauthorization\s*:\s*bearer\s+\S+"),
	re.compile(r"(?i)\btoken\b\s*[:=]\s*\S{8,}"),
	re.compile(r"\bAKIA[0-9A-Z]{16}\b"),  # AWS access key id
	re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),  # GitHub tokens
	re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),  # Slack tokens
	re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),  # OpenAI-style secret keys
	re.compile(r"(?i)\.env\b.{0,20}\b(secret|key|token|password)\b"),
]


def _contains_sensitive_content(text):
	if not text:
		return False
	return any(pattern.search(text) for pattern in SENSITIVE_PATTERNS)


def _short_text(text, limit=500):
	if not text:
		return ""
	text = text.strip()
	return text if len(text) <= limit else text[:limit] + "..."


def _slugify(value):
	value = (value or "").strip().lower()
	value = re.sub(r"[^a-z0-9]+", "_", value)
	return re.sub(r"_+", "_", value).strip("_")


def _generate_memory_code(memory_type, project_app=None, agent_code=None, execution_id=None):
	parts = [_slugify(memory_type) or "memory"]
	if project_app:
		parts.append(_slugify(project_app))
	elif agent_code:
		parts.append(_slugify(agent_code))
	else:
		parts.append("global")
	parts.append(frappe.generate_hash(length=8))
	return "_".join(part for part in parts if part)


def _build_memory_title(memory_type, project_app=None, agent_code=None):
	scope_label = project_app or agent_code or "Global"
	return f"{memory_type} — {scope_label}"


def create_agent_memory(
	agent_code,
	project_app,
	memory_type,
	memory_summary,
	memory_details=None,
	memory_scope="Project",
	execution_id=None,
	source_type="Manual",
	source_reference=None,
):
	"""Create one AI Factory Agent Memory record. Returns the new record's
	name, or None if nothing was created — a missing summary/type, an unknown
	scope, a scope whose required companion field (project_app/agent/
	execution_id) is missing, or an unexpected DB error are all logged
	(logs/ai_factory_memory.log) and skipped rather than raised, so this is
	always safe to call from a background pipeline. agent_code that doesn't
	resolve to a real active AI Factory Agent is not itself fatal (unless
	memory_scope="Agent" specifically requires one) — the raw agent_code
	string is still recorded even without a resolvable Agent link.
	created_from_execution is set automatically when source_type="Execution",
	so callers never need to pass it separately."""
	memory_summary = (memory_summary or "").strip()
	if not memory_summary:
		MEMORY_LOGGER.warning("create_agent_memory: memory_summary is required — skipped.")
		return None
	if not memory_type:
		MEMORY_LOGGER.warning("create_agent_memory: memory_type is required — skipped.")
		return None
	if memory_scope not in MEMORY_SCOPES:
		MEMORY_LOGGER.warning("create_agent_memory: unknown memory_scope=%s — skipped.", memory_scope)
		return None

	agent = get_agent_by_code(agent_code) if agent_code else None

	if memory_scope == "Project" and not project_app:
		MEMORY_LOGGER.warning("create_agent_memory: memory_scope=Project requires project_app — skipped.")
		return None
	if memory_scope == "Agent" and not agent:
		MEMORY_LOGGER.warning(
			"create_agent_memory: memory_scope=Agent requires an active agent (agent_code=%s) — skipped.", agent_code
		)
		return None
	if memory_scope == "Execution" and not execution_id:
		MEMORY_LOGGER.warning("create_agent_memory: memory_scope=Execution requires execution_id — skipped.")
		return None

	if _contains_sensitive_content(memory_summary):
		MEMORY_LOGGER.warning(
			"create_agent_memory: sensitive-looking content detected in memory_summary — replaced with a safe placeholder."
		)
		memory_summary = SAFE_SUMMARY_PLACEHOLDER

	safe_details = memory_details
	if safe_details and _contains_sensitive_content(safe_details):
		MEMORY_LOGGER.warning(
			"create_agent_memory: sensitive-looking content detected in memory_details — dropped, keeping summary only."
		)
		safe_details = None

	try:
		doc = frappe.new_doc("AI Factory Agent Memory")
		doc.memory_title = _build_memory_title(memory_type, project_app, agent_code)
		doc.memory_code = _generate_memory_code(memory_type, project_app, agent_code, execution_id)
		if agent:
			doc.agent = agent["name"]
		doc.agent_code = agent_code or ""
		doc.project_app = project_app or ""
		doc.execution_id = execution_id or ""
		doc.memory_type = memory_type
		doc.memory_scope = memory_scope
		doc.memory_summary = memory_summary
		doc.memory_details = safe_details
		doc.source_type = source_type
		doc.source_reference = source_reference
		doc.is_active = 1
		doc.created_from_execution = 1 if source_type == "Execution" else 0
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		MEMORY_LOGGER.error("create_agent_memory failed: %s", traceback.format_exc()[:2000])
		return None

	MEMORY_LOGGER.info(
		"Created AI Factory Agent Memory '%s' (type=%s, scope=%s, project_app=%s, agent_code=%s)",
		doc.name,
		memory_type,
		memory_scope,
		project_app,
		agent_code,
	)
	return doc.name


def get_relevant_agent_memories(agent_code=None, project_app=None, memory_type=None, limit=5):
	"""Up to `limit` (hard-capped at MAX_RELEVANT_MEMORIES) active memories,
	ranked by: verified > same project_app > same agent_code > Global scope >
	Runtime Lesson, tiebroken by newest first. Only ever returns is_active=1
	records — disabled/inactive memories are never eligible here, which is
	also what keeps them out of a compiled prompt (see
	ai_factory.ai_factory.prompts.compile_agent_prompt, the only other
	caller). Returns [] (never raises) if nothing matches."""
	limit = min(cint(limit) or MAX_RELEVANT_MEMORIES, MAX_RELEVANT_MEMORIES)

	filters = {"is_active": 1}
	if memory_type:
		filters["memory_type"] = memory_type

	candidates = frappe.get_all(
		"AI Factory Agent Memory", filters=filters, fields=MEMORY_FIELDS, order_by="creation desc", limit=200
	)
	if not candidates:
		return []

	agent_names = {}
	linked_agents = list({c.agent for c in candidates if c.agent})
	if linked_agents:
		agent_names = {
			a.name: a.agent_name
			for a in frappe.get_all("AI Factory Agent", filters={"name": ["in", linked_agents]}, fields=["name", "agent_name"])
		}
	for c in candidates:
		c["agent_name"] = agent_names.get(c.agent) or c.agent_code or c.agent

	def _score(memory):
		score = 0
		if cint(memory.is_verified):
			score += 100
		if project_app and memory.project_app == project_app:
			score += 40
		if agent_code and memory.agent_code == agent_code:
			score += 30
		if memory.memory_scope == "Global":
			score += 15
		if memory.memory_type == "Runtime Lesson":
			score += 5
		return score

	ranked = sorted(candidates, key=lambda m: (_score(m), m.creation), reverse=True)
	return ranked[:limit]


def mark_memory_used(memory_name):
	"""Bump usage_count and stamp last_used_at for a memory that was actually
	consulted (e.g. included in a compiled prompt — see
	ai_factory.ai_factory.prompts.compile_agent_prompt's track_memory_usage
	flag). Best-effort — never raises, and doesn't bump `modified` (this is a
	passive usage counter, not a content edit)."""
	if not memory_name:
		return None
	try:
		current = cint(frappe.db.get_value("AI Factory Agent Memory", memory_name, "usage_count"))
		frappe.db.set_value(
			"AI Factory Agent Memory",
			memory_name,
			{"usage_count": current + 1, "last_used_at": now_datetime()},
			update_modified=False,
		)
		frappe.db.commit()
		return memory_name
	except Exception:
		MEMORY_LOGGER.error("mark_memory_used failed for '%s': %s", memory_name, traceback.format_exc()[:2000])
		return None


def summarize_execution_for_memory(execution_id):
	"""Build the (memory_type, memory_summary, memory_details, project_app,
	agent_code) a memory of execution_id would contain — the basis for
	create_memory_from_execution, kept separate so the summary text can be
	inspected/tested without actually creating a record. Returns None if
	execution_id doesn't resolve to a real AI Command; never raises.

	Lazy-imports ai_factory.ai_factory.assignments to avoid a circular
	import: runtime.py imports this module at the top level to call
	create_memory_from_execution at the execution-completion hook."""
	if not execution_id or not frappe.db.exists("AI Command", execution_id):
		return None

	from ai_factory.ai_factory.assignments import get_execution_agent_assignments

	command = frappe.get_doc("AI Command", execution_id)

	builder = next(
		(a for a in get_execution_agent_assignments(execution_id) if a.role_in_execution == "Builder"),
		None,
	)
	agent_code = builder.agent_code if builder else None
	agent_label = (builder.agent_name if builder else None) or agent_code or "(no agent assigned)"

	status = command.status or "Unknown"
	memory_type = "Error Resolution" if status == "Failed" else "Runtime Lesson"

	memory_summary = _short_text(
		f"Execution {execution_id} for '{command.project_app or '(no app)'}' finished as {status}, built by {agent_label}.",
		500,
	)

	detail_lines = [
		f"Project App: {command.project_app or '(not set)'}",
		f"Execution ID: {execution_id}",
		f"Execution Mode: {command.execution_mode or '(not set)'}",
		f"Final Status: {status}",
		f"Selected Agent: {agent_label}",
	]
	if command.files_changed:
		detail_lines.append(f"Key Files Changed: {_short_text(command.files_changed, 500)}")
	if status == "Failed" and (command.error_summary or command.failed_step):
		if command.failed_step:
			detail_lines.append(f"Failed Step: {command.failed_step}")
		if command.error_summary:
			detail_lines.append(f"Error Resolution Notes: {_short_text(command.error_summary, 500)}")
	if command.migrate_result:
		detail_lines.append(f"Deployment / Install Note: {_short_text(command.migrate_result, 500)}")

	return {
		"memory_type": memory_type,
		"memory_summary": memory_summary,
		"memory_details": "\n".join(detail_lines),
		"project_app": command.project_app,
		"agent_code": agent_code,
	}


def create_memory_from_execution(execution_id):
	"""Create (at most once per execution_id + memory_type) an AI Factory
	Agent Memory record capturing how execution_id turned out. Never raises,
	never blocks the pipeline it's called from — mirrors
	assign_default_agents_for_execution's defensiveness. Returns the memory's
	name (existing or newly created), or None if there was nothing useful to
	summarize."""
	try:
		info = summarize_execution_for_memory(execution_id)
		if not info:
			return None

		existing = frappe.db.exists(
			"AI Factory Agent Memory", {"execution_id": execution_id, "memory_type": info["memory_type"]}
		)
		if existing:
			return existing

		return create_agent_memory(
			agent_code=info.get("agent_code"),
			project_app=info.get("project_app"),
			memory_type=info["memory_type"],
			memory_summary=info["memory_summary"],
			memory_details=info.get("memory_details"),
			memory_scope="Execution",
			execution_id=execution_id,
			source_type="Execution",
			source_reference=execution_id,
		)
	except Exception:
		MEMORY_LOGGER.error(
			"create_memory_from_execution failed for execution=%s: %s", execution_id, traceback.format_exc()[:2000]
		)
		return None
