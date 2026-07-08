# AI Factory 15.0.4 Dashboard UI Verification

## Summary

Status:
**PARTIAL** — the shared shell, spacing/alignment, uniform card classes, and
version card are all already correctly implemented. Three items need small,
targeted additions: the top KPI row tracks a different metric set than the
one specified here, the KPI grid doesn't collapse to a single column at true
mobile widths, and the dashboard's own Quick Actions card is missing a
"View AI Commands" link.

This report reflects the state found by reading the files directly, before
any changes were made.

## Checklist

| Item | Status | Evidence | Required Fix |
|---|---|---|---|
| A) Shared application shell | ✅ Pass | `ai_factory_dashboard.js:303` calls `ai_factory.create_ai_factory_shell("dashboard", inner_html)`, `:307` calls `bind_ai_factory_sidebar(this.$shell)`. Zero `<aside` matches in the dashboard file — the sidebar markup exists only once, in `ai_factory_ui.js`. `render_ai_factory_sidebar` marks `.sidebar-link.active` by comparing `item.key === active_page`, and `"dashboard"` is passed in, so the active route highlights correctly. | None. |
| B) Professional KPI cards | ⚠️ Partial | 6 KPI cards exist (`af-kpi-card`, icon + big number + label, hover animation via CSS) but track **Total Executions / Completed / Running / Failed / Average Duration / Readiness Score** — not the **Runtime Status / Active Execution / Recent Commands / Runtime Health / Pending Frontend Validation / AI Factory Version** set specified here. All 6 requested metrics are derivable from data `refresh_dashboard`/`get_release_info` already return — no backend change needed. | Repoint the existing 6-tile KPI grid to the specified metrics. |
| C) Better spacing and alignment | ✅ Pass | Every card uses `.af-card` (`padding: 20px 22px`), grids use consistent `gap: 18px`/`14px`, header uses `.af-header` with defined `gap`/`margin-bottom`. No cramped or broken sections found. Minor, non-blocking note: `margin-top: 10px` is repeated inline 7 times where a shared utility class would be marginally cleaner — not a functional issue, not fixed (would be unnecessary churn on working markup). | None required. |
| D) Responsive layout | ⚠️ Partial | 5 breakpoints exist (1400/1200/1100/900/640px) in `ai_factory_ui.css`. Sidebar correctly stacks to a horizontal, still-usable bar at ≤1100px (not hidden). KPI grid steps 6→3→2 columns, but **never reaches 1 column** — at the narrowest existing breakpoint (640px) it's still `repeat(2, 1fr)`, while the spec calls for single-column cards on mobile. `.af-grid-3`/`.af-sidebar` do correctly reach 1 column at 640px. | Add a narrower breakpoint collapsing `.af-kpi-grid` to 1 column on true mobile widths. |
| E) Uniform card styles | ✅ Pass | Every dashboard card consistently uses `.af-card` / `.af-card-title` / `.af-card-head` / `.af-kpi-card` (grep confirms this across all ~13 cards on the page). No literal `ai-card`/`ai-stat-card` classes exist, but the same role is filled by the `af-` prefixed system with zero duplicated inline card styling. This is a naming difference from the example classes listed, not a missing capability. | None — renaming a consistently-used, working class system to match example names would be pure churn with no functional benefit. |
| F) Quick Action panel | ⚠️ Partial | Dashboard's own Quick Actions card has: New Command → `ai-command-center` ✅, Run Smoke Test ✅, Check MVP Readiness ✅, Generate Audit Report ✅ (this covers the spec's "Runtime Audit" item). Missing: a "View AI Commands" action → `List/AI Command`. "Runtime Health" and "Refresh Dashboard" are already reachable — via the shared sidebar's own Runtime Health quick action (present on every page, not duplicated here) and the dashboard header's existing "Refresh Now" button — so no new buttons are needed for those two. | Add one "View AI Commands" quick action. |
| G) Version card | ✅ Pass | `af-version-card` in the sidebar, populated by `load_version_info()` → `ai_factory.api.get_release_info` → `render_version_info()`. Shows AI Factory version, Frappe version, Release Family, and the version policy line. Live-checked: reports `15.0.3` and `release_family: "15.x.x"`. | None. |

## Files Checked

- `ai_factory/ai_factory/page/ai_factory_dashboard/ai_factory_dashboard.js` (1264 lines, read in full)
- `ai_factory/public/js/ai_factory_ui.js` (180 lines, read in full)
- `ai_factory/public/css/ai_factory_ui.css` (1696 lines; KPI grid, sidebar, and all 5 media query blocks read)
- `ai_factory/__init__.py` → `__version__ = "15.0.3"`
- `ai_factory/utils/release.py` → present, unchanged since last verification
- `ai_factory/api.py` → `get_release_info` present and correct
- `CHANGELOG.md` → present, latest entry `## 15.0.3`
- Filesystem search confirmed no other dashboard-related JS/CSS files exist outside the ones listed above

## Already Complete

- Shared application shell (A) — Dashboard renders entirely inside `create_ai_factory_shell`, no duplicated sidebar markup, active route highlighted correctly.
- Spacing and alignment (C) — consistent card padding, grid gaps, and header layout; no cramped or broken sections.
- Uniform card styling (E) — one consistent `af-card`/`af-kpi-card` class system used everywhere, no duplicated inline card styles.
- Version card (G) — fully wired to `get_release_info`, displays version/Frappe version/release family.

## Missing Items

1. **KPI metrics** (B) — top row shows pipeline-execution stats (Total/Completed/Running/Failed/Avg Duration/Readiness) instead of the specified Runtime Status / Active Execution / Recent Commands / Runtime Health / Pending Frontend Validation / AI Factory Version.
2. **Mobile KPI columns** (D) — `.af-kpi-grid` bottoms out at 2 columns; spec wants 1 column on mobile.
3. **"View AI Commands" quick action** (F) — not present in the dashboard's own Quick Actions card.

## Recommended Update Plan

1. Repoint `compute_kpis()`/`renderKpiCards()` in `ai_factory_dashboard.js` to compute and display: Runtime Status (current command's `status`), Active Execution (`is_running` + live step), Recent Commands (count — this is exactly the existing "Total" computation, just relabeled), Runtime Health (`data.runtime_health.health_status`), Pending Frontend Validation (count of `validation_items` not yet `Passed`), and AI Factory Version (from the already-fetched release info, cached from `load_version_info()`). All six are already present in data the page already fetches — no backend change needed. Readiness Score remains visible in its existing dedicated "MVP Readiness Checklist" card further down the page; it moves out of the top KPI row only.
2. Add one CSS breakpoint (e.g. `max-width: 480px`) collapsing `.af-kpi-grid` to `repeat(1, 1fr)`.
3. Add one "View AI Commands" button to the existing Quick Actions card, routing to `frappe.set_route("List", "AI Command")` (an existing, working route — confirmed in the prior verification report).
4. Bump `ai_factory/__init__.py` to `15.0.4` and add a `## 15.0.4` CHANGELOG entry, since real code changes are being made (per Step 6 rules).

No runtime logic, Claude execution, safety rules, or backend APIs are touched — every fix above is a dashboard-display-only change using data the page already receives.
