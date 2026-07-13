# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Standalone chat feature — lets a user have a plain conversation with the
`claude` CLI, separate from the AI Command pipeline in runtime.py.

Deliberately isolated from the pipeline: never touches AI Command,
AI Execution Step, STAGE_ORDER/EXECUTION_MODES, or the is_running lock. It only
reuses runtime.py's generic process helpers (get_settings/run_process/
validate_safe_command) and calls the existing ai_factory.api.create_ai_command
unchanged when a conversation is finalized into a CEO Command.

The claude CLI is always invoked with no target-app cwd and no
--permission-mode acceptEdits flag, so it is structurally unable to write
files from a chat turn."""

import frappe
from frappe.utils import cint

from ai_factory.ai_factory.runtime import get_settings, run_process, validate_safe_command
from ai_factory.utils.db_retry import run_with_deadlock_retry

CHAT_PROMPT_TEMPLATE = """You are Claude, having a plain conversation with a developer about their AI Factory project.

This is a chat-only conversation: you are not running inside any target app's
working directory and you have not been given file-edit permissions. Do not
attempt to create, modify, or delete any files — only discuss, plan, and
answer questions.

Conversation so far:
{history}

Respond to the latest developer message only, in plain text.
"""


def _format_history(messages):
	lines = []
	for m in messages:
		speaker = "Developer" if m.role == "User" else "Claude"
		lines.append(f"{speaker}: {m.message}")
	return "\n".join(lines)


def _looks_like_unsupported_print_flag(result):
	if result.get("returncode") in (0, None):
		return False
	combined = f"{result.get('stdout') or ''} {result.get('stderr') or ''}".lower()
	return any(
		marker in combined for marker in ("unknown option", "unrecognized", "--print", "unknown argument")
	)


def _check_session_access(session_doc):
	if session_doc.user != frappe.session.user and "System Manager" not in frappe.get_roles():
		frappe.throw("You do not have access to this chat session", frappe.PermissionError)


def _append_message(session, role, message):
	def _create():
		frappe.get_doc(
			{"doctype": "AI Chat Message", "session": session, "role": role, "message": message}
		).insert(ignore_permissions=True)

		if role == "User":
			session_doc = frappe.get_doc("AI Chat Session", session)
			if not session_doc.session_title:
				session_doc.session_title = message[:140]
				session_doc.save(ignore_permissions=True)

		frappe.db.commit()

	run_with_deadlock_retry(_create)


@frappe.whitelist()
def create_chat_session():
	def _create():
		doc = frappe.get_doc({"doctype": "AI Chat Session", "user": frappe.session.user, "status": "Active"})
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
		return doc.name

	return run_with_deadlock_retry(_create)


@frappe.whitelist()
def list_chat_sessions():
	return frappe.get_all(
		"AI Chat Session",
		filters={"user": frappe.session.user},
		fields=["name", "session_title", "status", "linked_ai_command", "modified"],
		order_by="modified desc",
		limit_page_length=50,
	)


@frappe.whitelist()
def get_chat_messages(session):
	_check_session_access(frappe.get_doc("AI Chat Session", session))

	return frappe.get_all(
		"AI Chat Message",
		filters={"session": session},
		fields=["name", "role", "message", "creation"],
		order_by="creation asc",
	)


@frappe.whitelist()
def send_chat_message(session, message):
	message = (message or "").strip()
	if not message:
		frappe.throw("Message cannot be empty")

	_check_session_access(frappe.get_doc("AI Chat Session", session))

	def _lock():
		doc = frappe.get_doc("AI Chat Session", session)
		if cint(doc.is_replying):
			frappe.throw("Still waiting on the previous reply — please wait a moment.")
		doc.is_replying = 1
		doc.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_lock)

	try:
		_append_message(session, "User", message)
		reply = _get_claude_reply(session)
		_append_message(session, "Assistant", reply)
		return {"reply": reply}
	finally:

		def _unlock():
			doc = frappe.get_doc("AI Chat Session", session)
			doc.is_replying = 0
			doc.save(ignore_permissions=True)
			frappe.db.commit()

		run_with_deadlock_retry(_unlock)


def _get_claude_reply(session):
	settings = get_settings()

	if not cint(settings.enable_claude_execution):
		return "Claude execution is disabled in AI Factory Settings — ask an administrator to enable it to use chat."

	claude_cmd = settings.claude_code_command or "claude"
	validate_safe_command(claude_cmd)

	history = frappe.get_all(
		"AI Chat Message", filters={"session": session}, fields=["role", "message"], order_by="creation asc"
	)
	prompt = CHAT_PROMPT_TEMPLATE.format(history=_format_history(history))

	timeout_seconds = cint(settings.command_timeout_seconds) or 900
	cwd = settings.bench_path

	result = run_process([claude_cmd, "--print", prompt], cwd=cwd, timeout_seconds=timeout_seconds)
	if _looks_like_unsupported_print_flag(result):
		result = run_process([claude_cmd, prompt], cwd=cwd, timeout_seconds=timeout_seconds)

	if result.get("timed_out"):
		return "Claude did not respond in time. Please try again."

	if result.get("returncode") != 0:
		stderr = (result.get("stderr") or "").strip()
		return f"Claude returned an error.\n\n{stderr[:2000]}" if stderr else "Claude returned an error."

	return (result.get("stdout") or "").strip() or "(no response)"


@frappe.whitelist()
def finalize_chat_to_command(
	session, command_message, command_title=None, project_app=None, execution_mode=None
):
	_check_session_access(frappe.get_doc("AI Chat Session", session))

	from ai_factory.api import create_ai_command

	result = create_ai_command(
		command_message=command_message,
		command_title=command_title,
		project_app=project_app,
		execution_mode=execution_mode,
	)

	def _link():
		doc = frappe.get_doc("AI Chat Session", session)
		doc.linked_ai_command = result.get("ai_command")
		doc.save(ignore_permissions=True)
		frappe.db.commit()

	run_with_deadlock_retry(_link)

	return result
