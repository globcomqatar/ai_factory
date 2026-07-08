# AI Factory 15.0.3 UI Verification

## Summary

Status:
**PARTIAL** (one real gap found: version was 15.0.2, not yet 15.0.3 — everything else required is already implemented and working)

This report was produced by inspecting the actual files listed below — no code
was changed during verification. Several items in the request checklist name
files/routes that don't exist anywhere in this codebase (`ai_factory_layout.js`,
`ai_factory/api/runtime_api.py`, page routes `ai-factory-settings` and
`runtime-health`). In each case the *underlying requirement* is fully met by
an already-working, differently-named implementation — see "Findings" below
for the exact evidence. Per Step 4's "do not rewrite working code" rule,
these are reported as complete-under-a-different-name, not as gaps to fix.

## Checklist

| Item | Status | Evidence | Required Fix |
|---|---|---|---|
| `ai_factory/public/js/ai_factory_layout.js` | ⚠️ Different name | Does not exist. Shared sidebar/shell logic lives in `ai_factory/public/js/ai_factory_ui.js` instead, wired via `hooks.py: page_js`. | None — renaming a working, hook-registered file is pure churn with no functional benefit. |
| `ai_factory/public/css/ai_factory_ui.css` | ✅ Pass | File exists; wired via `hooks.py: app_include_css`. | — |
| `ai_factory/utils/release.py` | ✅ Pass | File exists; exports `get_ai_factory_release_info()` exactly as specified. | — |
| `CHANGELOG.md` | ✅ Pass | Exists at app root, has a `## 15.0.2` entry. | — |
| `ai_factory/hooks.py` | ✅ Pass | `app_include_css` and `page_js` both correctly registered for both AI Factory pages. | — |
| `ai_factory/__init__.py` | ❌ Gap | `__version__ = "15.0.2"` (confirmed via file read and `bench version`). | Bump to `15.0.3`. |
| `ai_factory/api/runtime_api.py` | ⚠️ Different name | Does not exist. `get_release_info`, `get_available_apps`, and `create_ai_command` all live in the existing flat `ai_factory/api.py` instead. | None — `api.py` is a module today; a package named `api/` would collide with it. All three functions work correctly from their current location. |
| AI Command Center JS page | ✅ Pass | `ai_factory/ai_factory/page/ai_command_center/ai_command_center.js` exists, builds via the shared shell. | — |
| AI Factory Dashboard JS page | ✅ Pass | `ai_factory/ai_factory/page/ai_factory_dashboard/ai_factory_dashboard.js` exists, builds via the shared shell, includes the version card. | — |
| AI Command DocType JSON | ✅ Pass | `execution_mode` field present with correct type/options/default (see below). | — |
| A) `__version__ = "15.0.3"` | ❌ Gap | Currently `15.0.2`. | Bump to `15.0.3`. |
| A) `get_release_info` API exists | ✅ Pass | `ai_factory.api.get_release_info`, whitelisted, delegates to `ai_factory.utils.release`. | — |
| A) Release utility exists | ✅ Pass | `ai_factory/utils/release.py::get_ai_factory_release_info()`. | — |
| A) Dashboard/sidebar displays version | ✅ Pass | Dashboard sidebar has an "AI Factory Version" card (`af-version-card`) populated by `load_version_info()`/`render_version_info()` calling `get_release_info`. | — |
| B) `execution_mode` field on AI Command, type Select | ✅ Pass | Confirmed via doctype JSON read. | — |
| B) Options exactly Planning Only / Development / Review Only / Full Pipeline | ✅ Pass | `"options": "Planning Only\nDevelopment\nReview Only\nFull Pipeline"` — exact match, confirmed via JSON read. | — |
| B) Default is Development | ✅ Pass | `"default": "Development"` on the field. | — |
| B) Command Center UI shows Execution Mode selector | ✅ Pass | `<select id="execution-mode">` rendered directly below Project App, above CEO Command, in `ai_command_center.js`. | — |
| B) `submit_ceo_command` accepts `execution_mode` | ⚠️ Different name | No function named `submit_ceo_command` exists anywhere. `ai_factory.api.create_ai_command(command_message, command_title, project_app, execution_mode)` is the actual submission endpoint and already accepts `execution_mode`. | None — this is the same endpoint the Command Center JS already calls; renaming it would break a working, whitelisted method path for no functional gain. |
| B) `execution_mode` is saved in AI Command | ✅ Pass | `create_ai_command` sets `command.execution_mode`; confirmed working end-to-end in prior-session testing. | — |
| C) Sidebar defined once in reusable JS | ✅ Pass | `ai_factory.render_ai_factory_sidebar`, `create_ai_factory_shell`, `bind_ai_factory_sidebar` all defined exactly once in `ai_factory_ui.js`. | — |
| C) Dashboard uses shared sidebar | ✅ Pass | `ai_factory_dashboard.js` calls `ai_factory.create_ai_factory_shell("dashboard", inner_html)` / `bind_ai_factory_sidebar`. | — |
| C) Command Center uses shared sidebar | ✅ Pass | `ai_command_center.js` calls the same two functions with `"command-center"`. | — |
| C) Sidebar not duplicated per page | ✅ Pass | `grep` for `<aside` across both page JS files returns zero matches — the markup exists only in the shared module. | — |
| C) Sidebar is light Frappe-style | ✅ Pass | `.ai-factory-sidebar { background: var(--af-card); ... }` → `--af-card: #ffffff`, with `border-right` + soft `box-shadow`, blue active state, grey hover. | — |
| D) Dashboard route: `ai-factory-dashboard` | ✅ Pass | Exact match in `SIDEBAR_NAV`. | — |
| D) Command Center route: `ai-command-center` | ✅ Pass | Exact match in `SIDEBAR_NAV`. | — |
| D) AI Command route: `List/AI Command` | ✅ Pass | Exact match in `SIDEBAR_NAV`. | — |
| D) Settings route: `ai-factory-settings` | ⚠️ Different route | No Page named `ai-factory-settings` exists anywhere in the app (confirmed by search — only `ai-factory-dashboard` and `ai-command-center` are registered Pages). Sidebar instead routes to `Form/AI Factory Settings`, the real Settings singleton. | None — routing to the literal string `ai-factory-settings` would produce a 404 "Not Found," since that page was never built. The current route is the working equivalent. |
| D) Runtime Health route: `runtime-health` | ⚠️ Different mechanism | No Page named `runtime-health` exists. The "Runtime Health" quick action instead opens a live dialog (`ai_factory.show_runtime_health()`) backed by the existing `get_runtime_health` API. | None — same reasoning: the literal route doesn't exist; the working dialog is the functional equivalent and was a deliberate choice (a lightweight on-demand check, not a full page). |

## Findings

Exact files inspected (read directly, no assumptions from memory):

- `ai_factory/__init__.py` → `__version__ = "15.0.2"`
- `ai_factory/utils/release.py` → present, matches spec
- `ai_factory/api.py` → `get_available_apps`, `get_release_info`, `create_ai_command` all present and correct
- `ai_factory/hooks.py` → `app_include_css` and `page_js` both correctly wired
- `ai_factory/ai_factory/doctype/ai_command/ai_command.json` → `execution_mode` field confirmed Select, exact 4 options, default `Development`
- `ai_factory/ai_factory/doctype/ai_factory_settings/ai_factory_settings.json` → `default_execution_mode` field confirmed matching options/default
- `ai_factory/ai_factory/page/ai_command_center/ai_command_center.js` → Execution Mode `<select>` present and wired into the `create_ai_command` call; no `<aside>` markup (confirms no duplicated sidebar)
- `ai_factory/ai_factory/page/ai_factory_dashboard/ai_factory_dashboard.js` → version card present; no `<aside>` markup
- `ai_factory/public/js/ai_factory_ui.js` → `SIDEBAR_NAV`, `render_ai_factory_sidebar`, `create_ai_factory_shell`, `bind_ai_factory_sidebar` all defined once
- `ai_factory/public/css/ai_factory_ui.css` → sidebar background confirmed `var(--af-card)` (white/light)
- `CHANGELOG.md` → present, has a `## 15.0.2` entry
- Live check: `bench version` reports `ai_factory 15.0.2`
- Filesystem search confirmed: no `ai_factory/public/js/ai_factory_layout.js`, no `ai_factory/api/runtime_api.py`, no Page named `ai-factory-settings` or `runtime-health` anywhere in the app

## Missing Items

- **Version**: `ai_factory/__init__.py` has `__version__ = "15.0.2"`; expected `15.0.3`. This is the only genuine functional gap found.

Everything else in the checklist marked "⚠️ Different name/route" above is a
*naming* difference from the literal spec, not a missing capability — each
one is backed by a working, already-tested implementation. No code changes
are proposed for those items.

## Recommended Update Plan

1. Bump `ai_factory/__init__.py` → `__version__ = "15.0.3"`.
2. Add a `## 15.0.3` entry to `CHANGELOG.md` noting this is a verification
   pass with no functional changes (per Step 5: version stays at 15.0.3,
   not 15.0.4, since no new change beyond the already-expected 15.0.3
   baseline is being introduced).
3. No other file changes — every other checklist item is already correctly
   implemented; rewriting working code to match superficial naming in the
   checklist (e.g. renaming `ai_factory_ui.js`, splitting `api.py` into a
   package, or pointing sidebar links at pages that don't exist) would
   violate Step 4's "do not rewrite working code" / "do not duplicate
   sidebar" rules for zero functional benefit.
