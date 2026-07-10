# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Live Terminal streaming (v15.3.5).

Structured, per-line persistence + realtime publish for the Claude Code
Agent / Test Runner / Build Runner / Migration Runner subprocess output
already streamed line-by-line by ai_factory.ai_factory.runtime.stream_process.
Kept as its own leaf module (imported into runtime.py, never the reverse —
same one-concern-per-module convention as memory.py/kpi.py/build_controller.py)
since the redaction/sequencing/persistence logic here is self-contained and
runtime.py is already large.

Redaction (redact_terminal_line) is a separate, independent pattern set from
memory.py's SENSITIVE_PATTERNS/_contains_sensitive_content: that one detects
a secret-looking agent-memory summary and drops/replaces the *whole* thing;
this one substitutes secrets in-place, line by line, inside raw process
output that must otherwise stream through unchanged. Same heuristic spirit
(over-inclusive, not an exhaustive secret scanner), different mechanism.

Sequencing (reserve_terminal_sequence_block) is deliberately backed by its
own tiny AI Runtime Terminal Sequence doctype rather than a counter field on
AI Command — AI Command is already a hot-contention row (see
ai_factory.utils.db_retry's own docstring: dashboard polls and the runtime
engine already race to save it), and run_smoke_test can run stream_process
against the same execution_id concurrently with the main pipeline (it never
calls check_execution_lock) — isolating the counter's lock to a row nothing
else touches keeps that real, if narrow, race safe without adding contention
to AI Command."""

import logging
import re
import traceback

import frappe
from frappe.utils import cint, now_datetime

from ai_factory.utils.db_retry import run_with_deadlock_retry

TERMINAL_LOGGER = frappe.logger("ai_factory_terminal", allow_site=True)
TERMINAL_LOGGER.setLevel(logging.INFO)

TERMINAL_SOURCES = ("Runtime", "Claude Code", "Test Runner", "Build Runner", "Migration Runner", "System")
TERMINAL_STREAMS = ("stdout", "stderr", "command", "status")

REDACTED = "[REDACTED]"

# Applied in order, each a (compiled pattern, replacement) pair. Deliberately
# over-inclusive — a false positive just redacts something that didn't need
# it; a false negative leaks a secret into a persisted, broadcast log line.
# Key-name patterns require the punctuation immediately after the name and a
# minimum value length/shape (mirrors memory.py's own \S{8,} guard) so plain
# prose like "token count: 45" or "Retrying with new token limit" is left
# alone rather than redacted.
_TERMINAL_REDACTION_PATTERNS = [
	# Authorization: Bearer/Basic <value> — keep the scheme, redact the value.
	(re.compile(r"(?i)(authorization\s*:\s*(?:bearer|basic)\s+)\S+"), r"\1" + REDACTED),
	# Cookie / Set-Cookie header lines — redact the whole value.
	(re.compile(r"(?i)((?:set-)?cookie\s*:\s*).+"), r"\1" + REDACTED),
	# Generic key=value / key: value secrets (api_key, secret_key, access_key,
	# token, password, pwd, passwd, secret, private_key, client_secret).
	(
		re.compile(
			r"(?i)\b(api[_-]?key|secret[_-]?key|access[_-]?key|private[_-]?key|client[_-]?secret|token|password|pwd|passwd|secret)(\s*[:=]\s*)\S{8,}"
		),
		r"\1\2" + REDACTED,
	),
	# PEM private key markers. Per-line streaming can't reliably catch the
	# base64 body lines in between BEGIN/END (each looks like any other
	# base64 output on its own) — this catches the identifying boundary
	# lines, which is what actually flags "a private key was printed" and is
	# also where most accidental `cat id_rsa`-style output first matches.
	(re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*"), REDACTED),
	(re.compile(r".*-----END [A-Z ]*PRIVATE KEY-----"), REDACTED),
	# JWT-shaped tokens (header.payload.signature, base64url segments).
	(re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), REDACTED),
	# Provider-specific token shapes.
	(re.compile(r"\bAKIA[0-9A-Z]{16}\b"), REDACTED),  # AWS access key id
	(re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), REDACTED),  # GitHub tokens
	(re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), REDACTED),  # Slack tokens
	(re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"), REDACTED),  # OpenAI-style secret keys
	# export FOO_SECRET=... / export DB_PASSWORD=... shell echoes.
	(re.compile(r"(?i)(export\s+\w*(?:secret|token|password|key)\w*\s*=\s*)\S+"), r"\1" + REDACTED),
	# Database/connection URLs with userinfo credentials: scheme://user:pass@host.
	(re.compile(r"://[^:@/\s]+:[^@/\s]+@"), "://" + REDACTED + "@"),
]


def redact_terminal_line(text):
	"""Redact secret-looking substrings from one line of process output
	before it's ever persisted or published. Never raises — a redaction bug
	must not be able to block streaming; on error the line is dropped
	entirely (fails toward not leaking, not toward leaking unredacted)."""
	if not text:
		return text
	try:
		for pattern, replacement in _TERMINAL_REDACTION_PATTERNS:
			text = pattern.sub(replacement, text)
		return text
	except Exception:
		TERMINAL_LOGGER.error("redact_terminal_line failed: %s", traceback.format_exc()[:2000])
		return "[line dropped — redaction error]"


def reserve_terminal_sequence_block(execution_id, count):
	"""Atomically reserve `count` sequence numbers for execution_id and return
	the last one in the block — the caller assigns
	range(total - count + 1, total + 1) to its lines in order.

	Backed by its own AI Runtime Terminal Sequence row (one per execution_id,
	created on first use) rather than a field on AI Command — see module
	docstring for why. The row is guaranteed to exist before the UPDATE, so
	this is a real InnoDB row lock, not a gap-lock gamble on an empty table."""
	if not count:
		return cint(frappe.db.get_value("AI Runtime Terminal Sequence", execution_id, "next_sequence")) or 0

	def _reserve():
		if not frappe.db.exists("AI Runtime Terminal Sequence", execution_id):
			frappe.get_doc(
				{"doctype": "AI Runtime Terminal Sequence", "execution_id": execution_id, "next_sequence": 0}
			).insert(ignore_permissions=True)
			frappe.db.commit()

		frappe.db.sql(
			"UPDATE `tabAI Runtime Terminal Sequence` SET next_sequence = next_sequence + %s WHERE name = %s",
			(count, execution_id),
		)
		total = cint(frappe.db.get_value("AI Runtime Terminal Sequence", execution_id, "next_sequence"))
		frappe.db.commit()
		return total

	return run_with_deadlock_retry(_reserve)


def emit_terminal_lines(execution_id, controller_name, source, stream, lines):
	"""Redact, persist, and realtime-publish one or more terminal lines for
	execution_id. One AI Runtime Terminal Log row per line (bulk-inserted —
	see below) and one "ai_factory_terminal_output" realtime event per line
	(matches the payload spec exactly: one event, one line — not batched at
	the transport layer). Never raises — this is observability layered on
	top of the actual subprocess streaming; a failure here must never be able
	to break the pipeline it's watching (same convention as
	runtime.create_audit_log/update_agent_assignment_status)."""
	lines = [line for line in (lines or []) if line is not None]
	if not lines:
		return

	try:
		source = source if source in TERMINAL_SOURCES else "Runtime"
		stream = stream if stream in TERMINAL_STREAMS else "stdout"
		redacted_lines = [redact_terminal_line(line) for line in lines]

		total = reserve_terminal_sequence_block(execution_id, len(redacted_lines))
		start_sequence = total - len(redacted_lines) + 1
		timestamp = now_datetime()
		user = frappe.session.user

		fields = [
			"name",
			"creation",
			"modified",
			"modified_by",
			"owner",
			"docstatus",
			"execution_id",
			"controller_name",
			"sequence",
			"timestamp",
			"source",
			"stream",
			"message",
		]
		values = []
		for offset, message in enumerate(redacted_lines):
			sequence = start_sequence + offset
			values.append(
				(
					f"{execution_id}-{sequence}",
					timestamp,
					timestamp,
					user,
					user,
					0,
					execution_id,
					controller_name,
					sequence,
					timestamp,
					source,
					stream,
					message,
				)
			)

		# Bulk insert (bypasses Document validation/hooks) — a Claude Code run
		# can emit thousands of lines in flushes of up to 20; one full
		# frappe.get_doc(...).insert() per line would be wasteful at that
		# volume. Persisted shape is identical either way.
		frappe.db.bulk_insert("AI Runtime Terminal Log", fields=fields, values=values)
		frappe.db.commit()

		for offset, message in enumerate(redacted_lines):
			sequence = start_sequence + offset
			frappe.publish_realtime(
				"ai_factory_terminal_output",
				{
					"execution_id": execution_id,
					"controller_name": controller_name,
					"timestamp": timestamp.isoformat(),
					"source": source,
					"stream": stream,
					"line": message,
					"sequence": sequence,
				},
			)
	except Exception:
		TERMINAL_LOGGER.error("emit_terminal_lines failed for %s: %s", execution_id, traceback.format_exc()[:2000])


@frappe.whitelist()
def get_terminal_lines(execution_id, after_sequence=None, limit=200):
	"""Read back persisted terminal lines for execution_id, always in
	ascending sequence order.

	- after_sequence given: every line after it (incremental catch-up — used
	  by the frontend's polling fallback when realtime is unavailable).
	- else: the latest `limit` lines (initial load / browser refresh) — the
	  freshest window when there's more history than the limit, not an
	  arbitrary truncation from the start."""
	fields = ["execution_id", "controller_name", "sequence", "timestamp", "source", "stream", "message"]

	if after_sequence is not None:
		# Bounded even for catch-up — a client reconnecting after a very long
		# gap still gets a sane response instead of an unbounded one; it can
		# poll again immediately for the next window (sequence is stable and
		# gapless, so nothing is lost, just delivered over more than one call).
		return frappe.get_all(
			"AI Runtime Terminal Log",
			filters={"execution_id": execution_id, "sequence": [">", cint(after_sequence)]},
			fields=fields,
			order_by="sequence asc",
			limit=2000,
		)

	rows = frappe.get_all(
		"AI Runtime Terminal Log",
		filters={"execution_id": execution_id},
		fields=fields,
		order_by="sequence desc",
		limit=cint(limit) or 200,
	)
	rows.reverse()
	return rows
