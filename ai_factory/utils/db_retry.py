"""Safe retry helper for transient MariaDB deadlocks/lock-wait timeouts during
AI Factory runtime writes. Never changes what gets written — only retries the
same write a few times if the database itself aborted the transaction."""

import time

import frappe
from pymysql.err import OperationalError

# 1213 = deadlock found; 1205 = lock wait timeout exceeded; 1020 = record
# changed since last read (MariaDB's optimistic-lock/snapshot conflict).
# Frappe's own db layer treats 1020 as deadlock-like "from the user's PoV"
# (frappe/database/mariadb/database.py: is_deadlocked) — and it's the one
# actually observed in practice from concurrent AI Command writes (a
# dashboard poll and the runtime engine saving the same row at once).
DEADLOCK_ERROR_CODES = {1205, 1213, 1020}


def is_deadlock_error(exc):
	"""True if exc (or anything chained to it via __cause__) is a MariaDB
	deadlock/lock-wait-timeout/record-changed error — whether raised as the
	raw pymysql OperationalError or wrapped in Frappe's own
	QueryDeadlockError/QueryTimeoutError (frappe.db.sql wraps it with
	`raise ... from e`, so the original is still reachable via __cause__)."""
	current = exc
	while current:
		if isinstance(current, (frappe.QueryDeadlockError, frappe.QueryTimeoutError)):
			return True

		if isinstance(current, OperationalError):
			code = current.args[0] if current.args else None
			return code in DEADLOCK_ERROR_CODES

		if hasattr(current, "args") and current.args:
			message = str(current.args)
			if "Deadlock" in message or "Lock wait timeout" in message:
				return True

		current = getattr(current, "__cause__", None)

	return False


def run_with_deadlock_retry(fn, retries=3, delay=0.4):
	"""Run fn() up to `retries` times, rolling back and waiting a short,
	increasing delay between attempts whenever the failure is a genuine
	deadlock/lock-wait error. Any other exception is raised immediately —
	this only ever retries the specific transient condition it's named for.
	Raises the original error if every attempt still deadlocks."""
	last_error = None

	for attempt in range(retries):
		try:
			return fn()
		except Exception as e:
			last_error = e

			if not is_deadlock_error(e):
				raise

			try:
				frappe.db.rollback()
			except Exception:
				pass

			time.sleep(delay * (attempt + 1))

	raise last_error
