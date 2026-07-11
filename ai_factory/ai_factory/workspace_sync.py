# Copyright (c) 2026, Globcom Qatar and contributors
# For license information, please see license.txt

"""Workspace Synchronization (Roadmap Build 15.4.6).

Keeps the Frappe Workspace for a project app in sync with what the app
actually contains — every non-child-table DocType/Report/Page/Dashboard/
Number Card gets a Workspace entry, so a completed roadmap build never
leaves a user-facing feature invisible from the Workspace. Built entirely on
Frappe's own Workspace machinery (frappe.desk.doctype.workspace.workspace —
`content` block layout, `links` child table grouped into cards via Card
Break rows, `shortcuts` child table, `get_link_groups`/
`build_links_table_from_card`) — this module never invents a second
Workspace representation.

Two independent detection paths, deliberately different reliability:
- detect_workspace_impact_from_text: a keyword heuristic over a CTO Plan's
  own text, run during AI CTO Planning *before Claude Code has run* — there
  is no diff to inspect yet, so this is a prediction. It sets an advisory
  flag only (AI Factory CTO Plan.workspace_impact_expected) and must never
  be wired into an execution gate — unlike approval_required, which it
  otherwise resembles in shape (Check + reason field).
- detect_workspace_impact_from_diff: parses the real git-status-short text
  captured on AI Command.files_changed after Claude Code + Migration have
  actually run. This is what drives real synchronization — strictly more
  reliable than the text heuristic, and the only one sync_workspace_for_app
  acts on.

Reconciliation (reconcile_workspace) deliberately does NOT run on every
pipeline execution — enumerating every DocType/Report/Page in an app's
module on every single build is wasted work for a failure mode (workspace
drift) uncorrelated with "a build just ran" (manual doctype creation,
hand-edited JSON, a user deleting a link). It's a scheduled hourly sweep
(see hooks.py) plus an on-demand whitelisted entry point.

Knowledge Update (ai_factory.ai_factory.runtime.run_knowledge_update) is not
in this module — it reuses ai_factory.ai_factory.memory's existing Agent
Memory doctype rather than a new "Knowledge" architecture (a dedicated
Knowledge Entry DocType is a separate, larger, not-yet-built roadmap item —
building one now would be exactly the second-architecture anti-pattern this
module itself avoids for Workspaces)."""

import logging
import re
import traceback
from json import dumps as json_dumps, loads as json_loads

import frappe
from frappe.utils import cint

WORKSPACE_SYNC_LOGGER = frappe.logger("ai_factory_workspace_sync", allow_site=True)
WORKSPACE_SYNC_LOGGER.setLevel(logging.INFO)

# The single well-known card every diff-driven/reconciliation add lands in —
# deliberately not a "guess the best-fitting existing card" heuristic (too
# fragile/subjective to keep predictable as an app grows). Created once, on
# first use, if it doesn't exist yet.
WORKSPACE_SYNC_CATCHALL_CARD_LABEL = "New Features"

# Advisory-only keyword set for the CTO-planning-time prediction — deliberately
# over-inclusive (a false positive just means an unnecessary-but-harmless
# check runs later; a false negative means a shipped feature could stay
# invisible, which is the exact failure this build exists to prevent).
_WORKSPACE_IMPACT_KEYWORDS = [
	"doctype",
	"report",
	"page",
	"dashboard",
	"workspace",
	"settings",
	"number card",
	"shortcut",
	"navigation",
	"list view",
	"form view",
]
_WORKSPACE_IMPACT_PATTERN = re.compile(
	r"\b(" + "|".join(re.escape(k) for k in _WORKSPACE_IMPACT_KEYWORDS) + r")\b", re.IGNORECASE
)

# Path classification for the real, diff-based detector. Matches the module
# folder conventions every existing ai_factory doctype/page already follows
# (see e.g. ai_factory/ai_factory/doctype/<name>/<name>.json) and that Frappe
# itself requires for frappe.model.sync to discover a fixture at all.
_PATH_PATTERNS = [
	("DocType", re.compile(r"/doctype/([a-z0-9_]+)/\1\.json$")),
	("Report", re.compile(r"/report/([a-z0-9_]+)/\1\.json$")),
	("Page", re.compile(r"/page/([a-z0-9_]+)/\1\.json$")),
	("Dashboard", re.compile(r"/dashboard/([a-z0-9_]+)/\1\.json$")),
	("Number Card", re.compile(r"/number_card/([a-z0-9_]+)/\1\.json$")),
]

# git status --short prefixes this app's own settings default to
# ("git status --short") — 2-char status code + space, or "??" for untracked.
_GIT_STATUS_LINE = re.compile(r"^\s*(\?\?|[AMDRCU ]{1,2})\s+(.+)$")


def detect_workspace_impact_from_text(text):
	"""Advisory-only prediction for AI CTO Planning — see module docstring.
	Returns (bool, matched_keywords_str). Never call this to decide whether
	to actually run synchronization; use detect_workspace_impact_from_diff
	for that once real output exists."""
	if not text:
		return False, ""
	matches = sorted(set(m.lower() for m in _WORKSPACE_IMPACT_PATTERN.findall(text)))
	return bool(matches), ", ".join(matches)


def _classify_changed_path(path):
	for kind, pattern in _PATH_PATTERNS:
		match = pattern.search(path.replace("\\", "/"))
		if match:
			return kind, _resolve_real_name(kind, match.group(1))
	return None, None


def _resolve_real_name(kind, slug):
	"""_PATH_PATTERNS extracts the on-disk folder/file slug (Frappe's own
	frappe.scrub() convention: real name -> lowercase, spaces -> underscores
	— e.g. "AI Command" -> "ai_command"). Reverse it properly instead of
	returning the raw slug: every downstream consumer (sync_workspace_for_app,
	validate_workspace_sync) compares this name against the Workspace's real
	link_to values, which are always the record's real, properly-cased name —
	a raw slug never matches those, which used to show up as both a
	false-positive "has no matching Workspace entry" for an item that already
	has one under its real name, AND a real bug: sync_workspace_for_app would
	try to add a second, wrongly-cased link for the same target.

	slug.replace("_", " ") is the exact, unambiguous reverse of scrub() (it
	never touches anything else), and Frappe/MariaDB's case-insensitive
	collation on Data/Link fields means looking that up directly resolves to
	the record's real name (e.g. "ai command" -> "AI Command") — reliable even
	for acronym-heavy names where frappe.unscrub() alone would guess wrong
	("Ai Command", not "AI Command"). Falls back to frappe.unscrub(slug) only
	if the record can't be found at all (e.g. deleted/renamed since the file
	changed) — never raises."""
	guess = slug.replace("_", " ")
	try:
		real_name = frappe.db.get_value(kind, guess, "name")
	except Exception:
		real_name = None
	return real_name or frappe.unscrub(slug)


def _is_settings_doctype(doctype_name):
	"""Best-effort — reads the live DocType record if migrated already,
	else falls back to the ' Settings' name convention this app itself
	uses (AI Factory Settings). Never raises."""
	try:
		if frappe.db.exists("DocType", doctype_name):
			return bool(cint(frappe.db.get_value("DocType", doctype_name, "issingle")))
	except Exception:
		pass
	return doctype_name.strip().endswith(" Settings")


def detect_workspace_impact_from_diff(files_changed_text):
	"""The real detector — parses AI Command.files_changed (git-status-short
	text, e.g. ' M path/to/file.json' / '?? path') and classifies every
	workspace-relevant path. Returns a de-duplicated list of
	{"kind", "name", "path", "is_settings"} dicts, oldest-path-wins order.
	Empty input or no matches -> empty list (never raises)."""
	if not files_changed_text:
		return []

	seen = set()
	items = []
	for line in files_changed_text.splitlines():
		match = _GIT_STATUS_LINE.match(line)
		if not match:
			continue
		path = match.group(2).strip().strip('"')
		# "old -> new" for renames — classify the new path.
		if " -> " in path:
			path = path.split(" -> ")[-1].strip()

		kind, name = _classify_changed_path(path)
		if not kind:
			continue

		key = (kind, name)
		if key in seen:
			continue
		seen.add(key)

		items.append(
			{
				"kind": kind,
				"name": name,
				"path": path,
				"is_settings": _is_settings_doctype(name) if kind == "DocType" else False,
			}
		)

	return items


def _resolve_workspace_for_app(project_app):
	"""The app's primary public Workspace, resolved via Module Def.app_name ->
	Workspace.module (the same link Frappe itself uses to group workspaces by
	app on the desk sidebar) — never guessed from the app name string
	directly, since an app's module label can differ from its app name in
	casing/spacing (e.g. app "ai_factory" -> module "AI Factory")."""
	modules = frappe.get_all("Module Def", filters={"app_name": project_app}, pluck="name")
	if not modules:
		return None

	matches = frappe.get_all(
		"Workspace", filters={"module": ["in", modules]}, fields=["name"], order_by="public desc, creation asc"
	)
	return matches[0].name if matches else None


def _existing_link_keys(doc):
	keys = set()
	for row in doc.links:
		if row.type == "Link" and row.link_type and row.link_to:
			keys.add((row.link_type, row.link_to))
	for row in doc.shortcuts:
		if row.type and row.link_to:
			keys.add((row.type, row.link_to))
	for row in doc.number_cards:
		if row.number_card_name:
			keys.add(("Number Card", row.number_card_name))
	return keys


def list_current_workspace_items(project_app):
	"""Public, read-only snapshot of what's actually in project_app's
	Workspace right now — every (type, link_to) pair from _existing_link_keys,
	reshaped into the same {"kind", "name"} shape detect_workspace_impact_from_diff
	uses, so callers (e.g. AI Factory Build Controller.actual_workspace_items)
	can store/compare it directly. Never raises; returns [] if no Workspace
	is resolved for project_app."""
	workspace_name = _resolve_workspace_for_app(project_app)
	if not workspace_name:
		return []
	try:
		doc = frappe.get_doc("Workspace", workspace_name)
		return [{"kind": kind, "name": name} for kind, name in sorted(_existing_link_keys(doc))]
	except Exception:
		WORKSPACE_SYNC_LOGGER.error("list_current_workspace_items: failed for %s: %s", project_app, traceback.format_exc()[:2000])
		return []


def _item_link_type(item):
	if item["kind"] in ("DocType", "Report", "Page"):
		return item["kind"]
	return None  # Dashboard/Number Card don't go through the links/card path.


def _append_to_catchall_card(doc, new_links):
	"""Add new_links (list of {"label","link_to","link_type"}) into the one
	well-known catch-all card, creating it if absent, via Frappe's own
	build_links_table_from_card — that method already handles "replace this
	one card's rows, leave every other card and its order untouched" (it
	deletes only the existing card matching the given label before
	re-appending), so invariant-safety comes from calling it correctly
	rather than hand-rolling child-table position arithmetic."""
	cards = doc.get_link_groups()
	existing = next((c for c in cards if c.get("label") == WORKSPACE_SYNC_CATCHALL_CARD_LABEL), None)
	# get_link_groups() returns each existing link as a full Workspace Link
	# child-row dict (link.as_dict()) — including framework-managed fields
	# like creation/modified (datetime objects, name, owner, docstatus, ...)
	# that build_links_table_from_card never reads. Re-keep only the fields
	# it actually consumes (see its own body) as plain JSON-safe values, so
	# the json_dumps below never trips over a non-serializable datetime that
	# only ever came along for the ride.
	current_links = (
		[
			{
				"label": link.get("label"),
				"link_type": link.get("link_type"),
				"link_to": link.get("link_to"),
				"onboard": link.get("onboard"),
				"only_for": link.get("only_for"),
				"dependencies": link.get("dependencies"),
				"is_query_report": link.get("is_query_report"),
			}
			for link in (existing.get("links") or [])
		]
		if existing
		else []
	)

	current_links.extend(
		{
			"type": "Link",
			"label": link["label"],
			"link_type": link["link_type"],
			"link_to": link["link_to"],
			"onboard": 0,
			"is_query_report": 0,
		}
		for link in new_links
	)

	card = {
		"label": WORKSPACE_SYNC_CATCHALL_CARD_LABEL,
		"links": json_dumps(current_links),  # build_links_table_from_card expects a JSON string, not a list
	}
	doc.build_links_table_from_card([card])


def _save_workspace_doc(doc):
	"""Plain save — ignore_permissions=True is the same standing-permission
	bypass every other background write in this app already uses, and no
	more. Deliberately does NOT also defeat Workspace.validate()'s own
	"You need to be Workspace Manager" check for a public workspace: that
	check exists specifically because a public workspace changes what every
	desk user sees in navigation, and silently forcing it open (e.g. by
	spoofing frappe.flags.in_migrate, which is how Frappe's own install/
	migrate/patch code legitimately clears it) would mean the pipeline could
	mutate shared navigation under any session, with no real authorization
	barrier left at all. If the acting user genuinely lacks Workspace
	Manager, this raises and the caller (sync_workspace_for_app) already
	catches it and reports a clear reason rather than crashing the pipeline
	— granting that role to whichever user/role should run this is a
	deliberate admin decision for the operator to make, not something this
	code should decide for them."""
	doc.save(ignore_permissions=True)
	frappe.db.commit()


def sync_workspace_for_app(project_app, detected_items):
	"""Add every not-yet-present item in detected_items to project_app's
	Workspace. Never raises; a missing/unresolvable workspace is a logged
	no-op, not a failure — see run_workspace_sync in runtime.py for how a
	real, unexpected error still surfaces (it's wrapped there, not here, so
	this function's return shape stays simple for validate_workspace_sync to
	consume too)."""
	result = {"workspace": None, "added": [], "skipped_duplicate": [], "reason": None}
	if not detected_items:
		return result

	workspace_name = _resolve_workspace_for_app(project_app)
	if not workspace_name:
		result["reason"] = f"No Workspace found for project_app={project_app}"
		WORKSPACE_SYNC_LOGGER.warning(result["reason"])
		return result

	result["workspace"] = workspace_name
	doc = frappe.get_doc("Workspace", workspace_name)
	existing_keys = _existing_link_keys(doc)

	card_links = []
	for item in detected_items:
		link_type = _item_link_type(item)
		if link_type:
			key = (link_type, item["name"])
			if key in existing_keys:
				result["skipped_duplicate"].append(item)
				continue
			card_links.append({"label": item["name"], "link_type": link_type, "link_to": item["name"]})
			existing_keys.add(key)
			result["added"].append(item)
		elif item["kind"] == "Dashboard":
			key = ("Dashboard", item["name"])
			if key in existing_keys:
				result["skipped_duplicate"].append(item)
				continue
			doc.append(
				"shortcuts", {"type": "Dashboard", "link_to": item["name"], "label": item["name"], "color": "Blue"}
			)
			existing_keys.add(key)
			result["added"].append(item)
		elif item["kind"] == "Number Card":
			key = ("Number Card", item["name"])
			if key in existing_keys:
				result["skipped_duplicate"].append(item)
				continue
			try:
				# Best-effort: no Number Card doctype exists anywhere in this
				# app yet to test this branch against a real example.
				doc.append("number_cards", {"number_card_name": item["name"]})
				existing_keys.add(key)
				result["added"].append(item)
			except Exception:
				WORKSPACE_SYNC_LOGGER.error(
					"sync_workspace_for_app: failed to append Number Card %s: %s",
					item["name"],
					traceback.format_exc()[:2000],
				)
				result["skipped_duplicate"].append(item)

	if card_links:
		_append_to_catchall_card(doc, card_links)

	if not result["added"]:
		return result

	try:
		_save_workspace_doc(doc)
	except Exception:
		WORKSPACE_SYNC_LOGGER.error("sync_workspace_for_app: save failed for %s: %s", workspace_name, traceback.format_exc()[:2000])
		result["added"] = []
		result["reason"] = "Workspace save failed — see ai_factory_workspace_sync log"
		return result

	# Requirement 4 (Migration and Synchronization) explicitly calls for a
	# cache clear as its own pipeline step — doc.save() above already
	# triggers Workspace.clear_cache() (bootinfo invalidation) as part of
	# Frappe's normal save lifecycle, so this frappe.clear_cache() is
	# deliberately redundant with that: a belt-and-suspenders guarantee that
	# a newly-visible Workspace item is never masked by a stale cache,
	# spelled out explicitly rather than left implicit in doc.save()'s side
	# effects. Never allowed to fail sync_workspace_for_app's own result.
	try:
		frappe.clear_cache()
	except Exception:
		WORKSPACE_SYNC_LOGGER.error("sync_workspace_for_app: clear_cache failed: %s", traceback.format_exc()[:2000])

	# Mirrors Workspace.on_update()'s own guard exactly (developer_mode and
	# public and module) — never force an export on a bench where
	# developer_mode is deliberately off, since that would mean a background
	# job writing into the app's git working tree as a side effect.
	if frappe.conf.developer_mode and doc.public and doc.module:
		try:
			from frappe.modules.export_file import export_to_files

			export_to_files(record_list=[["Workspace", doc.name]], record_module=doc.module)
			result["fixture_exported"] = True
		except Exception:
			WORKSPACE_SYNC_LOGGER.error("sync_workspace_for_app: export_to_files failed: %s", traceback.format_exc()[:2000])
			result["fixture_exported"] = False
	else:
		result["fixture_exported"] = False

	return result


def _role_has_read_access(doctype_name, role):
	"""Best-effort: does `role` (or the blanket "All" role, which grants read
	to every role transitively) have read access to doctype_name, per either
	its standard DocPerm rows or a site's Custom DocPerm overrides? Never
	raises — returns True on any lookup error, since this is an advisory
	check (Requirement 5's "Role visibility is correct") and a permission-
	table read hiccup must never turn into a false "missing" Workspace
	Validation problem."""
	try:
		for perm_doctype in ("Custom DocPerm", "DocPerm"):
			if frappe.db.exists(perm_doctype, {"parent": doctype_name, "role": role, "read": 1}):
				return True
			if frappe.db.exists(perm_doctype, {"parent": doctype_name, "role": "All", "read": 1}):
				return True
	except Exception:
		return True
	return False


def _workspace_role_visibility_problems(workspace_name, cto_plan):
	"""Requirement 5's "Role visibility is correct" check — advisory, best-
	effort, never raises. Frappe Workspace Links/Shortcuts have no native
	per-row role restriction (see AI Factory CTO Plan Workspace Item's own
	role_visibility field description), so this checks the one thing that
	actually is enforceable: does the target DocType have a real Role
	Permission for the role the CTO Plan said should be able to use it?
	Returns a list of problem strings — empty if cto_plan is falsy, has no
	workspace items with role_visibility set, or none belong to
	workspace_name."""
	if not cto_plan:
		return []

	problems = []
	items = frappe.get_all(
		"AI Factory CTO Plan Workspace Item",
		filters={"cto_plan": cto_plan, "workspace_name": workspace_name, "role_visibility": ["not in", ("", None)]},
		fields=["name", "link_type", "link_target", "role_visibility"],
	)
	for item in items:
		if item.link_type != "DocType":
			continue
		if not frappe.db.exists("DocType", item.link_target):
			continue
		if not _role_has_read_access(item.link_target, item.role_visibility):
			problems.append(
				f"Role '{item.role_visibility}' required by Workspace Item {item.name} has no read permission "
				f"on DocType '{item.link_target}'"
			)
	return problems


def validate_workspace_sync(project_app, detected_items, cto_plan=None):
	"""Re-fetch the workspace fresh and confirm: it exists and loads without
	error; every detected item has a matching row (in any representation —
	Link, Shortcut, or Number Card); each row's target actually exists in the
	DB (not a dangling reference); no duplicate (type, link_to) pair *within
	the same representation*; content still re-parses as JSON (mirrors
	Workspace.validate() itself); and, when cto_plan is given, that any
	role_visibility its Workspace Items call for is actually backed by a real
	Role Permission. Returns {"passed", "problems"}.

	Duplicate detection is deliberately scoped per-representation (Link vs.
	Shortcut vs. Number Card) rather than across all three — the same target
	legitimately appearing as both a Shortcut (quick access) and a card Link
	(organized navigation) is normal, common Frappe Workspace design (see
	e.g. this app's own "AI Factory" workspace, where "AI Factory Settings"
	is intentionally both), not drift to flag. Two Link rows (or two
	Shortcut rows) pointing at the same target is the real, meaningless
	clutter this still catches."""
	problems = []

	workspace_name = _resolve_workspace_for_app(project_app)
	if not workspace_name:
		return {"passed": False, "problems": [f"No Workspace found for project_app={project_app}"]}

	doc = frappe.get_doc("Workspace", workspace_name)

	# "The workspace can be loaded without errors" (Requirement 5) — exercise
	# the exact same rendering-adjacent call the desk itself relies on
	# (get_link_groups, already used by sync_workspace_for_app) rather than
	# just trusting frappe.get_doc succeeded.
	try:
		doc.get_link_groups()
	except Exception:
		problems.append(f"Workspace '{workspace_name}' could not be loaded (get_link_groups failed): {traceback.format_exc()[:300]}")

	try:
		if not isinstance(json_loads(doc.content or "[]"), list):
			problems.append("Workspace.content is not a JSON list")
	except Exception:
		problems.append("Workspace.content is not valid JSON")

	link_keys = [(row.link_type, row.link_to) for row in doc.links if row.type == "Link" and row.link_type and row.link_to]
	shortcut_keys = [(row.type, row.link_to) for row in doc.shortcuts if row.type and row.link_to]
	number_card_keys = [("Number Card", row.number_card_name) for row in doc.number_cards if row.number_card_name]

	for representation, keys in (("Link", link_keys), ("Shortcut", shortcut_keys), ("Number Card", number_card_keys)):
		seen_for_representation = set()
		for key in keys:
			if key in seen_for_representation:
				problems.append(f"Duplicate Workspace entry: {key[0]} -> {key[1]} ({representation})")
			seen_for_representation.add(key)

	# "Has a matching Workspace entry" only needs to be true in ANY one
	# representation — matches _existing_link_keys' own flat, cross-
	# representation "is this already present" check in sync_workspace_for_app.
	present_anywhere = set(link_keys) | set(shortcut_keys) | set(number_card_keys)

	for item in detected_items or []:
		link_type = _item_link_type(item) or item["kind"]
		if (link_type, item["name"]) not in present_anywhere:
			problems.append(f"{item['kind']} '{item['name']}' has no matching Workspace entry")
			continue
		if item["kind"] in ("DocType",) and not frappe.db.exists("DocType", item["name"]):
			problems.append(f"DocType '{item['name']}' referenced in Workspace but does not exist")
		elif item["kind"] == "Page" and not frappe.db.exists("Page", item["name"]):
			problems.append(f"Page '{item['name']}' referenced in Workspace but does not exist")
		elif item["kind"] == "Report" and not frappe.db.exists("Report", item["name"]):
			problems.append(f"Report '{item['name']}' referenced in Workspace but does not exist")

	problems.extend(_workspace_role_visibility_problems(workspace_name, cto_plan))

	return {"passed": not problems, "problems": problems}


@frappe.whitelist()
def _enumerate_project_app_items(project_app):
	"""Shared enumeration used by both reconcile_workspace and
	generate_workspace_reconciliation_summary: every non-child-table
	DocType/Page/Report belonging to project_app's module(s), in
	detect_workspace_impact_from_diff's own item shape. Returns
	(modules, items) — modules is empty if project_app has none registered."""
	modules = frappe.get_all("Module Def", filters={"app_name": project_app}, pluck="name")
	if not modules:
		return modules, []

	items = []
	for kind, doctype in (("DocType", "DocType"), ("Page", "Page"), ("Report", "Report")):
		names = frappe.get_all(
			doctype,
			filters={"module": ["in", modules]} if kind != "DocType" else {"module": ["in", modules], "istable": 0},
			pluck="name",
		)
		for name in names:
			items.append(
				{"kind": kind, "name": name, "path": None, "is_settings": _is_settings_doctype(name) if kind == "DocType" else False}
			)
	return modules, items


def reconcile_workspace(project_app):
	"""Standalone sweep — enumerate every non-child-table DocType/Page/Report
	belonging to project_app's module(s) and add whatever's missing from its
	Workspace. Idempotent (dedup happens inside sync_workspace_for_app the
	same way a diff-driven call does) and safe to run repeatedly. Not part of
	the per-execution pipeline — see hooks.py's hourly
	reconcile_all_project_workspaces for the scheduled sweep this backs."""
	modules, items = _enumerate_project_app_items(project_app)
	if not modules:
		return {"workspace": None, "added": [], "skipped_duplicate": [], "reason": f"No module found for app {project_app}"}

	result = sync_workspace_for_app(project_app, items)

	if result["added"]:
		from ai_factory.ai_factory.runtime import create_audit_log

		create_audit_log(
			None,
			"Workspace Reconciliation Completed",
			f"{project_app}: added {len(result['added'])} missing Workspace entrie(s)",
			event_details=json_dumps([i["name"] for i in result["added"]])[:4000],
		)

	return result


@frappe.whitelist()
def generate_workspace_reconciliation_summary(project_app):
	"""Requirement 8 (Existing Feature Reconciliation): find every DocType/
	Report/Page belonging to project_app that exists in the app but is
	missing from its Workspace, add the missing entries (reusing
	reconcile_workspace's own idempotent sync — never duplicates an existing
	item), and return a structured per-feature summary:
	{feature, feature_type, target_workspace_section, existing_workspace_link,
	action_taken, validation_result}. Safe to call repeatedly — a feature
	already correctly linked reports action_taken="Already Present" and is
	left untouched."""
	modules, items = _enumerate_project_app_items(project_app)
	if not modules:
		return {"workspace": None, "reason": f"No module found for app {project_app}", "rows": []}

	workspace_name = _resolve_workspace_for_app(project_app)
	if not workspace_name:
		return {"workspace": None, "reason": f"No Workspace found for project_app={project_app}", "rows": []}

	doc_before = frappe.get_doc("Workspace", workspace_name)
	existing_before = _existing_link_keys(doc_before)

	def _existing_link_description(link_type, name):
		key = (link_type, name)
		if key not in existing_before:
			return None
		if any(row.type == "Link" and row.link_type == link_type and row.link_to == name for row in doc_before.links):
			return f"Link ({link_type} -> {name})"
		if any(row.type == link_type and row.link_to == name for row in doc_before.shortcuts):
			return f"Shortcut ({link_type} -> {name})"
		return f"{link_type} -> {name}"

	sync_result = sync_workspace_for_app(project_app, items)
	added_names = {i["name"] for i in sync_result.get("added") or []}
	validation = validate_workspace_sync(project_app, items)
	item_level_problems = {p for p in validation["problems"] if "has no matching Workspace entry" in p}

	rows = []
	for item in items:
		link_type = _item_link_type(item) or item["kind"]
		existing_link = _existing_link_description(link_type, item["name"])
		if item["name"] in added_names:
			action_taken = "Added"
		elif existing_link:
			action_taken = "Already Present"
		else:
			action_taken = "Skipped (see reason/log)"

		item_missing = any(item["name"] in p and item["kind"] in p for p in item_level_problems)
		validation_result = "Failed — still missing" if item_missing else "Passed"

		rows.append(
			{
				"feature": item["name"],
				"feature_type": item["kind"],
				"target_workspace_section": WORKSPACE_SYNC_CATCHALL_CARD_LABEL if item["name"] in added_names else "(existing placement)",
				"existing_workspace_link": existing_link or "None",
				"action_taken": action_taken,
				"validation_result": validation_result,
			}
		)

	summary = {
		"workspace": workspace_name,
		"project_app": project_app,
		"total_features": len(rows),
		"added_count": len(added_names),
		"already_present_count": sum(1 for r in rows if r["action_taken"] == "Already Present"),
		"validation_passed": validation["passed"],
		"rows": rows,
	}

	from ai_factory.ai_factory.runtime import create_audit_log

	create_audit_log(
		None,
		"Workspace Reconciliation Completed",
		f"{project_app}: reconciliation summary — {summary['added_count']} added, "
		f"{summary['already_present_count']} already present, {len(rows)} total features",
		event_details=json_dumps(rows)[:4000],
	)

	return summary


def reconcile_all_project_workspaces():
	"""Scheduled hourly sweep (see hooks.py) — reconciles ai_factory's own
	Workspace plus every registered AI Factory Project App's. Each app is
	wrapped in its own try/except so one app's failure (e.g. no Workspace
	registered for it yet) can never stop the sweep from reaching the rest —
	same "a scheduled safety-net sweep must never itself crash" convention as
	clear_stale_execution_locks/expire_old_certifications alongside it."""
	project_apps = {"ai_factory"}
	try:
		project_apps.update(frappe.get_all("AI Factory Project App", pluck="name"))
	except Exception:
		WORKSPACE_SYNC_LOGGER.error("reconcile_all_project_workspaces: failed to list AI Factory Project App: %s", traceback.format_exc()[:2000])

	for project_app in project_apps:
		try:
			reconcile_workspace(project_app)
		except Exception:
			WORKSPACE_SYNC_LOGGER.error(
				"reconcile_all_project_workspaces: failed for %s: %s", project_app, traceback.format_exc()[:2000]
			)


# ---------------------------------------------------------------------------
# 15.5.7 — Workspace Live Reconciliation and Certification
# ---------------------------------------------------------------------------
#
# Closes the gap between "the pipeline said Completed" and "a human can
# actually find and use the feature", for Phase 2.5 specifically. Read-only:
# reuses list_current_workspace_items/validate_workspace_sync exactly as they
# already exist above — no new pipeline behavior — and never writes to an
# AI Factory Build Controller record (finalize_build_controller in
# build_controller.py remains the only code allowed to do that). A
# discrepancy here means the Workspace's live contents no longer agree with
# what the Build Controller recorded at its own finish time (e.g. someone
# removed a link afterwards, or a check that used to pass no longer does) —
# it is reported, never auto-corrected.

PHASE_2_5_CODE = "phase_2_5"

# Only these two stored values are ever compared live — "Pending" means the
# controller hasn't finished its own Workspace Validation step yet, and
# "Not Required" means it never needed one; neither has anything live to
# reconcile against yet.
_RECONCILABLE_STORED_STATUSES = ("Validated", "Failed")


def _phase_build_controllers(phase_code):
	"""Every AI Factory Build Controller belonging to phase_code's Roadmap
	Builds, oldest build first. Empty list if the phase or its builds don't
	exist. Read-only."""
	phase_name = frappe.db.get_value("AI Factory Roadmap Phase", {"phase_code": phase_code, "is_active": 1}, "name")
	if not phase_name:
		return []

	build_names = frappe.get_all(
		"AI Factory Roadmap Build", filters={"phase": phase_name, "is_active": 1}, order_by="sequence asc", pluck="name"
	)
	if not build_names:
		return []

	return frappe.get_all(
		"AI Factory Build Controller",
		filters={"roadmap_build": ["in", build_names], "is_active": 1},
		fields=[
			"name",
			"controller_code",
			"build_version",
			"build_title",
			"controller_status",
			"execution_id",
			"cto_plan",
			"workspace_update_required",
			"workspace_update_status",
			"workspace_validation_status",
			"expected_workspace_items",
		],
		order_by="creation asc",
	)


def _reconcile_one_controller(controller, default_project_app):
	"""Re-check one Build Controller's stored workspace_validation_status
	against the Workspace's actual current contents right now. Never raises;
	never writes anything to the controller itself — see this section's
	module-level note above."""
	row = {
		"controller_code": controller.controller_code,
		"build_version": controller.build_version,
		"build_title": controller.build_title,
		"controller_status": controller.controller_status,
		"workspace_update_required": bool(cint(controller.workspace_update_required)),
		"stored_workspace_validation_status": controller.workspace_validation_status,
		"live_workspace_validation_status": None,
		"discrepancy": False,
		"problems": [],
	}

	if not cint(controller.workspace_update_required):
		return row

	stored_status = controller.workspace_validation_status
	if stored_status not in _RECONCILABLE_STORED_STATUSES:
		# Still Pending (build not finalized yet), or Not Required — nothing
		# live to compare against yet, not a discrepancy.
		return row

	try:
		expected_items = json_loads(controller.expected_workspace_items or "[]")
	except Exception:
		expected_items = []
		row["problems"].append("Stored expected_workspace_items is not valid JSON")

	project_app = default_project_app
	if controller.execution_id:
		command_project_app = frappe.db.get_value("AI Command", controller.execution_id, "project_app")
		project_app = command_project_app or default_project_app

	try:
		validation = validate_workspace_sync(project_app, expected_items, cto_plan=controller.cto_plan)
	except Exception:
		WORKSPACE_SYNC_LOGGER.error(
			"_reconcile_one_controller: validate_workspace_sync failed for %s: %s",
			controller.controller_code,
			traceback.format_exc()[:2000],
		)
		row["problems"].append("Live re-validation failed — see ai_factory_workspace_sync log")
		return row

	live_status = "Validated" if validation["passed"] else "Failed"
	row["live_workspace_validation_status"] = live_status
	row["problems"].extend(validation["problems"])
	row["discrepancy"] = live_status != stored_status
	return row


@frappe.whitelist()
def reconcile_phase_2_5_build_controllers():
	"""Requirement (Build 15.5.7 — Workspace Live Reconciliation and
	Certification): re-verify every Phase 2.5 Build Controller's
	workspace_validation_status against the Workspace's actual, live contents
	right now — not the snapshot each controller stored at its own finish
	time, which can go stale if the Workspace changes afterwards. Every
	discrepancy is reported in the returned rows; nothing is auto-corrected,
	and no Build Controller record is written to by this function.

	Only reuses the existing validate_workspace_sync/list_current_workspace_items
	helpers already in this module — no new pipeline behavior. Safe to call
	repeatedly (e.g. from a Dashboard refresh)."""
	from ai_factory.ai_factory.runtime import create_audit_log, get_settings

	default_project_app = get_settings().target_app_name or "ai_assistant"

	controllers = _phase_build_controllers(PHASE_2_5_CODE)
	rows = [_reconcile_one_controller(controller, default_project_app) for controller in controllers]

	discrepancies = [r for r in rows if r["discrepancy"]]
	summary = {
		"phase_code": PHASE_2_5_CODE,
		"total_controllers": len(rows),
		"checked_count": sum(1 for r in rows if r["live_workspace_validation_status"] is not None),
		"discrepancy_count": len(discrepancies),
		"rows": rows,
	}

	create_audit_log(
		None,
		"Workspace Reconciliation Completed",
		f"Phase 2.5 live reconciliation: {summary['discrepancy_count']} discrepancy(ies) across "
		f"{summary['checked_count']}/{summary['total_controllers']} checked Build Controller(s)",
		event_details=json_dumps(discrepancies)[:4000],
	)

	return summary
