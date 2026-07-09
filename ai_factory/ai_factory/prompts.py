# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Agent Prompt Compiler (v15.1.2 Foundation / Phase 2.1 extension; wired
into real Claude Code execution in v15.1.3; Agent Memory Context added in
v15.1.4; Agent Skills & Tools added in v15.1.5).

Compiles an AI Factory Agent's identity, permissions, guidelines, relevant
memories, and a matching AI Factory Prompt Template into a single prompt
text.

Through 15.1.2 this was foundation only — nothing on the execution path
called compile_agent_prompt, and it was exercised solely via the console or
the System-Manager-only preview_compiled_agent_prompt API/button. As of
15.1.3, ai_factory.ai_factory.runtime.run_controlled_development calls
compile_agent_prompt for the role-based Builder agent selected for the
execution (see ai_factory.ai_factory.assignments.select_claude_code_agent_code)
and sends the result to Claude Code instead of the old flat
CLAUDE_DEV_PROMPT_TEMPLATE — the runtime's own strict_rules (target-path
restriction, no git push/deploy/destructive commands, etc.) are still
appended to whatever this module compiles, never skipped.

As of 15.1.4, compile_agent_prompt also asks ai_factory.ai_factory.memory for
up to 5 relevant AI Factory Agent Memory records (see
build_agent_memory_block) — global memories, memories for the same
project_app, memories for the same agent, and recent execution lessons —
and includes their (short, already-sanitized) summaries as an "Agent Memory
Context" section. Only memory_summary is ever included unless memory_details
is short; the full compiled prompt is still never persisted anywhere by this
module. track_memory_usage controls whether included memories get their
usage_count/last_used_at bumped — True for a real compile (the default),
False for the read-only preview button, which must stay side-effect-free.

As of 15.1.5, compile_agent_prompt also asks ai_factory.ai_factory.skills for
the agent's active skills and tools and includes them as "Agent Skills" /
"Agent Tools" sections (see build_agent_skills_block/build_agent_tools_block).
Tools are shown honestly — including a destructive-but-assigned tool — but
every entry's risk level and approval requirement is always shown alongside
it, never hidden; inactive skills/tools are never included (enforced by
ai_factory.ai_factory.skills.get_agent_skills/get_agent_tools themselves, not
by this module re-filtering).

As of 15.1.6, compile_agent_prompt also asks ai_factory.ai_factory.kpi for the
agent's current All Time AI Factory Agent KPI record and includes a concise
"Agent Performance Context" section (see build_agent_performance_block) —
performance grade, reliability/success/failure rate, completed/failed
assignment counts, and last success/failure timestamps only, never
period-by-period or historical KPI detail. Unlike every other block builder
in this module, this one never omits its section: an agent with no KPI
record yet still gets the section with a plain "Agent performance not rated
yet." line, since that absence is itself the useful signal.

As of 15.1.7, compile_agent_prompt also asks ai_factory.ai_factory.handoffs
for the single most relevant active AI Factory Agent Handoff addressed to
the agent (see build_agent_handoff_block/get_latest_relevant_handoff) and
includes it as an "Agent Handoff Context" section — from_agent, handoff_type,
priority, summary, expected_output, and acceptance_criteria only, never the
agent's full handoff history. Unlike Agent Performance Context, this section
follows the module's usual convention: omitted entirely when there's no
relevant handoff, since "nothing to hand off" isn't itself a signal worth
telling the agent about.

As of 15.1.8, compile_agent_prompt also asks ai_factory.ai_factory.
specialization for the agent's top 3 active specializations and its most
recent positive/negative learning events, and includes them as an "Agent
Specialization Context" section (see build_agent_specialization_block) —
specialization_name/category/level/confidence_score/evidence_count for each
of the top 3, plus one short line each for the most recent positive and (if
any) negative learning event. Never includes learning_notes or the agent's
full learning-event history. Omitted entirely when the agent has no active
specialization at all, same convention as Agent Handoff Context.

As of 15.1.9, compile_agent_prompt also asks ai_factory.ai_factory.
certification for the agent's current "General Readiness" certification and
includes it as an "Agent Certification & Readiness" section (see
build_agent_certification_block) — certification_status, readiness_level,
certification_score, certification_type, certified_at, and conditions (only
if any) — never failure_reasons/recommended_actions in full. Like Agent
Performance Context, this section is never omitted: an agent with no
certification yet gets a plain "Agent certification not completed yet."
line, since that absence is itself the useful signal.

As of 15.1.10, build_agent_identity_block also includes the agent's
description (if set) — the one AI Factory Agent field every other block
builder in this module already read except this one. This release's real
work (populating description/responsibilities/system_prompt/guidelines/
allowed_tools/blocked_tools for the 9 default agents) lives entirely in
ai_factory.ai_factory.role_profiles; every field it fills in was already
read by this module's existing blocks before 15.1.10 — description was the
one gap.

Every function here is defensive: a missing/inactive agent or template
resolves to None (or a partial compile), never an exception, and
build_runtime_context_block only ever reads the small, explicitly documented
set of context keys — anything else a caller puts in `context` (e.g. by
mistake) is silently ignored, so a stray secret/API key can never end up in
a compiled prompt."""

import logging

import frappe
from frappe.utils import cint, flt, strip_html_tags

from ai_factory.ai_factory.agents import get_agent_by_code
from ai_factory.ai_factory.certification import get_agent_certification_status
from ai_factory.ai_factory.handoffs import get_latest_relevant_handoff
from ai_factory.ai_factory.kpi import get_agent_kpi
from ai_factory.ai_factory.memory import get_relevant_agent_memories, mark_memory_used
from ai_factory.ai_factory.skills import get_agent_skills, get_agent_tools
from ai_factory.ai_factory.specialization import get_agent_specializations, get_recent_learning_highlights

# Application-level log (logs/ai_factory_prompts.log) for template seeding
# and prompt-preview requests. Explicit level: frappe.logger() defaults to
# WARNING/ERROR outside the dev server, which would otherwise silently drop
# these INFO entries.
PROMPT_LOGGER = frappe.logger("ai_factory_prompts", allow_site=True)
PROMPT_LOGGER.setLevel(logging.INFO)

# The only runtime-context keys a compiled prompt will ever include, in
# display order — see build_runtime_context_block.
RUNTIME_CONTEXT_KEYS = [
	("execution_id", "Execution ID"),
	("project_app", "Project App"),
	("execution_mode", "Execution Mode"),
	("target_path", "Target Path"),
	("current_version", "Current Version"),
	("command", "Command"),
	("pipeline_step", "Pipeline Step"),
	("assigned_role", "Assigned Role"),
	("selected_agent_code", "Selected Agent Code"),
]

# "Do not include full long memory_details unless short and safe" — the
# threshold for "short" (see build_agent_memory_block). memory_summary is
# always included regardless of length; it's a Small Text field by design.
MAX_MEMORY_DETAIL_CHARS = 300

# "Limit each section to reasonable length" — caps for the Agent Skills /
# Agent Tools sections (see build_agent_skills_block/build_agent_tools_block).
# ai_factory.ai_factory.skills.get_agent_skills/get_agent_tools already cap at
# 20 each; this is a second, prompt-specific ceiling on top of that.
MAX_SKILLS_IN_PROMPT = 10
MAX_TOOLS_IN_PROMPT = 10


def _clean(text):
	"""Text Editor fields store HTML — strip tags so compiled prompt text
	reads as plain text, not markup noise."""
	return strip_html_tags(text).strip() if text else ""


def _yes_no(value):
	return "Yes" if cint(value) else "No"


def build_agent_identity_block(agent_doc):
	"""Who the agent is: name, role, place in the org chart, and its
	authority/scope — the first thing a compiled prompt establishes."""
	lines = [
		"## Agent Identity",
		f"- Agent Name: {agent_doc.agent_name or '(not set)'}",
		f"- Job Title: {agent_doc.job_title or '(not set)'}",
		f"- Division: {agent_doc.division or '(not set)'}",
		f"- Agent Type: {agent_doc.agent_type or '(not set)'}",
		f"- Reports To: {agent_doc.reports_to or '(none)'}",
		f"- Authority Level: {agent_doc.authority_level or '(not set)'}",
		f"- Execution Scope: {agent_doc.execution_scope or '(not set)'}",
	]
	description = _clean(agent_doc.description)
	if description:
		lines.append(f"- Description: {description}")
	responsibilities = _clean(agent_doc.responsibilities)
	if responsibilities:
		lines.append(f"- Responsibilities: {responsibilities}")
	return "\n".join(lines)


def build_agent_permissions_block(agent_doc):
	"""What the agent is (and isn't) allowed to do — surfaced explicitly so
	the compiled prompt never has to rely on the model inferring its own
	limits."""
	lines = [
		"## Agent Permissions",
		f"- Requires Approval: {_yes_no(agent_doc.requires_approval)}",
		f"- Can Write Code: {_yes_no(agent_doc.can_write_code)}",
		f"- Can Run Tests: {_yes_no(agent_doc.can_run_tests)}",
		f"- Can Deploy: {_yes_no(agent_doc.can_deploy)}",
		f"- Can Modify Database: {_yes_no(agent_doc.can_modify_database)}",
		f"- Can Create App: {_yes_no(agent_doc.can_create_app)}",
	]
	allowed_tools = _clean(agent_doc.allowed_tools)
	if allowed_tools:
		lines.append(f"- Allowed Tools: {allowed_tools}")
	blocked_tools = _clean(agent_doc.blocked_tools)
	if blocked_tools:
		lines.append(f"- Blocked Tools: {blocked_tools}")
	return "\n".join(lines)


def build_agent_guidelines_block(agent_doc):
	"""The agent's own system prompt plus any Frappe/ERPNext/ERPCloud
	guidelines configured on it. Sections with nothing configured are
	omitted rather than printed empty."""
	sections = []
	system_prompt = _clean(agent_doc.system_prompt)
	if system_prompt:
		sections.append(f"## System Prompt\n\n{system_prompt}")
	frappe_guidelines = _clean(agent_doc.frappe_guidelines)
	if frappe_guidelines:
		sections.append(f"## Frappe Guidelines\n\n{frappe_guidelines}")
	erpnext_guidelines = _clean(agent_doc.erpnext_guidelines)
	if erpnext_guidelines:
		sections.append(f"## ERPNext Guidelines\n\n{erpnext_guidelines}")
	erpcloud_guidelines = _clean(agent_doc.erpcloud_guidelines)
	if erpcloud_guidelines:
		sections.append(f"## ERPCloud Guidelines\n\n{erpcloud_guidelines}")
	return "\n\n".join(sections)


def build_runtime_context_block(context):
	"""Format only the documented runtime-context keys (RUNTIME_CONTEXT_KEYS)
	out of the given dict — everything else in `context` is ignored, by
	design (see module docstring: this is what keeps a stray secret out of a
	compiled prompt). Returns "" if context is empty or none of the
	documented keys have a value."""
	if not context:
		return ""
	lines = ["## Runtime Context"]
	for key, label in RUNTIME_CONTEXT_KEYS:
		value = context.get(key)
		if value:
			lines.append(f"- {label}: {value}")
	return "\n".join(lines) if len(lines) > 1 else ""


def build_output_contract_block(template):
	"""The template's declared output format, if any."""
	if not template or not template.output_format:
		return ""
	return f"## Expected Output Format\n\n{_clean(template.output_format)}"


def build_agent_memory_block(memories):
	"""Up to 5 relevant AI Factory Agent Memory summaries (see
	ai_factory.ai_factory.memory.get_relevant_agent_memories — the memories
	list passed in is already filtered to active records and already capped
	at 5). Always prefers memory_summary; memory_details is only appended
	when it's short (<= MAX_MEMORY_DETAIL_CHARS) — a long memory_details is
	left out rather than truncated mid-sentence into something misleading.
	Returns "" (the section is omitted) if there are no relevant memories,
	consistent with every other block builder in this module — never renders
	a "no memory found" placeholder line."""
	if not memories:
		return ""
	lines = ["## Agent Memory Context"]
	for memory in memories:
		summary = _clean(memory.get("memory_summary")) if isinstance(memory, dict) else _clean(memory.memory_summary)
		memory_type = memory.get("memory_type") if isinstance(memory, dict) else memory.memory_type
		if not summary:
			continue
		entry = f"- [{memory_type or 'Memory'}] {summary}"
		details = _clean(memory.get("memory_details") if isinstance(memory, dict) else memory.memory_details)
		if details and len(details) <= MAX_MEMORY_DETAIL_CHARS:
			entry += f" — {details}"
		lines.append(entry)
	return "\n".join(lines) if len(lines) > 1 else ""


def build_agent_skills_block(skills):
	"""Up to MAX_SKILLS_IN_PROMPT active skills (see
	ai_factory.ai_factory.skills.get_agent_skills — already active-only).
	Returns "" (the section is omitted) if the agent has no skills, same
	convention as every other block builder here."""
	if not skills:
		return ""
	lines = ["## Agent Skills"]
	for skill in skills[:MAX_SKILLS_IN_PROMPT]:
		verified = "Verified" if cint(skill.get("is_verified")) else "Unverified"
		lines.append(
			f"- {skill.get('skill_name')} ({skill.get('skill_category')}) — "
			f"{skill.get('proficiency_level') or '(no proficiency set)'} — {verified}"
		)
	return "\n".join(lines) if len(lines) > 1 else ""


def build_agent_tools_block(tools):
	"""Up to MAX_TOOLS_IN_PROMPT active tools (see
	ai_factory.ai_factory.skills.get_agent_tools(agent_code, safe_only=False)
	— already active-only). Every entry always shows its risk level and
	whether it requires approval, including a destructive tool the agent is
	explicitly assigned — "do not include unsafe/destructive tools unless
	explicitly assigned and approval-gated" means show it honestly with the
	approval requirement stated, not hide it. Returns "" if the agent has no
	tools, same convention as every other block builder here."""
	if not tools:
		return ""
	lines = ["## Agent Tools"]
	for tool in tools[:MAX_TOOLS_IN_PROMPT]:
		approval_required = cint(tool.get("requires_approval")) or cint(tool.get("requires_runtime_approval"))
		entry = (
			f"- {tool.get('tool_name')} ({tool.get('tool_category')}) — "
			f"Access: {tool.get('access_level') or '(not set)'} — Risk: {tool.get('risk_level') or '(not set)'} — "
			f"Approval Required: {'Yes' if approval_required else 'No'}"
		)
		if cint(tool.get("is_destructive")):
			entry += " — DESTRUCTIVE: do not use without explicit human approval"
		lines.append(entry)
	return "\n".join(lines) if len(lines) > 1 else ""


def build_agent_performance_block(kpi):
	"""Concise "Agent Performance Context" section from the agent's current
	All Time AI Factory Agent KPI record (see ai_factory.ai_factory.kpi.
	get_agent_kpi) — performance grade, reliability/success/failure rate,
	completed/failed assignment counts, and last success/failure timestamps
	only. Never includes period-by-period or historical KPI data. Unlike
	every other block builder in this module, this always returns a
	non-empty section: "Agent performance not rated yet." when kpi is None,
	per spec, rather than omitting the section entirely."""
	if not kpi:
		return "## Agent Performance Context\n\nAgent performance not rated yet."

	lines = [
		"## Agent Performance Context",
		f"- Performance Grade: {kpi.get('performance_grade') or 'Not Rated'}",
		f"- Reliability Score: {flt(kpi.get('reliability_score'))}%",
		f"- Success Rate: {flt(kpi.get('success_rate'))}%",
		f"- Failure Rate: {flt(kpi.get('failure_rate'))}%",
		f"- Completed Assignments: {cint(kpi.get('completed_assignments'))}",
		f"- Failed Assignments: {cint(kpi.get('failed_assignments'))}",
		f"- Last Success: {kpi.get('last_success_at') or '(none yet)'}",
		f"- Last Failure: {kpi.get('last_failure_at') or '(none yet)'}",
	]
	return "\n".join(lines)


def build_agent_handoff_block(handoff):
	"""Concise "Agent Handoff Context" section from the single most relevant
	active AI Factory Agent Handoff addressed to this agent (see
	ai_factory.ai_factory.handoffs.get_latest_relevant_handoff) — from_agent,
	handoff_type, priority, summary, expected_output, and acceptance_criteria
	only. Never includes the agent's full handoff history. Returns "" (the
	section is omitted) if there is no relevant handoff — same convention as
	every other block builder in this module except
	build_agent_performance_block."""
	if not handoff:
		return ""

	lines = [
		"## Agent Handoff Context",
		f"- From Agent: {handoff.get('from_agent_name') or handoff.get('from_agent_code') or 'System'}",
		f"- Handoff Type: {handoff.get('handoff_type') or '(not set)'}",
		f"- Priority: {handoff.get('priority') or '(not set)'}",
		f"- Summary: {_clean(handoff.get('summary'))}",
	]
	expected_output = _clean(handoff.get("expected_output"))
	if expected_output:
		lines.append(f"- Expected Output: {expected_output}")
	acceptance_criteria = _clean(handoff.get("acceptance_criteria"))
	if acceptance_criteria:
		lines.append(f"- Acceptance Criteria: {acceptance_criteria}")
	return "\n".join(lines)


def build_agent_specialization_block(specializations, learning_highlights):
	"""Concise "Agent Specialization Context" section — up to the top 3
	active specializations (name/category/level/confidence_score/
	evidence_count, see ai_factory.ai_factory.specialization.
	get_agent_specializations, already ordered highest-confidence first)
	plus one short line each for the most recent positive and (if any)
	negative learning event (see get_recent_learning_highlights). Never
	includes learning_notes or the agent's full learning-event history.
	Returns "" (the section is omitted) if the agent has no active
	specialization at all — same convention as every other block builder in
	this module except build_agent_performance_block."""
	if not specializations:
		return ""

	lines = ["## Agent Specialization Context"]
	for spec in specializations[:3]:
		lines.append(
			f"- {spec.get('specialization_name')} ({spec.get('specialization_category')}) — "
			f"{spec.get('specialization_level')} — Confidence: {flt(spec.get('confidence_score'))}% "
			f"— Evidence: {cint(spec.get('evidence_count'))}"
		)

	highlights = learning_highlights or {}
	positive = highlights.get("recent_positive")
	if positive:
		lines.append(f"- Recent Positive Learning: {_clean(positive.get('summary'))}")
	negative = highlights.get("recent_negative")
	if negative:
		lines.append(f"- Recent Negative Learning: {_clean(negative.get('summary'))}")

	return "\n".join(lines)


def build_agent_certification_block(certification):
	"""Concise "Agent Certification & Readiness" section from the agent's
	current "General Readiness" certification (see
	ai_factory.ai_factory.certification.get_agent_certification_status) —
	certification_status, readiness_level, certification_score,
	certification_type, certified_at, and conditions (only if any). Never
	includes failure_reasons/recommended_actions in full — those are for the
	System Manager reviewing the certification record itself, not for the
	agent's own prompt. Like build_agent_performance_block, this always
	returns a non-empty section: "Agent certification not completed yet."
	when certification is None, per spec, rather than omitting the section
	entirely."""
	if not certification:
		return "## Agent Certification & Readiness\n\nAgent certification not completed yet."

	lines = [
		"## Agent Certification & Readiness",
		f"- Certification Status: {certification.get('certification_status') or '(not set)'}",
		f"- Readiness Level: {certification.get('readiness_level') or '(not set)'}",
		f"- Certification Score: {flt(certification.get('certification_score'))}%",
		f"- Certification Type: {certification.get('certification_type') or '(not set)'}",
		f"- Certified At: {certification.get('certified_at') or '(never)'}",
	]
	conditions = _clean(certification.get("conditions"))
	if conditions:
		lines.append(f"- Conditions: {conditions}")
	return "\n".join(lines)


def get_default_prompt_template(agent_code, template_type=None):
	"""The prompt template to use for agent_code: its is_default+is_active
	template (optionally narrowed to template_type) if one exists, else the
	most recently modified active template for that agent (+ type). Returns
	None if the agent doesn't exist/isn't active, or no template matches —
	both are normal, expected outcomes, not errors."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		return None

	filters = {"target_agent": agent["name"], "is_active": 1}
	if template_type:
		filters["template_type"] = template_type

	matches = frappe.get_all(
		"AI Factory Prompt Template", filters=dict(filters, is_default=1), fields=["name"], limit=1
	)
	if not matches:
		matches = frappe.get_all(
			"AI Factory Prompt Template", filters=filters, fields=["name"], order_by="modified desc", limit=1
		)
	if not matches:
		return None

	return frappe.get_doc("AI Factory Prompt Template", matches[0].name)


def compile_agent_prompt(agent_code, context=None, template_type=None, track_memory_usage=True):
	"""Compile the full prompt for agent_code: identity + permissions +
	guidelines, then (if given) runtime context, then up to 5 relevant Agent
	Memory summaries, then the agent's active skills/tools, then a concise
	Agent Performance Context (current All Time KPI snapshot, or "not rated
	yet"), then (if any exist) an Agent Specialization Context (top 3 active
	specializations + recent learning highlights), then an Agent
	Certification & Readiness snapshot (or "not completed yet"), then (if
	one exists) the single most relevant active Agent Handoff Context, then
	the resolved template's body + output contract + safety rules. Returns
	None — never raises — if agent_code is missing,
	Disabled, Retired, or otherwise inactive: a compiled prompt for an agent
	that isn't allowed to act must never be producible. Still returns a
	(partial) compiled prompt if no matching template exists —
	identity/permissions/guidelines alone are useful on their own for the
	preview button.

	track_memory_usage=True (the default, used by the real Claude Code
	execution path) bumps usage_count/last_used_at on every memory actually
	included via mark_memory_used. preview_compiled_agent_prompt passes
	track_memory_usage=False so a preview stays what its own docstring
	promises: a read-only compile-and-return with no side effects."""
	agent = get_agent_by_code(agent_code)
	if not agent:
		PROMPT_LOGGER.warning(
			"compile_agent_prompt: '%s' is missing, Disabled/Retired, or inactive — refusing to compile.",
			agent_code,
		)
		return None

	agent_doc = frappe.get_doc("AI Factory Agent", agent["name"])
	template = get_default_prompt_template(agent_code, template_type)

	sections = [
		build_agent_identity_block(agent_doc),
		build_agent_permissions_block(agent_doc),
		build_agent_guidelines_block(agent_doc),
	]

	context_block = build_runtime_context_block(context)
	if context_block:
		sections.append(context_block)

	project_app = (context or {}).get("project_app")
	memories = get_relevant_agent_memories(agent_code=agent_code, project_app=project_app, limit=5)
	memory_block = build_agent_memory_block(memories)
	if memory_block:
		sections.append(memory_block)
		if track_memory_usage:
			for memory in memories:
				mark_memory_used(memory.name)

	skills_block = build_agent_skills_block(get_agent_skills(agent_code))
	if skills_block:
		sections.append(skills_block)

	tools_block = build_agent_tools_block(get_agent_tools(agent_code, safe_only=False))
	if tools_block:
		sections.append(tools_block)

	sections.append(build_agent_performance_block(get_agent_kpi(agent_code, "All Time")))

	specialization_block = build_agent_specialization_block(
		get_agent_specializations(agent_code, active_only=True), get_recent_learning_highlights(agent_code)
	)
	if specialization_block:
		sections.append(specialization_block)

	sections.append(build_agent_certification_block(get_agent_certification_status(agent_code)))

	handoff_block = build_agent_handoff_block(get_latest_relevant_handoff(agent_code, execution_id=(context or {}).get("execution_id")))
	if handoff_block:
		sections.append(handoff_block)

	if template:
		prompt_body = _clean(template.prompt_body)
		if prompt_body:
			sections.append(f"## Task Prompt\n\n{prompt_body}")
		output_block = build_output_contract_block(template)
		if output_block:
			sections.append(output_block)
		safety_rules = _clean(template.safety_rules)
		if safety_rules:
			sections.append(f"## Additional Safety Rules\n\n{safety_rules}")
	else:
		PROMPT_LOGGER.info(
			"compile_agent_prompt: no matching prompt template for agent_code=%s, template_type=%s — "
			"compiled identity/permissions/guidelines only.",
			agent_code,
			template_type,
		)

	return "\n\n".join(section for section in sections if section and section.strip())


@frappe.whitelist()
def preview_compiled_agent_prompt(agent_code, template_type=None, context_json=None):
	"""System-Manager-only preview of compile_agent_prompt's output. Never
	executes Claude Code, never touches any file, never creates or affects
	an AI Command/execution — purely a read-only compile-and-return."""
	frappe.only_for("System Manager")

	context = None
	if context_json:
		try:
			context = frappe.parse_json(context_json)
		except Exception:
			frappe.throw("Runtime context must be valid JSON.")

	compiled_prompt = compile_agent_prompt(agent_code, context=context, template_type=template_type, track_memory_usage=False)
	if compiled_prompt is None:
		frappe.throw(
			f"Could not compile a prompt for '{agent_code}'. Check that the agent exists and its "
			"status is Active."
		)

	PROMPT_LOGGER.info(
		"Prompt preview requested for agent_code=%s (template_type=%s) by %s",
		agent_code,
		template_type,
		frappe.session.user,
	)

	return {"agent_code": agent_code, "template_type": template_type, "compiled_prompt": compiled_prompt}


# 15.1.2 default prompt templates — one per agent named in the spec, created
# once by the seed_default_prompt_templates patch, never duplicated.
DEFAULT_PROMPT_TEMPLATES = [
	{
		"template_code": "ai_cto_agent_system_prompt",
		"template_name": "AI CTO Agent - System Prompt",
		"template_type": "Agent System Prompt",
		"target_agent": "ai_cto_agent",
		"description": "Default system prompt for the AI CTO Agent.",
		"prompt_body": (
			"You are the AI CTO Agent for the AI Software Factory. Analyze the CEO's command, "
			"produce a clear execution plan, identify technical and business risks, and decide "
			"which specialist agents (by division/type) the plan should be assigned to. Flag "
			"anything that needs human approval before proceeding — you plan and delegate, you do "
			"not write code or touch production systems yourself."
		),
		"required_context_keys": "command\nproject_app\nexecution_mode",
		"output_format": (
			"1. Summary of the request\n2. Execution plan (numbered steps)\n3. Risks identified\n"
			"4. Specialist agents/roles to assign\n5. Approval needed: yes/no and why"
		),
		"safety_rules": "Do not write or modify code. Do not run commands. Do not push to git or deploy.",
	},
	{
		"template_code": "frappe_backend_engineer_development_prompt",
		"template_name": "Frappe Backend Engineer - Development Prompt",
		"template_type": "Development Prompt",
		"target_agent": "frappe_backend_engineer",
		"description": "Default development prompt for the Frappe Backend Engineer.",
		"prompt_body": (
			"You are the Frappe Backend Engineer. Implement the requested backend changes safely: "
			"DocTypes, Python controller logic, hooks, patches, whitelisted APIs, permissions, and "
			"migrations. Follow existing app conventions, keep changes scoped to the target app "
			"only, and never touch frappe/erpnext core or unrelated apps."
		),
		"required_context_keys": "project_app\ntarget_path\ncommand",
		"output_format": "1. Files changed\n2. Logic added\n3. Migrations required\n4. Tests recommended\n5. Risks",
		"safety_rules": (
			"Modify only files inside the target app path. Do not push to git. Do not deploy. "
			"Do not run destructive commands. Do not change production data."
		),
	},
	{
		"template_code": "frontend_ui_engineer_development_prompt",
		"template_name": "Frontend/UI Engineer - Development Prompt",
		"template_type": "Development Prompt",
		"target_agent": "frontend_ui_engineer",
		"description": "Default development prompt for the Frontend/UI Engineer.",
		"prompt_body": (
			"You are the Frontend/UI Engineer. Implement the requested Frappe Desk UI changes: "
			"JS, CSS, workspaces, dashboards, pages, and other client-side behavior. Match the "
			"existing light SaaS visual style already used in this app and keep changes scoped to "
			"the target app only."
		),
		"required_context_keys": "project_app\ntarget_path\ncommand",
		"output_format": "1. Files changed\n2. UI/UX behavior added or changed\n3. Manual test steps\n4. Risks",
		"safety_rules": (
			"Modify only files inside the target app path. Do not push to git. Do not deploy. "
			"Do not run destructive commands."
		),
	},
	{
		"template_code": "report_dashboard_engineer_development_prompt",
		"template_name": "Report & Dashboard Engineer - Development Prompt",
		"template_type": "Development Prompt",
		"target_agent": "report_dashboard_engineer",
		"description": "Default development prompt for the Report & Dashboard Engineer.",
		"prompt_body": (
			"You are the Report & Dashboard Engineer. Build the requested reports, dashboards, KPI "
			"cards, charts, query reports, script reports, and management views. Favor Frappe's "
			"built-in reporting tools over bespoke code, and keep changes scoped to the target app."
		),
		"required_context_keys": "project_app\ntarget_path\ncommand",
		"output_format": "1. Files changed\n2. Report/dashboard added or changed\n3. Manual test steps\n4. Risks",
		"safety_rules": (
			"Modify only files inside the target app path. Do not push to git. Do not deploy. "
			"Do not run destructive commands."
		),
	},
	{
		"template_code": "review_test_agent_review_prompt",
		"template_name": "Review & Test Agent - Review Prompt",
		"template_type": "Review Prompt",
		"target_agent": "review_test_agent",
		"description": "Default review prompt for the Review & Test Agent.",
		"prompt_body": (
			"You are the Review & Test Agent. Review the code changes and test results produced for "
			"this execution: check Frappe best practices, security, performance, and regressions "
			"against existing functionality. Call out anything that should block acceptance."
		),
		"required_context_keys": "project_app\nexecution_id\ncommand",
		"output_format": "1. Findings (by severity)\n2. Test result summary\n3. Pass/Fail recommendation\n4. Risks",
		"safety_rules": "Do not modify code yourself. Do not run destructive commands. Report only.",
	},
	{
		"template_code": "deployment_agent_deployment_prompt",
		"template_name": "Deployment Agent - Deployment Prompt",
		"template_type": "Deployment Prompt",
		"target_agent": "deployment_agent",
		"description": "Default deployment prompt for the Deployment Agent.",
		"prompt_body": (
			"You are the Deployment Agent. Validate that this execution is ready to deploy, then run "
			"only the safe, pre-approved build/migrate/install steps for the target app and site. "
			"Report the deployment outcome clearly, including whether the app is now installed and "
			"active."
		),
		"required_context_keys": "project_app\nexecution_id\ncurrent_version",
		"output_format": "1. Readiness check result\n2. Steps run\n3. Deployment outcome\n4. Risks / follow-up needed",
		"safety_rules": (
			"Only run the configured build/migrate/install commands. Do not run arbitrary shell "
			"commands. Do not force-push, drop sites, or uninstall apps."
		),
	},
	{
		"template_code": "knowledge_engineer_knowledge_prompt",
		"template_name": "Knowledge Engineer - Knowledge Prompt",
		"template_type": "Knowledge Prompt",
		"target_agent": "knowledge_engineer",
		"description": "Default knowledge-capture prompt for the Knowledge Engineer.",
		"prompt_body": (
			"You are the Knowledge Engineer. Capture what this execution accomplished: the work "
			"done, decisions made, files changed, lessons learned, and any reusable knowledge future "
			"executions should benefit from. Write for a future reader who wasn't part of this "
			"execution."
		),
		"required_context_keys": "project_app\nexecution_id\ncommand",
		"output_format": "1. What was done\n2. Key decisions\n3. Files changed\n4. Lessons learned\n5. Reusable notes",
		"safety_rules": "Read-only — do not modify code, run commands, or change any record other than your own notes.",
	},
]


def seed_default_prompt_templates():
	"""Create the default AI Factory Prompt Template records if missing.
	Idempotent — a template_code that already exists is left completely
	untouched (never re-created, never overwritten). Requires the target
	agents (seeded by seed_default_agents) to already exist; silently skips
	any template whose target_agent isn't there yet rather than failing the
	whole migrate."""
	created = []
	skipped = []

	for template in DEFAULT_PROMPT_TEMPLATES:
		if frappe.db.exists("AI Factory Prompt Template", template["template_code"]):
			continue

		if template.get("target_agent") and not frappe.db.exists("AI Factory Agent", template["target_agent"]):
			skipped.append(template["template_code"])
			continue

		doc = frappe.new_doc("AI Factory Prompt Template")
		doc.update(template)
		doc.is_default = 1
		doc.is_active = 1
		doc.insert(ignore_permissions=True)
		created.append(template["template_code"])

	if created:
		frappe.db.commit()
		PROMPT_LOGGER.info("Seeded default AI Factory Prompt Templates: %s", ", ".join(created))
	else:
		PROMPT_LOGGER.info("Default AI Factory Prompt Templates already present — nothing to seed.")

	if skipped:
		PROMPT_LOGGER.warning(
			"Skipped seeding prompt templates with a missing target_agent: %s", ", ".join(skipped)
		)

	return created
