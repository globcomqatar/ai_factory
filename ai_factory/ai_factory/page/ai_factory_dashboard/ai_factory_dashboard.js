frappe.provide("ai_factory");

// 15.0.16: display-only pipeline simplification — the real AI Execution Step
// records underneath (AI CTO Agent, Preflight Check, Claude Code Agent, File
// Change Capture, Test Runner, Build Runner, Migration Runner, Final Result)
// are unchanged; this just groups them into the cards the dashboard shows.
// Each stage's `steps` lists the real step_name(s) it represents, in
// priority order for ai_factory_pick_representative_step(). No "CEO" card —
// the CEO is the one issuing the command, not a pipeline stage, so the
// pipeline starts at AI CTO Agent.
//
// 15.4.8 — Pipeline Restore: back to exactly 5 visible stages. The 15.4.6
// "Knowledge Engineer" card (which grouped Workspace Synchronization,
// Workspace Validation, and Knowledge Update) is removed — a slow/warning/
// failed Knowledge Update made a completed build visually look blocked, even
// though Final Result never actually depended on it. Knowledge Update itself
// still runs (as background/post-processing after Final Result is decided —
// see runtime.py's run_knowledge_capture_background) and is still fully
// audited, it's just no longer part of this display array or its progress
// count. Workspace Synchronization/Validation still run exactly where they
// did before (right after Migration) — they're now grouped into the
// Deployment Agent card instead, so Workspace Validation still gets no
// pipeline card of its own.
const AI_FACTORY_PIPELINE_DISPLAY_STAGES = [
	{ key: "AI CTO Agent", label: "AI CTO Agent", icon: "organization", steps: ["AI CTO Agent"] },
	{ key: "Claude Code Agent", label: "Claude Code Agent", icon: "tool", steps: ["Preflight Check", "Claude Code Agent"] },
	{ key: "Review & Test Agent", label: "Review & Test Agent", icon: "quality-3", steps: ["File Change Capture", "Test Runner"] },
	{
		key: "Deployment Agent",
		label: "Deployment Agent",
		icon: "setting-gear",
		steps: ["Build Runner", "Migration Runner", "Workspace Synchronization", "Workspace Validation"],
	},
	{ key: "Final Result", label: "Final Result", icon: "solid-success", steps: ["Final Result"] },
];

// Picks the step that best represents a display stage grouping several real
// steps: a Failed step always wins (surface the problem), then a Running/live
// one, then — once every step in the group is Completed/Skipped/Warning — a
// Warning step wins next (15.4.7: a non-blocking Workspace Validation
// failure — e.g. Enforce Workspace Validation disabled — must not read as
// Failed, but should still be visible rather than being hidden behind the
// group's last step), otherwise the last one (the group's own final
// outcome), otherwise the first (nothing started).
function ai_factory_pick_representative_step(by_name, step_names) {
	const group = (step_names || []).map((n) => by_name[n]).filter(Boolean);
	if (!group.length) return null;

	const failed = group.find((s) => s.status === "Failed");
	if (failed) return failed;

	const running = group.find((s) => s.status === "Running" || cint(s.is_live));
	if (running) return running;

	const terminal_statuses = ["Completed", "Skipped", "Warning"];
	const all_done = group.every((s) => terminal_statuses.includes(s.status));
	if (all_done) {
		const warning = group.find((s) => s.status === "Warning");
		if (warning) return warning;
		return group[group.length - 1];
	}

	return group[0];
}

// Maps a real backend step_name to the simplified display-stage label it
// belongs to, for anywhere a raw step name would otherwise leak into a
// user-facing label (e.g. "Current Agent"). Falls back to the raw name for
// any step not part of the simplified pipeline (there currently is none).
function ai_factory_display_stage_for_step(step_name) {
	const stage = AI_FACTORY_PIPELINE_DISPLAY_STAGES.find((s) => s.steps && s.steps.includes(step_name));
	return stage ? stage.label : step_name;
}

// 15.0.17: Progress Summary counts the 5 simplified pipeline stages (AI CTO
// Agent, Claude Code Agent, Review & Test Agent, Deployment Agent, Final
// Result) instead of the 8 raw backend steps — same representative-step
// logic as the pipeline cards, so the two always agree with each other.
function ai_factory_compute_stage_summary(steps) {
	const by_name = {};
	(steps || []).forEach((s) => (by_name[s.step_name] = s));

	const stages = AI_FACTORY_PIPELINE_DISPLAY_STAGES.map((stage) => ai_factory_pick_representative_step(by_name, stage.steps));

	const total_steps = stages.length;
	const completed_steps = stages.filter((s) => s && s.status === "Completed").length;
	const failed_steps = stages.filter((s) => s && s.status === "Failed").length;
	const warning_steps = stages.filter((s) => s && s.status === "Warning").length;
	const running_steps = stages.filter((s) => s && (s.status === "Running" || cint(s.is_live))).length;
	const progress_sum = stages.reduce((sum, s) => sum + cint(s && s.progress), 0);

	return {
		total_steps,
		completed_steps,
		failed_steps,
		warning_steps,
		running_steps,
		overall_progress: total_steps ? Math.round((progress_sum / total_steps) * 100) / 100 : 0,
	};
}

// Single status → color map. Command / step / validation / MVP / health
// statuses don't collide, so one lookup covers renderStatusBadge everywhere.
const AI_FACTORY_STATUS_COLORS = {
	Draft: "gray",
	Planning: "blue",
	"Running Claude Code": "orange",
	Testing: "blue",
	Completed: "green",
	// 15.4.7 — Enforce Workspace Validation disabled: a non-blocking Workspace
	// Validation failure completes the build with a warning instead of
	// failing it — see runtime.py's mark_ready_for_frontend_testing.
	"Completed With Warnings": "orange",
	"Failed (Non-Blocking)": "orange",
	Failed: "red",
	Waiting: "gray",
	Running: "blue",
	Skipped: "gray",
	Healthy: "green",
	Warning: "orange",
	Unknown: "gray",
	Pending: "gray",
	Passed: "green",
	Blocked: "orange",
	"Not Started": "gray",
	"In Progress": "blue",
	"Not Tested": "gray",
	// Agent Assignment statuses (15.1.1) — Completed/Failed/Skipped already covered above.
	Assigned: "gray",
	Working: "blue",
	// Agent Handoff statuses (15.1.7) — Draft/Completed/Blocked already covered above.
	Sent: "blue",
	Accepted: "green",
	Rejected: "red",
	Cancelled: "gray",
	// Agent Certification statuses (15.1.9) — Draft/Failed/Passed/Warning
	// already covered above.
	Certified: "green",
	"Certified with Conditions": "orange",
	"In Review": "blue",
	Expired: "gray",
	Revoked: "red",
	// AI Factory CTO Plan planning_status (15.2.1) — Draft/Blocked/Rejected
	// already covered above.
	Ready: "green",
	Approved: "green",
	Superseded: "gray",
	// AI Factory Build Controller controller_status (15.2.2) —
	// Draft/Running/Completed/Failed/Cancelled/Blocked already covered above.
	"Waiting Approval": "orange",
	Paused: "gray",
	// 15.4.9 — Workspace Synchronization for New Features: Build Controller
	// workspace_update_status/workspace_validation_status/workspace_sync_status
	// — Not Required/Pending/Failed already covered above.
	"Not Required": "gray",
	Updated: "blue",
	Validated: "green",
};

const AI_FACTORY_LOG_TABS = [
	{ key: "all", label: "All Logs" },
	{ key: "Claude Code Agent", label: "Claude Code" },
	{ key: "Test Runner", label: "Tests" },
	{ key: "Build Runner", label: "Build" },
	{ key: "Migration Runner", label: "Migration" },
	{ key: "Workspace Synchronization", label: "Workspace Sync" },
	{ key: "Workspace Validation", label: "Workspace Validation" },
];

function ai_factory_format_duration(seconds) {
	seconds = cint(seconds);
	if (!seconds) return "";
	if (seconds < 60) return `${seconds}s`;
	const m = Math.floor(seconds / 60);
	const s = seconds % 60;
	return `${m}m ${s}s`;
}

function ai_factory_command_duration_seconds(started_at, completed_at) {
	if (!started_at || !completed_at) return null;
	const diff = moment(completed_at).diff(moment(started_at), "seconds");
	return diff >= 0 ? diff : null;
}

frappe.pages["ai-factory-dashboard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: "AI Factory Dashboard",
		single_column: true,
	});

	wrapper.ai_factory_dashboard = new ai_factory.Dashboard(page);
};

frappe.pages["ai-factory-dashboard"].on_page_show = function (wrapper) {
	if (wrapper.ai_factory_dashboard) {
		wrapper.ai_factory_dashboard.on_show();
	}
};

// Command statuses that mean the execution is over — the Live Terminal stops
// polling (permanently, not just until reconnect) once one of these is
// reached, matching every other "is this execution still active" check in
// this file.
const AI_FACTORY_TERMINAL_STOPPED_STATUSES = ["Completed", "Completed With Warnings", "Failed", "Cancelled", "Stopped"];
const AI_FACTORY_TERMINAL_MAX_RENDERED_LINES = 1000;
const AI_FACTORY_TERMINAL_AUTO_SCROLL_STORAGE_KEY = "ai_factory_live_terminal_auto_scroll";

ai_factory.Dashboard = class Dashboard {
	constructor(page) {
		this.page = page;
		this.auto_refresh = true;
		this.ai_command = null;
		this.active_log_tab = "all";
		this.recent_commands_extra = {};

		// Live Terminal (15.3.5) state — fully independent of the existing
		// Live Execution Log card/ai_factory_update handling above.
		this.terminal_execution_id = null;
		this.terminal_max_sequence = 0;
		this.terminal_paused = false;
		this.terminal_pending_while_paused = [];
		this.terminal_auto_scroll = this.get_persisted_terminal_auto_scroll();
		this.terminal_poll_interval = null;
		this.terminal_poll_in_flight = false;
		this.terminal_connected = true;
		this.terminal_finished = false;

		this.make();
		this.bind_realtime();
		this.start_polling();
		this.load_version_info();
		this.bind_terminal_realtime();
	}

	make() {
		const inner_html = `
			<div class="ai-factory-dashboard">
				<div class="af-header">
					<div class="af-header-left">
						<div class="af-title">
							${__("AI Factory Runtime Dashboard")}
							<span class="af-badge af-badge-blue af-header-running-badge" style="display: none; vertical-align: middle;">
								<span class="af-dot af-dot-pulse"></span>${__("Running")}
							</span>
						</div>
						<div class="af-subtitle">${__("Real-time execution monitor & control center")}</div>
					</div>
					<div class="af-header-right">
						<span class="af-badge af-badge-gray af-health-badge">${__("Runtime")}: —</span>
						<span class="af-badge af-badge-green af-realtime-badge">
							<span class="af-dot af-dot-pulse"></span>${__("Realtime ON")}
						</span>
						<span class="af-toggle is-on btn-auto-refresh">
							<span class="af-toggle-switch"></span>${__("Auto Refresh")}
						</span>
						<button class="af-btn af-btn-ghost btn-refresh-now">
							${frappe.utils.icon("refresh", "xs")}${__("Refresh Now")}
						</button>
					</div>
				</div>

				<div class="ai-claude-disabled-banner" style="display: none;">
					${__("Claude Code execution is disabled in AI Factory Settings. Enable it after verifying paths.")}
				</div>

				<div class="ai-manual-review-banner" style="display: none;">
					${__("Manual review required — this execution has not been verified by a human yet.")}
				</div>

				<div class="af-kpi-grid">
					<div class="af-kpi-card" data-kpi="runtime-status">
						<div class="af-kpi-icon gray">${frappe.utils.icon("dashboard", "md")}</div>
						<div class="af-kpi-value">—</div>
						<div class="af-kpi-label">${__("Runtime Status")}</div>
					</div>
					<div class="af-kpi-card" data-kpi="active-execution">
						<div class="af-kpi-icon gray">${frappe.utils.icon("refresh", "md")}</div>
						<div class="af-kpi-value">—</div>
						<div class="af-kpi-label">${__("Active Execution")}</div>
					</div>
					<div class="af-kpi-card" data-kpi="recent-commands">
						<div class="af-kpi-icon purple">${frappe.utils.icon("list-alt", "md")}</div>
						<div class="af-kpi-value">—</div>
						<div class="af-kpi-label">${__("Recent Commands")}</div>
					</div>
					<div class="af-kpi-card" data-kpi="runtime-health">
						<div class="af-kpi-icon gray">${frappe.utils.icon("solid-success", "md")}</div>
						<div class="af-kpi-value">—</div>
						<div class="af-kpi-label">${__("Runtime Health")}</div>
					</div>
					<div class="af-kpi-card" data-kpi="pending-validation">
						<div class="af-kpi-icon gray">${frappe.utils.icon("clipboard", "md")}</div>
						<div class="af-kpi-value">—</div>
						<div class="af-kpi-label">${__("Pending Validation")}</div>
					</div>
					<div class="af-kpi-card" data-kpi="version">
						<div class="af-kpi-icon teal">${frappe.utils.icon("tag", "md")}</div>
						<div class="af-kpi-value">—</div>
						<div class="af-kpi-label">${__("AI Factory Version")}</div>
					</div>
				</div>

				<div class="af-layout">
					<div class="af-main">
						<div class="af-card af-command-card">
							<div class="af-command-body">
								<div class="af-empty-state">${__("Loading...")}</div>
							</div>
						</div>

						<div class="af-card af-error-summary-card" style="display: none;">
							<div class="af-card-title af-error-summary-title">${__("Error Summary")}</div>
							<div class="af-error-summary-body" style="margin-top: 10px;"></div>
						</div>

						<div class="af-card af-pipeline-card">
							<div class="af-card-head">
								<div class="af-card-title">${__("Execution Pipeline")}</div>
								<span class="af-live-indicator" style="display: none;">
									<span class="af-dot af-dot-pulse"></span>${__("Running")}
								</span>
							</div>
							<div class="af-pipeline"></div>
						</div>

						<div class="af-card af-agent-assignments-card">
							<div class="af-card-title">${__("Agent Assignments")}</div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-agent-assignments-body"></div>
							</div>
						</div>

						<div class="af-card af-work-order-card">
							<div class="af-card-title">${__("Work Order Progress")}</div>
							<div class="af-work-order-summary" style="margin-top: 10px;"></div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-work-order-body"></div>
							</div>
						</div>

						<div class="af-card af-orchestrator-summary-card">
							<div class="af-card-title">${__("Orchestrated Runs")}</div>
							<div class="af-orchestrator-summary-body" style="margin-top: 10px;"></div>
						</div>

						<div class="af-card af-agent-memory-card">
							<div class="af-card-title">${__("Agent Memory")}</div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-agent-memory-body"></div>
							</div>
						</div>

						<div class="af-card af-skills-tools-card">
							<div class="af-card-title">${__("Agent Skills & Tools")}</div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-skills-tools-body"></div>
							</div>
						</div>

						<div class="af-card af-agent-performance-card">
							<div class="af-card-title">${__("Agent Performance")}</div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-agent-performance-summary"></div>
								<div class="af-agent-performance-lists"></div>
							</div>
						</div>

						<div class="af-card af-agent-handoffs-card">
							<div class="af-card-title">${__("Agent Handoffs")}</div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-agent-handoffs-body"></div>
							</div>
						</div>

						<div class="af-card af-agent-learning-card">
							<div class="af-card-title">${__("Agent Learning & Specialization")}</div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-agent-learning-summary"></div>
								<div class="af-agent-learning-lists"></div>
							</div>
						</div>

						<div class="af-card af-agent-certification-card">
							<div class="af-card-title">${__("Agent Certification & Readiness")}</div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-agent-certification-summary"></div>
								<div class="af-agent-certification-checks"></div>
							</div>
						</div>

						<div class="af-card af-role-profile-card">
							<div class="af-card-title">${__("Agent Role Profiles")}</div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-role-profile-body"></div>
							</div>
						</div>

						<details class="af-card ai-cto-plan-card">
							<summary class="af-card-title">${__("AI CTO Plan")}</summary>
							<pre class="af-mono-block ai-cto-plan-body"></pre>
						</details>

						<div class="af-card af-terminal-card">
							<div class="af-card-head">
								<div class="af-card-title">${__("Live Execution Log")}</div>
								<span class="af-terminal-live">${__("● LIVE")}</span>
							</div>
							<div class="af-terminal-tabs">
								${AI_FACTORY_LOG_TABS.map(
									(t) =>
										`<button class="af-terminal-tab ${t.key === "all" ? "active" : ""}" data-tab="${t.key}">${__(t.label)}</button>`
								).join("")}
							</div>
							<div class="af-terminal-body"></div>
						</div>

						<div class="af-card af-live-terminal-card">
							<div class="af-card-head">
								<div class="af-card-title">${__("Live Terminal")}</div>
								<span class="af-live-terminal-conn af-live-terminal-conn-live">${__("● LIVE")}</span>
							</div>
							<div class="af-live-terminal-meta">
								<div class="af-live-terminal-meta-item">
									<span class="af-live-terminal-meta-label">${__("Execution")}</span>
									<span class="af-live-terminal-execution-id">—</span>
								</div>
								<div class="af-live-terminal-meta-item">
									<span class="af-live-terminal-meta-label">${__("Build Controller")}</span>
									<span class="af-live-terminal-controller">—</span>
								</div>
								<div class="af-live-terminal-meta-item">
									<span class="af-live-terminal-meta-label">${__("Active Source")}</span>
									<span class="af-live-terminal-active-source">—</span>
								</div>
								<div class="af-live-terminal-meta-item">
									<span class="af-live-terminal-meta-label">${__("Status")}</span>
									<span class="af-live-terminal-status">—</span>
								</div>
							</div>
							<div class="af-live-terminal-controls">
								<label class="af-live-terminal-control">
									<input type="checkbox" class="af-live-terminal-autoscroll-toggle" checked />
									${__("Auto-scroll")}
								</label>
								<button class="btn btn-default btn-xs af-live-terminal-pause">${__("Pause")}</button>
								<button class="btn btn-default btn-xs af-live-terminal-copy">${__("Copy visible logs")}</button>
								<button class="btn btn-default btn-xs af-live-terminal-clear">${__("Clear view")}</button>
								<button class="btn btn-default btn-xs af-live-terminal-expand">${__("Expand")}</button>
								<button class="btn btn-default btn-xs af-live-terminal-view-full">${__("View full stored log")}</button>
							</div>
							<div class="af-live-terminal-body"><div class="af-live-terminal-empty">${__("No output yet.")}</div></div>
						</div>

						<div class="af-card af-checklist-card">
							<div class="af-card-head">
								<div>
									<div class="af-card-title">${__("Frontend Validation Checklist")}</div>
									<div class="af-checklist-progress"></div>
								</div>
								<span class="af-badge af-badge-gray af-checklist-overall-status">${__("Not Started")}</span>
							</div>
							<div class="af-checklist-body">
								<div class="af-empty-state">${__("Loading...")}</div>
							</div>
							<div class="af-checklist-overall-actions">
								<button class="af-btn af-btn-success af-btn-sm btn-mark-passed">${__("Mark Frontend Passed")}</button>
								<button class="af-btn af-btn-danger af-btn-sm btn-mark-failed">${__("Mark Frontend Failed")}</button>
							</div>
						</div>

						<div class="af-card af-recent-executions-card">
							<div class="af-card-title">${__("Recent Executions")}</div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-recent-executions-body"></div>
							</div>
						</div>

						<div class="af-card af-project-health-card">
							<div class="af-card-title">${__("Project Health")}</div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-project-health-body"></div>
							</div>
						</div>

						<div class="af-card af-workspace-reconciliation-card">
							<div class="af-card-head">
								<div class="af-card-title">${__("Phase 2.5 Workspace Reconciliation")}</div>
								<span class="af-badge af-badge-gray af-workspace-reconciliation-badge">${__("Loading...")}</span>
							</div>
							<div class="af-table-wrap" style="margin-top: 10px;">
								<div class="af-workspace-reconciliation-body"></div>
							</div>
						</div>

						<details class="af-card ai-audit-report-card">
							<summary class="af-card-title">
								${__("Runtime Audit Report")}
								<span class="af-badge af-badge-gray ai-audit-report-badge" style="margin-left: 8px;">${__("Not generated yet")}</span>
							</summary>
							<pre class="af-mono-block ai-audit-report-body">${__('No report generated yet. Click "Generate Audit Report".')}</pre>
						</details>

						<details class="af-card af-execution-summary-card">
							<summary class="af-card-title">${__("Execution Summary")}</summary>
							<div class="af-summary-rows" style="margin-top: 10px;"></div>
						</details>
					</div>

					<div class="af-sidebar">
						<div class="af-card af-health-card">
							<div class="af-card-title">${__("Runtime Health")}</div>
							<div class="af-health-checks" style="margin-top: 10px;"></div>
						</div>
						<div class="af-card af-progress-card">
							<div class="af-card-title">${__("Progress Summary")}</div>
							<div class="af-progress-body" style="margin-top: 10px;"></div>
						</div>
						<div class="af-card af-quick-actions-card">
							<div class="af-card-title">${__("Quick Actions")}</div>
							<div class="af-quick-actions" style="margin-top: 12px;">
								<button class="af-quick-action btn-new-command">
									${frappe.utils.icon("add", "sm")}${__("New Command")}
								</button>
								<button class="af-quick-action btn-view-commands">
									${frappe.utils.icon("list", "sm")}${__("View AI Commands")}
								</button>
								<button class="af-quick-action btn-run-smoke-test">
									${frappe.utils.icon("quality-3", "sm")}${__("Run Smoke Test")}
								</button>
								<button class="af-quick-action btn-generate-audit">
									${frappe.utils.icon("printer", "sm")}${__("Audit Report")}
								</button>
							</div>
						</div>
						<div class="af-card af-version-card">
							<div class="af-card-title">${__("AI Factory Version")}</div>
							<div class="af-version-body" style="margin-top: 10px;">
								<div class="af-empty-state">${__("Loading...")}</div>
							</div>
						</div>
						<div class="af-card af-roadmap-card">
							<div class="af-card-title">${__("Development Roadmap")}</div>
							<div class="af-roadmap-body" style="margin-top: 10px;">
								<div class="af-empty-state">${__("Loading...")}</div>
							</div>
						</div>
						<div class="af-card af-build-controller-card">
							<div class="af-card-title">${__("Autonomous Build Controller")}</div>
							<div class="af-build-controller-body" style="margin-top: 10px;">
								<div class="af-empty-state">${__("Loading...")}</div>
							</div>
							<div class="af-build-controller-actions" style="margin-top: 10px; display: none;">
								<button class="af-btn af-btn-ghost af-btn-sm btn-continue-next-build">${__("Continue Next Build")}</button>
								<button class="af-btn af-btn-success af-btn-sm btn-approve-controller">${__("Approve Controller")}</button>
								<button class="af-btn af-btn-ghost af-btn-sm btn-pause-controller">${__("Pause Controller")}</button>
							</div>
						</div>
					</div>
				</div>
			</div>
		`;

		this.page.main.html(ai_factory.create_ai_factory_shell("dashboard", inner_html));

		this.$shell = this.page.main.find(".ai-factory-shell");
		this.$wrapper = this.page.main.find(".ai-factory-dashboard");
		ai_factory.bind_ai_factory_sidebar(this.$shell);
		this.bind_events();
	}

	bind_events() {
		this.$wrapper.on("click", ".btn-auto-refresh", (e) => {
			this.auto_refresh = !this.auto_refresh;
			$(e.currentTarget).toggleClass("is-on", this.auto_refresh);
			if (this.auto_refresh) this.refresh_data();
		});

		this.$wrapper.on("click", ".btn-refresh-now", () => this.refresh_data());

		this.$wrapper.on("click", ".btn-plan-only", () => this.start_development_execution("Plan Only"));
		this.$wrapper.on("click", ".btn-start-development", () => this.start_development_execution());

		this.$wrapper.on("click", ".btn-new-command", () => frappe.set_route("ai-command-center"));
		this.$wrapper.on("click", ".btn-view-commands", () => frappe.set_route("List", "AI Command"));

		this.$wrapper.on("click", ".btn-open-record", () => {
			if (!this.ai_command) {
				frappe.msgprint(__("Create or open an AI Command from the AI Command Center first."));
				return;
			}
			frappe.set_route("Form", "AI Command", this.ai_command);
		});

		this.$wrapper.on("click", ".af-terminal-tab", (e) => {
			this.active_log_tab = $(e.currentTarget).attr("data-tab");
			this.$wrapper.find(".af-terminal-tab").removeClass("active");
			$(e.currentTarget).addClass("active");
			this.renderLiveLogs(this.data || {});
		});

		// Live Terminal (15.3.5) controls — independent of the Live Execution
		// Log card's tab handler above.
		this.$wrapper.on("change", ".af-live-terminal-autoscroll-toggle", (e) => {
			this.terminal_auto_scroll = $(e.currentTarget).is(":checked");
			this.persist_terminal_auto_scroll(this.terminal_auto_scroll);
			if (this.terminal_auto_scroll) this.scroll_terminal_to_bottom();
		});
		this.$wrapper.on("click", ".af-live-terminal-pause", () => this.toggle_terminal_pause());
		this.$wrapper.on("click", ".af-live-terminal-copy", () => this.copy_terminal_visible_logs());
		this.$wrapper.on("click", ".af-live-terminal-clear", () => this.clear_terminal_view());
		this.$wrapper.on("click", ".af-live-terminal-expand", () => this.toggle_terminal_expand());
		this.$wrapper.on("click", ".af-live-terminal-view-full", () => {
			if (!this.terminal_execution_id) return;
			frappe.set_route("List", "AI Runtime Terminal Log", { execution_id: this.terminal_execution_id });
		});

		this.$wrapper.on("click", ".btn-item-pass, .btn-item-fail, .btn-item-block", (e) => {
			const $item = $(e.currentTarget).closest(".af-checklist-item");
			const item_name = $item.attr("data-item");
			const status = $(e.currentTarget).hasClass("btn-item-pass")
				? "Passed"
				: $(e.currentTarget).hasClass("btn-item-fail")
				? "Failed"
				: "Blocked";
			this.update_validation_item(item_name, status);
		});

		this.$wrapper.on("click", ".btn-mark-passed", () => this.mark_overall_validation("Passed"));
		this.$wrapper.on("click", ".btn-mark-failed", () => this.mark_overall_validation("Failed"));

		this.$wrapper.on("click", ".btn-cancel-execution", () => this.cancel_execution());
		this.$wrapper.on("click", ".btn-retry-step", () => this.retry_failed_step());
		this.$wrapper.on("click", ".btn-recalculate-final-result", () => this.recalculate_final_result());
		this.$wrapper.on("click", ".btn-run-smoke-test", () => this.run_smoke_test());
		this.$wrapper.on("click", ".btn-generate-audit", () => this.generate_audit_report());

		this.$wrapper.on("click", ".btn-continue-next-build", () => this.continue_next_build());
		this.$wrapper.on("click", ".btn-approve-controller", () => this.approve_build_controller());
		this.$wrapper.on("click", ".btn-pause-controller", () => this.pause_build_controller());

		this.$wrapper.on("click", ".af-recent-execution-row", (e) => {
			const command = $(e.currentTarget).attr("data-command");
			if (command) {
				frappe.set_route("ai-factory-dashboard", command);
			}
		});
	}

	start_development_execution(force_mode) {
		if (!this.ai_command) {
			frappe.msgprint(__("Create or open an AI Command from the AI Command Center first."));
			return;
		}

		const args = { ai_command: this.ai_command };
		if (force_mode) args.execution_mode = force_mode;

		frappe.call({
			method: "ai_factory.ai_factory.runtime.start_development_execution",
			args,
			freeze: true,
			freeze_message: __("Starting execution..."),
			callback: (r) => {
				if (r.message) {
					frappe.show_alert({ message: __("Execution started"), indicator: "blue" });
					this.refresh_data();
				}
			},
			error: (r) => ai_factory.handle_call_error(r),
		});
	}

	update_validation_item(item_name, status) {
		frappe.prompt(
			[{ fieldname: "notes", fieldtype: "Small Text", label: __("Notes (optional)") }],
			(values) => {
				frappe.call({
					method: "ai_factory.ai_factory.runtime.update_frontend_validation_item",
					args: { item_name, status, notes: values.notes || "" },
					freeze: true,
					callback: () => this.refresh_data(),
					error: (r) => ai_factory.handle_call_error(r),
				});
			},
			__("Mark item as {0}", [status]),
			__("Save")
		);
	}

	mark_overall_validation(status) {
		if (!this.ai_command) {
			frappe.msgprint(__("Create or open an AI Command from the AI Command Center first."));
			return;
		}
		frappe.prompt(
			[{ fieldname: "notes", fieldtype: "Small Text", label: __("Notes (optional)") }],
			(values) => {
				frappe.call({
					method: "ai_factory.ai_factory.runtime.mark_frontend_validation",
					args: { ai_command: this.ai_command, status, notes: values.notes || "" },
					freeze: true,
					callback: () => {
						frappe.show_alert({ message: __("Frontend validation marked {0}", [status]), indicator: "blue" });
						this.refresh_data();
					},
					error: (r) => ai_factory.handle_call_error(r),
				});
			},
			__("Mark Frontend Validation"),
			__("Save")
		);
	}

	cancel_execution() {
		if (!this.ai_command) {
			frappe.msgprint(__("Create or open an AI Command from the AI Command Center first."));
			return;
		}
		frappe.confirm(__("Cancel this execution? The current step will finish, then the next one will be skipped."), () => {
			frappe.call({
				method: "ai_factory.ai_factory.runtime.cancel_execution",
				args: { ai_command: this.ai_command },
				freeze: true,
				callback: () => {
					frappe.show_alert({ message: __("Cancellation requested"), indicator: "orange" });
					this.refresh_data();
				},
				error: (r) => ai_factory.handle_call_error(r),
			});
		});
	}

	retry_failed_step() {
		if (!this.ai_command) {
			frappe.msgprint(__("Create or open an AI Command from the AI Command Center first."));
			return;
		}
		frappe.call({
			method: "ai_factory.ai_factory.runtime.retry_failed_step",
			args: { ai_command: this.ai_command },
			freeze: true,
			freeze_message: __("Retrying failed step..."),
			callback: (r) => {
				if (r.message) {
					frappe.show_alert({ message: __("Retrying {0}", [r.message.retrying]), indicator: "blue" });
					this.refresh_data();
				}
			},
			error: (r) => ai_factory.handle_call_error(r),
		});
	}

	recalculate_final_result() {
		if (!this.ai_command) {
			frappe.msgprint(__("Create or open an AI Command from the AI Command Center first."));
			return;
		}
		frappe.confirm(
			__(
				"Recalculate this execution's Final Result to Completed With Warnings? Only use this when Workspace Validation was the sole recorded failure and Enforce Workspace Validation is now disabled. The original audit trail is kept as-is."
			),
			() => {
				frappe.call({
					method: "ai_factory.ai_factory.runtime.recalculate_final_result",
					args: { ai_command: this.ai_command },
					freeze: true,
					freeze_message: __("Recalculating final result..."),
					callback: (r) => {
						if (r.message) {
							frappe.show_alert({ message: __("Final Result recalculated to {0}", [r.message.status]), indicator: "orange" });
							this.refresh_data();
						}
					},
					error: (r) => ai_factory.handle_call_error(r),
				});
			}
		);
	}

	run_smoke_test() {
		if (!this.ai_command) {
			frappe.msgprint(__("Create or open an AI Command from the AI Command Center first."));
			return;
		}
		frappe.call({
			method: "ai_factory.ai_factory.runtime.run_smoke_test",
			args: { ai_command: this.ai_command },
			freeze: true,
			freeze_message: __("Running smoke test..."),
			callback: () => {
				frappe.show_alert({ message: __("Smoke test completed"), indicator: "green" });
				this.refresh_data();
			},
			error: (r) => ai_factory.handle_call_error(r),
		});
	}

	generate_audit_report() {
		if (!this.ai_command) {
			frappe.msgprint(__("Create or open an AI Command from the AI Command Center first."));
			return;
		}
		frappe.call({
			method: "ai_factory.ai_factory.runtime.generate_runtime_audit_report",
			args: { ai_command: this.ai_command },
			freeze: true,
			freeze_message: __("Generating audit report..."),
			callback: (r) => {
				if (r.message) {
					this.$wrapper.find(".ai-audit-report-body").text(r.message.report);
					this.$wrapper.find(".ai-audit-report-card").prop("open", true);
				}
			},
		});
	}

	// 15.2.2 Autonomous Build Controller actions. Server-side
	// frappe.only_for("System Manager") is authoritative regardless of the
	// client-side visibility toggles in renderBuildControllerSummary.
	continue_next_build() {
		if (!this._latest_build_controller_name) return;
		frappe.call({
			method: "ai_factory.ai_factory.build_controller.continue_autonomous_builds",
			args: { controller_name: this._latest_build_controller_name },
			freeze: true,
			freeze_message: __("Continuing to next roadmap build..."),
			callback: (r) => {
				const message = r.message || {};
				frappe.show_alert({
					message: message.continued ? __("Next build started") : __("Not continued: {0}", [message.reason || ""]),
					indicator: message.continued ? "blue" : "orange",
				});
				this.refresh_data();
			},
			error: (r) => ai_factory.handle_call_error(r),
		});
	}

	approve_build_controller() {
		if (!this._latest_build_controller_name) return;
		frappe.confirm(__("Approve this Build Controller? This clears it to run."), () => {
			frappe.call({
				method: "ai_factory.ai_factory.build_controller.approve_build_controller",
				args: { controller_name: this._latest_build_controller_name },
				freeze: true,
				callback: () => {
					frappe.show_alert({ message: __("Build Controller approved"), indicator: "green" });
					this.refresh_data();
				},
				error: (r) => ai_factory.handle_call_error(r),
			});
		});
	}

	pause_build_controller() {
		if (!this._latest_build_controller_name) return;
		frappe.confirm(__("Pause this Build Controller? The current stage finishes, then the next one is skipped."), () => {
			frappe.call({
				method: "ai_factory.ai_factory.build_controller.pause_build_controller",
				args: { controller_name: this._latest_build_controller_name },
				freeze: true,
				callback: () => {
					frappe.show_alert({ message: __("Pause requested"), indicator: "orange" });
					this.refresh_data();
				},
				error: (r) => ai_factory.handle_call_error(r),
			});
		});
	}

	on_show() {
		const route = frappe.get_route();
		this.ai_command = route[1] || null;
		this.refresh_data();
	}

	start_polling() {
		if (this.poll_interval) return;
		this.isPolling = false;
		// Slightly longer than the original 5s — enough headroom that a normal
		// refresh_dashboard round trip finishes well before the next tick, so
		// the isPolling guard below is rarely even needed in the common case.
		this.poll_interval = setInterval(() => {
			if (typeof document !== "undefined" && document.hidden) return; // tab inactive — skip this tick
			if (frappe.get_route()[0] !== "ai-factory-dashboard" || !this.auto_refresh) return;
			if (this.isPolling) return; // previous poll still in flight — skip, don't stack requests
			this.refresh_data();
		}, 6000);
	}

	stop_polling() {
		if (this.poll_interval) {
			clearInterval(this.poll_interval);
			this.poll_interval = null;
		}
	}

	bind_realtime() {
		frappe.realtime.on("ai_factory_update", (data) => {
			if (!data) return;
			if (this.ai_command) {
				if (data.command && data.command.name === this.ai_command) {
					this.render(data);
				}
			} else {
				this.render(data);
			}
		});
	}

	// Guarded by isPolling so the recurring poll and any manual trigger (Refresh
	// Now, or the refresh a button handler fires after its own call completes)
	// never run two refreshes concurrently — a same-row source of the dashboard
	// racing the runtime engine's own writes to the same AI Command.
	refresh_data() {
		if (this.isPolling) return;
		this.isPolling = true;

		let pending = 2;
		const done = () => {
			pending -= 1;
			if (pending <= 0) this.isPolling = false;
		};

		frappe.call({
			method: "ai_factory.ai_factory.runtime.refresh_dashboard",
			args: { ai_command: this.ai_command },
			callback: (r) => {
				if (r.message) this.render(r.message);
			},
			always: done,
		});
		this.load_recent_commands_extra(done);
	}

	// Enrich the Recent Executions table with execution_mode/final_result via
	// Frappe's own generic list API — avoids touching ai_factory's backend at all.
	load_recent_commands_extra(done) {
		frappe.call({
			method: "frappe.client.get_list",
			args: {
				doctype: "AI Command",
				fields: ["name", "execution_mode", "final_result"],
				order_by: "creation desc",
				limit_page_length: 5,
			},
			callback: (r) => {
				const extra = {};
				(r.message || []).forEach((d) => (extra[d.name] = d));
				this.recent_commands_extra = extra;
				if (this.data) this.renderRecentExecutions(this.data.recent_commands || []);
			},
			always: done || (() => {}),
		});
	}

	render(data) {
		this.data = data;
		if (data.command && !this.ai_command) {
			this.ai_command = data.command.name;
		}

		this.renderHeader(data);
		this.renderKpiCards(data);
		this.renderCurrentCommand(data.command, data.steps || [], data.settings || {});
		this.render_claude_disabled_banner(data.settings || {});
		this.render_manual_review_banner(data.command);
		this.render_cto_plan(data.command);
		this.renderPipeline(data.steps || []);
		this.renderAgentAssignments(data.agent_assignments || []);
		this.renderWorkOrderProgress(data.work_order_summary, data.work_orders || []);
		this.renderOrchestratorSummary(data.orchestrator_summary);
		this.renderAgentMemory(data.agent_memories || []);
		this.renderSkillsToolsSummary(data.skills_tools_summary);
		this.renderAgentPerformance(data.agent_performance_summary);
		this.renderAgentHandoffs(data.agent_handoffs || []);
		this.renderAgentLearning(data.specialization_summary);
		this.renderAgentCertification(data.certification_summary, data.skills_tools_summary);
		this.renderRoleProfiles(data.role_profile_summary);
		this.renderLiveLogs(data);
		this.render_live_terminal_meta(data);
		this.render_execution_summary_rows(data.command);
		this.renderProgressSummary(ai_factory_compute_stage_summary(data.steps || []));
		this.renderRecentExecutions(data.recent_commands || []);
		this.render_persisted_audit_report(data.command);
		this.renderRoadmapProgress(data.roadmap_progress);
		this.renderBuildControllerSummary(data.build_controller_summary);
		this.renderProjectHealth(data.project_health_summary || []);
		this.renderWorkspaceReconciliation(data.phase_2_5_workspace_reconciliation);

		if (data.validation_items !== undefined) {
			this.renderValidationChecklist(data.validation_items, data.command);
		}
		if (data.runtime_health !== undefined) {
			this.renderRuntimeHealth(data.runtime_health);
		}
		if (data.error_summary !== undefined || data.warning_summary !== undefined) {
			this.render_error_summary(data.error_summary, data.warning_summary);
		}
	}

	// ---------------------------------------------------------------------
	// Shared render helpers
	// ---------------------------------------------------------------------

	renderStatusBadge(status, color) {
		color = color || AI_FACTORY_STATUS_COLORS[status] || "gray";
		return `<span class="af-badge af-badge-${color}">${frappe.utils.escape_html(status || "")}</span>`;
	}

	renderProgressBar(progress, status) {
		progress = cint(progress);
		const color = { Running: "blue", Completed: "green", Failed: "red", Warning: "orange" }[status] || "gray";
		return `
			<div class="af-progress-track">
				<div class="af-progress-fill ${color}" style="width: ${progress}%;"></div>
			</div>
		`;
	}

	// ---------------------------------------------------------------------
	// Header
	// ---------------------------------------------------------------------

	renderHeader(data) {
		this.$wrapper.find(".btn-auto-refresh").toggleClass("is-on", this.auto_refresh);

		const command = data && data.command;
		const steps = (data && data.steps) || [];
		const is_running = (command && cint(command.is_running)) || steps.some((s) => cint(s.is_live) || s.status === "Running");
		this.$wrapper.find(".af-header-running-badge").css("display", is_running ? "inline-flex" : "none");
	}

	// ---------------------------------------------------------------------
	// KPI cards
	// ---------------------------------------------------------------------

	compute_kpis(data) {
		const command = data.command;
		const steps = data.steps || [];
		const recent_count = (data.recent_commands || []).length;

		const runtime_status = command ? command.status : null;
		const live_step = steps.find((s) => cint(s.is_live)) || steps.find((s) => s.status === "Running");
		const is_active = !!(command && cint(command.is_running)) || !!live_step;

		const health_status = (data.runtime_health && data.runtime_health.health_status) || null;

		const validation_items = data.validation_items || [];
		const pending_validation = validation_items.filter((i) => i.status !== "Passed").length;

		return {
			runtime_status,
			is_active,
			recent_count,
			health_status,
			pending_validation,
			validation_total: validation_items.length,
		};
	}

	renderKpiCards(data) {
		const k = this.compute_kpis(data);
		const set = (key, value) => this.$wrapper.find(`.af-kpi-card[data-kpi="${key}"] .af-kpi-value`).text(value);
		const set_color = (key, color) =>
			this.$wrapper.find(`.af-kpi-card[data-kpi="${key}"] .af-kpi-icon`).attr("class", `af-kpi-icon ${color}`);

		set("runtime-status", k.runtime_status ? __(k.runtime_status) : "—");
		set_color("runtime-status", k.runtime_status ? AI_FACTORY_STATUS_COLORS[k.runtime_status] || "gray" : "gray");

		set("active-execution", k.is_active ? __("Running") : __("Idle"));
		set_color("active-execution", k.is_active ? "blue" : "gray");

		set("recent-commands", k.recent_count || 0);

		set("runtime-health", k.health_status ? __(k.health_status) : "—");
		set_color("runtime-health", k.health_status ? AI_FACTORY_STATUS_COLORS[k.health_status] || "gray" : "gray");

		set("pending-validation", k.validation_total ? `${k.pending_validation}/${k.validation_total}` : "—");
		set_color("pending-validation", k.pending_validation > 0 ? "orange" : "green");

		if (this.version_info) {
			set("version", `v${this.version_info.ai_factory_version}`);
		}
	}

	// ---------------------------------------------------------------------
	// Current Command
	// ---------------------------------------------------------------------

	renderCurrentCommand(command, steps, settings) {
		const $body = this.$wrapper.find(".af-command-body");

		if (!command) {
			$body.html(`<div class="af-empty-state">${__("Select or create an AI Command to start monitoring execution.")}</div>`);
			return;
		}

		const live_step = (steps || []).find((s) => cint(s.is_live)) || (steps || []).find((s) => s.status === "Running");
		const current_agent = live_step ? ai_factory_display_stage_for_step(live_step.step_name) : "—";
		const is_running = cint(command.is_running);

		// 15.4.7 — Recalculate Final Result: only offered when this exact
		// command was failed solely by Workspace Validation and enforcement is
		// currently off, so it can only ever affect that one narrow case.
		const can_recalculate =
			command.status === "Failed" &&
			command.failed_step === "Workspace Validation" &&
			!cint((settings || {}).enforce_workspace_validation);

		const meta = [
			{ label: __("Project"), value: command.project_app || "—" },
			{ label: __("Execution Mode"), value: command.execution_mode || "—" },
			{ label: __("Risk"), value: command.risk_level || "—" },
			{ label: __("Started At"), value: command.started_at ? frappe.datetime.str_to_user(command.started_at) : "—" },
			{ label: __("Current Agent"), value: current_agent },
		];

		$body.html(`
			<div class="af-command-head">
				<div>
					<div class="af-command-title">
						${frappe.utils.escape_html(command.command_title || command.name)}
						<a class="af-command-link btn-open-record">${__("View Record")} ↗</a>
					</div>
					<div class="text-muted" style="font-size: 11.5px; margin-top: 2px;">${frappe.utils.escape_html(command.name)}</div>
				</div>
				<div>${this.renderStatusBadge(command.status)}</div>
			</div>
			<div class="af-meta-grid">
				${meta
					.map(
						(m) => `
					<div class="af-meta-item">
						<div class="af-meta-item-label">${m.label}</div>
						<div class="af-meta-item-value">${frappe.utils.escape_html(m.value)}</div>
					</div>
				`
					)
					.join("")}
			</div>
			${
				command.command_message
					? `<div class="af-command-message">${frappe.utils.escape_html(command.command_message)}</div>`
					: ""
			}
			${
				is_running
					? `<div class="af-live-indicator" style="margin-top: 14px;"><span class="af-dot af-dot-pulse"></span>${__(
							"Running"
					  )}${cint(command.cancel_requested) ? " · " + __("Cancel Requested") : ""}</div>`
					: ""
			}
			<div class="af-command-actions">
				<button class="af-btn af-btn-ghost af-btn-sm btn-plan-only">${__("Start Plan Only")}</button>
				<button class="af-btn af-btn-primary af-btn-sm btn-start-development">${__("Start Development Execution")}</button>
				<button class="af-btn af-btn-ghost af-btn-sm btn-cancel-execution">${__("Cancel Execution")}</button>
				<button class="af-btn af-btn-ghost af-btn-sm btn-retry-step">${__("Retry Failed Step")}</button>
				${
					can_recalculate
						? `<button class="af-btn af-btn-ghost af-btn-sm btn-recalculate-final-result">${__("Recalculate Final Result")}</button>`
						: ""
				}
			</div>
		`);
	}

	// ---------------------------------------------------------------------
	// Pipeline
	// ---------------------------------------------------------------------

	renderPipeline(steps) {
		const $row = this.$wrapper.find(".af-pipeline");
		const by_name = {};
		steps.forEach((s) => (by_name[s.step_name] = s));

		const any_live = steps.some((s) => cint(s.is_live) || s.status === "Running");
		this.$wrapper.find(".af-pipeline-card .af-live-indicator").css("display", any_live ? "inline-flex" : "none");

		const cards = AI_FACTORY_PIPELINE_DISPLAY_STAGES.map((stage, idx) => {
			const step = ai_factory_pick_representative_step(by_name, stage.steps);
			const status = (step && step.status) || "Waiting";
			const progress = (step && step.progress) || 0;
			const message = (step && step.current_message) || "";
			const duration = ai_factory_format_duration(step && step.duration_seconds);
			const is_live = !!(step && cint(step.is_live)) || status === "Running";
			const has_error = !!(step && cint(step.has_error));
			const has_warning = status === "Warning";

			const state_class =
				status === "Running" || is_live
					? "is-running"
					: status === "Completed"
					? "is-completed"
					: has_warning
					? "is-warning"
					: status === "Failed"
					? "is-failed"
					: "is-waiting";

			const connector =
				idx === 0
					? ""
					: `<div class="af-pipeline-connector ${state_class === "is-running" || state_class === "is-completed" ? "is-active" : ""}">${frappe.utils.icon(
							"right",
							"sm"
					  )}</div>`;

			// 15.4.7: a "Warning" step (currently only Workspace Validation with
			// Enforce Workspace Validation disabled) reads as "Completed With
			// Warning" on the card — not a bare "Warning" and never "Failed" —
			// so this group (e.g. the Deployment Agent card, which now also
			// includes Workspace Synchronization/Validation) never looks like a
			// blocking failure for a non-blocking one.
			const badge_label = has_warning ? __("Completed With Warning") : status;

			return `
				${connector}
				<div class="af-pipeline-step ${state_class}">
					<div class="af-pipeline-step-head">
						<span class="af-pipeline-step-num">${idx + 1}</span>
						<span class="af-pipeline-step-icon af-icon">${frappe.utils.icon(stage.icon || "tool", "sm")}</span>
						<span class="af-pipeline-step-title">${frappe.utils.escape_html(stage.label)}</span>
						${is_live ? `<span class="af-live-dot" title="${__("Live")}"></span>` : ""}
					</div>
					<div class="af-pipeline-step-badge">${this.renderStatusBadge(badge_label, has_warning ? "orange" : undefined)}</div>
					${this.renderProgressBar(progress, status)}
					<div class="af-pipeline-step-footer">
						<span>${progress}%</span>
						<span>${duration}${
				has_warning
					? ` · <span style="color: var(--af-warning);">${__("Warning")}</span>`
					: has_error
					? ` · <span style="color: var(--af-danger);">${__("Error")}</span>`
					: ""
			}</span>
					</div>
					<div class="af-pipeline-step-message" title="${frappe.utils.escape_html(message)}">${frappe.utils.escape_html(message)}</div>
				</div>
			`;
		}).join("");

		$row.html(cards);
	}

	// ---------------------------------------------------------------------
	// Live terminal log
	// ---------------------------------------------------------------------

	renderLiveLogs(data) {
		const steps = data.steps || [];
		const by_name = {};
		steps.forEach((s) => (by_name[s.step_name] = s));

		const $body = this.$wrapper.find(".af-terminal-body");
		const tab = this.active_log_tab || "all";

		const colorize_step = (step_name) => {
			const cls = step_name === "Claude Code Agent" ? "is-claude" : "";
			return `<span class="af-log-step ${cls}">[${frappe.utils.escape_html(step_name || "")}]</span>`;
		};

		const colorize_message = (message) => {
			const escaped = frappe.utils.escape_html(message || "");
			return escaped.replace(/^(\[\d{4}-\d{2}-\d{2}[^\]]*\])/, '<span class="af-log-ts">$1</span>');
		};

		let is_live = false;
		let html = "";

		if (tab === "all") {
			const logs = data.logs || [];
			is_live = steps.some((s) => cint(s.is_live));
			if (!logs.length) {
				html = `<div class="af-terminal-empty">${__("No log output yet")}</div>`;
			} else {
				html = logs
					.map((l) => `<div class="af-terminal-line">${colorize_step(l.step_name)} ${colorize_message(l.message)}</div>`)
					.join("");
			}
		} else {
			const step = by_name[tab];
			is_live = !!(step && cint(step.is_live));
			const text = (step && step.log_output) || __("No output yet");
			html = `<div class="af-terminal-line">${colorize_message(text)}</div>`;
		}

		$body.html(html);
		$body.scrollTop($body[0].scrollHeight);

		this.$wrapper.find(".af-terminal-live").toggle(is_live).css("display", is_live ? "flex" : "none");
	}

	// ---------------------------------------------------------------------
	// Live Terminal (15.3.5) — independent of "Live Execution Log" above.
	// Backed by ai_factory.ai_factory.terminal.get_terminal_lines (initial
	// load / polling catch-up) and the "ai_factory_terminal_output" realtime
	// event (one event per line — see terminal.py). Max 1000 rendered DOM
	// lines to bound memory on a long run; the full history is always in
	// AI Runtime Terminal Log ("View full stored log").
	// ---------------------------------------------------------------------

	get_persisted_terminal_auto_scroll() {
		try {
			const stored = window.localStorage.getItem(AI_FACTORY_TERMINAL_AUTO_SCROLL_STORAGE_KEY);
			return stored === null ? true : stored === "1";
		} catch (e) {
			return true;
		}
	}

	persist_terminal_auto_scroll(value) {
		try {
			window.localStorage.setItem(AI_FACTORY_TERMINAL_AUTO_SCROLL_STORAGE_KEY, value ? "1" : "0");
		} catch (e) {
			// localStorage unavailable — the toggle still works for this page load.
		}
	}

	// Meta header (Execution ID / Build Controller / Active Source / Status)
	// + detecting a new execution_id to (re)load from ai_factory.render(data)'s
	// existing per-refresh cycle — the actual line content comes from
	// bind_terminal_realtime()/load_terminal_lines(), not from this payload
	// (which only carries flattened log_output text, no sequence/source/stream).
	render_live_terminal_meta(data) {
		const command = data.command || {};
		const steps = data.steps || [];
		const $card = this.$wrapper.find(".af-live-terminal-card");
		if (!$card.length) return;

		$card.find(".af-live-terminal-execution-id").text(command.name || "—");
		$card.find(".af-live-terminal-controller").text(command.build_controller || "—");

		const live_step = steps.find((s) => cint(s.is_live));
		$card.find(".af-live-terminal-active-source").text(live_step ? live_step.step_name : command.status || "—");
		$card.find(".af-live-terminal-status").text(command.status || "—");

		const finished = AI_FACTORY_TERMINAL_STOPPED_STATUSES.includes(command.status);
		this.terminal_finished = finished;
		if (finished) this.stop_terminal_polling();

		if (command.name && command.name !== this.terminal_execution_id) {
			this.load_terminal_lines(command.name);
		}
	}

	bind_terminal_realtime() {
		frappe.realtime.on("ai_factory_terminal_output", (payload) => {
			if (!payload || payload.execution_id !== this.terminal_execution_id) return;
			this.append_terminal_line(payload);
		});

		// frappe.realtime.socket is a real socket.io-client instance — Frappe
		// doesn't wrap it, so both the native connect/disconnect events and
		// the .connected boolean work directly.
		frappe.realtime.on("disconnect", () => {
			this.terminal_connected = false;
			this.update_terminal_connection_badge();
			this.maybe_start_terminal_polling();
		});
		frappe.realtime.on("connect", () => {
			this.terminal_connected = true;
			this.update_terminal_connection_badge();
			this.stop_terminal_polling();
		});
		if (frappe.realtime.socket && frappe.realtime.socket.connected === false) {
			this.terminal_connected = false;
		}
		this.update_terminal_connection_badge();
	}

	update_terminal_connection_badge() {
		const $badge = this.$wrapper.find(".af-live-terminal-conn");
		if (!$badge.length) return;
		if (this.terminal_connected) {
			$badge.removeClass("af-live-terminal-conn-disconnected").addClass("af-live-terminal-conn-live").text(__("● LIVE"));
		} else {
			$badge.removeClass("af-live-terminal-conn-live").addClass("af-live-terminal-conn-disconnected").text(__("● Disconnected"));
		}
	}

	// Initial load / execution change — resets local dedup + DOM state, then
	// loads the latest 200 persisted lines in sequence order (oldest first).
	load_terminal_lines(execution_id) {
		this.terminal_execution_id = execution_id;
		this.terminal_max_sequence = 0;
		this.terminal_paused = false;
		this.terminal_pending_while_paused = [];
		this.$wrapper.find(".af-live-terminal-pause").text(__("Pause"));
		this.$wrapper.find(".af-live-terminal-body").empty();

		frappe.call({
			method: "ai_factory.ai_factory.terminal.get_terminal_lines",
			args: { execution_id, limit: 200 },
			callback: (r) => {
				const rows = r.message || [];
				if (!rows.length) {
					this.$wrapper.find(".af-live-terminal-body").html(`<div class="af-live-terminal-empty">${__("No output yet.")}</div>`);
					return;
				}
				rows.forEach((row) =>
					this.append_terminal_line({
						execution_id,
						controller_name: row.controller_name,
						timestamp: row.timestamp,
						source: row.source,
						stream: row.stream,
						line: row.message,
						sequence: row.sequence,
					})
				);
				this.maybe_start_terminal_polling();
			},
		});
	}

	// The single entry point both realtime delivery and polling catch-up go
	// through — dedup (sequence > max seen) is always evaluated against the
	// CURRENT max at render time, not a value captured when a request was
	// issued, so an in-flight poll response can never re-render a line a
	// realtime message already delivered while it was in flight.
	append_terminal_line(payload) {
		if (!payload || cint(payload.sequence) <= this.terminal_max_sequence) return;
		this.terminal_max_sequence = cint(payload.sequence);

		if (this.terminal_paused) {
			this.terminal_pending_while_paused.push(payload);
			return;
		}
		this.render_terminal_line_dom(payload);
	}

	render_terminal_line_dom(payload) {
		const $body = this.$wrapper.find(".af-live-terminal-body");
		if (!$body.length) return;
		$body.find(".af-live-terminal-empty").remove();

		const stream = payload.stream || "stdout";
		// moment() parses both the realtime payload's ISO8601 timestamp
		// (Python isoformat()) and the space-separated format Frappe's own
		// serialization uses for the polled/initial-load path — a plain
		// string split would only handle one of the two.
		const time_label = payload.timestamp && moment(payload.timestamp).isValid() ? moment(payload.timestamp).format("HH:mm:ss") : "";
		const prefix = stream === "command" ? "$ " : "";
		const line_html = `
			<div class="af-live-terminal-line af-live-terminal-line-${frappe.utils.escape_html(stream)}">
				<span class="af-live-terminal-line-ts">${frappe.utils.escape_html(time_label)}</span>
				<span class="af-live-terminal-line-source">${frappe.utils.escape_html(payload.source || "")}</span>
				<span class="af-live-terminal-line-text">${prefix}${frappe.utils.escape_html(payload.line || "")}</span>
			</div>
		`;
		$body.append(line_html);

		while ($body.children().length > AI_FACTORY_TERMINAL_MAX_RENDERED_LINES) {
			$body.children().first().remove();
		}

		if (this.terminal_auto_scroll) this.scroll_terminal_to_bottom();
	}

	scroll_terminal_to_bottom() {
		const $body = this.$wrapper.find(".af-live-terminal-body");
		if ($body.length) $body.scrollTop($body[0].scrollHeight);
	}

	// Pause/Resume only affects what's rendered client-side — the execution
	// itself is never paused or slowed. Lines that arrive while paused are
	// buffered (dedup still tracked via terminal_max_sequence) and flushed
	// into the DOM on Resume.
	toggle_terminal_pause() {
		this.terminal_paused = !this.terminal_paused;
		this.$wrapper.find(".af-live-terminal-pause").text(this.terminal_paused ? __("Resume") : __("Pause"));
		if (!this.terminal_paused) {
			const pending = this.terminal_pending_while_paused;
			this.terminal_pending_while_paused = [];
			pending.forEach((payload) => this.render_terminal_line_dom(payload));
		}
	}

	copy_terminal_visible_logs() {
		const $body = this.$wrapper.find(".af-live-terminal-body");
		const text = $body
			.find(".af-live-terminal-line")
			.map((_, el) => $(el).text().trim())
			.get()
			.join("\n");
		if (!text) {
			frappe.show_alert({ message: __("Nothing to copy yet"), indicator: "orange" });
			return;
		}
		navigator.clipboard
			.writeText(text)
			.then(() => frappe.show_alert({ message: __("Copied visible logs"), indicator: "green" }))
			.catch(() => frappe.show_alert({ message: __("Could not copy — clipboard unavailable"), indicator: "red" }));
	}

	// Clears only the browser panel — never touches AI Runtime Terminal Log.
	// terminal_max_sequence is left untouched too, so new/polled lines keep
	// appending correctly after a clear instead of replaying from scratch.
	clear_terminal_view() {
		this.$wrapper.find(".af-live-terminal-body").html(`<div class="af-live-terminal-empty">${__("No output yet.")}</div>`);
	}

	toggle_terminal_expand() {
		const $card = this.$wrapper.find(".af-live-terminal-card");
		const expanded = $card.toggleClass("af-live-terminal-expanded").hasClass("af-live-terminal-expanded");
		this.$wrapper.find(".af-live-terminal-expand").text(expanded ? __("Collapse") : __("Expand"));
		if (this.terminal_auto_scroll) this.scroll_terminal_to_bottom();
	}

	// Realtime-unavailable fallback — only runs while disconnected AND the
	// execution hasn't already reached a terminal status (render_live_terminal_meta
	// stops it the moment one is reached, and it's never restarted afterward
	// even if a stray disconnect/connect fires later).
	maybe_start_terminal_polling() {
		if (this.terminal_poll_interval || this.terminal_connected || this.terminal_finished || !this.terminal_execution_id) return;
		this.terminal_poll_interval = setInterval(() => this.poll_terminal_lines(), 4000);
	}

	stop_terminal_polling() {
		if (this.terminal_poll_interval) {
			clearInterval(this.terminal_poll_interval);
			this.terminal_poll_interval = null;
		}
	}

	poll_terminal_lines() {
		if (this.terminal_poll_in_flight || !this.terminal_execution_id) return;
		this.terminal_poll_in_flight = true;
		frappe.call({
			method: "ai_factory.ai_factory.terminal.get_terminal_lines",
			args: { execution_id: this.terminal_execution_id, after_sequence: this.terminal_max_sequence },
			callback: (r) => {
				(r.message || []).forEach((row) =>
					this.append_terminal_line({
						execution_id: this.terminal_execution_id,
						controller_name: row.controller_name,
						timestamp: row.timestamp,
						source: row.source,
						stream: row.stream,
						line: row.message,
						sequence: row.sequence,
					})
				);
			},
			always: () => {
				this.terminal_poll_in_flight = false;
			},
		});
	}

	// ---------------------------------------------------------------------
	// Frontend validation checklist
	// ---------------------------------------------------------------------

	renderValidationChecklist(items, command) {
		const overall_status = (command && command.frontend_validation_status) || "Not Started";
		const color = AI_FACTORY_STATUS_COLORS[overall_status] || "gray";
		this.$wrapper
			.find(".af-checklist-overall-status")
			.attr("class", `af-badge af-badge-${color} af-checklist-overall-status`)
			.text(__(overall_status));

		const $body = this.$wrapper.find(".af-checklist-body");
		const $progress = this.$wrapper.find(".af-checklist-progress");

		if (!items || !items.length) {
			$progress.text("");
			$body.html(
				`<div class="af-empty-state">${__(
					"No checklist yet — generated automatically once the AI CTO plan is ready."
				)}</div>`
			);
			return;
		}

		const passed_count = items.filter((i) => i.status === "Passed").length;
		$progress.text(__("{0} of {1} passed", [passed_count, items.length]));

		const rows = items
			.map((item) => {
				return `
					<div class="af-checklist-item" data-item="${frappe.utils.escape_html(item.name)}">
						<div>
							<div class="af-checklist-item-title">
								${item.sequence}. ${frappe.utils.escape_html(item.item_title)}
								${this.renderStatusBadge(item.status)}
							</div>
							${
								item.item_description
									? `<div class="af-checklist-item-desc">${frappe.utils.escape_html(item.item_description)}</div>`
									: ""
							}
							${item.notes ? `<div class="af-checklist-item-notes">${__("Notes")}: ${frappe.utils.escape_html(item.notes)}</div>` : ""}
						</div>
						<div class="af-checklist-item-actions">
							<button class="af-btn af-btn-success af-btn-sm btn-item-pass">${__("Pass")}</button>
							<button class="af-btn af-btn-danger af-btn-sm btn-item-fail">${__("Fail")}</button>
							<button class="af-btn af-btn-ghost af-btn-sm btn-item-block">${__("Block")}</button>
						</div>
					</div>
				`;
			})
			.join("");

		$body.html(rows);
	}

	// ---------------------------------------------------------------------
	// Runtime health (header badge + sidebar detail card)
	// ---------------------------------------------------------------------

	renderRuntimeHealth(health) {
		const $badge = this.$wrapper.find(".af-health-badge");
		if (health) {
			const color = AI_FACTORY_STATUS_COLORS[health.health_status] || "gray";
			$badge.attr("class", `af-badge af-badge-${color} af-health-badge`);
			$badge.attr("title", health.message || "");
			$badge.text(`${__("Runtime")}: ${__(health.health_status)}`);
		}

		const $body = this.$wrapper.find(".af-health-checks");
		if (!health) {
			$body.html(`<div class="af-empty-state">${__("Loading...")}</div>`);
			return;
		}

		const rows = (health.checks || [])
			.map((c) => {
				if (c.label === "Last Execution") {
					return `
						<div class="af-health-row">
							<span class="af-health-row-label">${__("Last Execution")}</span>
							${this.renderStatusBadge(c.detail || __("None"))}
						</div>
					`;
				}
				return `
					<div class="af-health-row">
						<span class="af-health-row-label">${frappe.utils.escape_html(c.label)}</span>
						${this.renderStatusBadge(c.ok ? __("OK") : __("Missing"), c.ok ? "green" : "red")}
					</div>
				`;
			})
			.join("");

		const has_live = health.live_steps && health.live_steps.length;

		$body.html(`
			${rows}
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Live Step")}</span>
				${this.renderStatusBadge(has_live ? __("Yes") : __("No"), has_live ? "blue" : "gray")}
			</div>
		`);
	}

	// ---------------------------------------------------------------------
	// Progress summary (sidebar)
	// ---------------------------------------------------------------------

	renderProgressSummary(summary) {
		const $body = this.$wrapper.find(".af-progress-body");
		const stats = [
			{ label: __("Completed"), value: summary.completed_steps || 0 },
			{ label: __("Running"), value: summary.running_steps || 0 },
			{ label: __("Warnings"), value: summary.warning_steps || 0 },
			{ label: __("Failed"), value: summary.failed_steps || 0 },
			{ label: __("Total Steps"), value: summary.total_steps || 0 },
		];
		const overall_progress = summary.overall_progress || 0;

		$body.html(`
			<div class="af-progress-summary-grid">
				${stats
					.map(
						(s) => `
					<div>
						<div class="af-progress-stat-value">${s.value}</div>
						<div class="af-progress-stat-label">${s.label}</div>
					</div>
				`
					)
					.join("")}
			</div>
			<div class="af-progress-overall-track">
				<div class="af-progress-overall-fill" style="width: ${overall_progress}%;"></div>
			</div>
			<div class="af-progress-overall-label">${overall_progress}% ${__("overall")}</div>
		`);
	}

	// ---------------------------------------------------------------------
	// Recent executions table
	// ---------------------------------------------------------------------

	renderRecentExecutions(commands) {
		const $body = this.$wrapper.find(".af-recent-executions-body");

		// Dashboard display only — full execution history stays in the AI
		// Command list/report views. Server already limits this to 5 (creation
		// desc, so latest first); sliced again here defensively.
		commands = (commands || []).slice(0, 5);

		if (!commands.length) {
			$body.html(`<div class="af-empty-state">${__("No AI Commands yet")}</div>`);
			return;
		}

		const rows = commands
			.map((c) => {
				const active = c.name === this.ai_command ? "active" : "";
				const extra = this.recent_commands_extra[c.name] || {};
				const duration_seconds = ai_factory_command_duration_seconds(c.started_at, c.completed_at);

				return `
					<tr class="af-recent-execution-row ${active}" data-command="${frappe.utils.escape_html(c.name)}">
						<td>
							<div class="af-table-title">${frappe.utils.escape_html(c.command_title || c.name)}</div>
							<div class="af-table-sub">${frappe.utils.escape_html(c.name)}</div>
						</td>
						<td>${frappe.utils.escape_html(c.project_app || "—")}</td>
						<td>${frappe.utils.escape_html(extra.execution_mode || "—")}</td>
						<td>${this.renderStatusBadge(c.status)}</td>
						<td>${c.started_at ? frappe.datetime.str_to_user(c.started_at) : "—"}</td>
						<td>${duration_seconds !== null ? ai_factory_format_duration(duration_seconds) : "—"}</td>
						<td>${frappe.utils.escape_html((extra.final_result || "—").toString().slice(0, 60))}</td>
					</tr>
				`;
			})
			.join("");

		$body.html(`
			<table class="af-table">
				<thead>
					<tr>
						<th>${__("Command")}</th>
						<th>${__("Project")}</th>
						<th>${__("Mode")}</th>
						<th>${__("Status")}</th>
						<th>${__("Started At")}</th>
						<th>${__("Duration")}</th>
						<th>${__("Result")}</th>
					</tr>
				</thead>
				<tbody>${rows}</tbody>
			</table>
		`);
	}

	// 15.1.1 — Agent Assignment Foundation. Assignment-tracking display only:
	// who was assigned to the current execution and their status, nothing
	// interactive. Backend never requires this to render for the pipeline
	// itself to work (see ai_factory.ai_factory.assignments).
	renderAgentAssignments(assignments) {
		const $body = this.$wrapper.find(".af-agent-assignments-body");

		if (!assignments || !assignments.length) {
			$body.html(`<div class="af-empty-state">${__("No agent assignments for this execution yet")}</div>`);
			return;
		}

		const rows = assignments
			.map(
				(a) => `
					<tr>
						<td>${frappe.utils.escape_html(a.agent_name || a.agent_code || a.agent || "—")}</td>
						<td>${frappe.utils.escape_html(a.role_in_execution || "—")}</td>
						<td>${this.renderStatusBadge(a.assignment_status)}</td>
						<td>${frappe.utils.escape_html(a.division || "—")}</td>
					</tr>
				`
			)
			.join("");

		$body.html(`
			<table class="af-table">
				<thead>
					<tr>
						<th>${__("Agent Name")}</th>
						<th>${__("Role")}</th>
						<th>${__("Status")}</th>
						<th>${__("Division")}</th>
					</tr>
				</thead>
				<tbody>${rows}</tbody>
			</table>
		`);
	}

	// 15.4.4 — Work Order Dashboard. This execution's own Work Orders (15.4.0)
	// only — a status-count summary (reusing the same af-progress-summary-grid/
	// af-progress-track markup as the sidebar Progress Summary card) plus the
	// ordered list itself in a plain af-table, same shape as Agent Assignments
	// above. Nothing interactive, no new Dashboard layout.
	renderWorkOrderProgress(summary, work_orders) {
		const $summary = this.$wrapper.find(".af-work-order-summary");
		const $body = this.$wrapper.find(".af-work-order-body");

		const total = cint(summary && summary.total);
		if (!total) {
			$summary.html("");
			$body.html(`<div class="af-empty-state">${__("No Work Orders for this execution yet")}</div>`);
			return;
		}

		const stats = [
			{ label: __("Total"), value: total },
			{ label: __("Completed"), value: cint(summary.Completed) },
			{ label: __("In Progress"), value: cint(summary["In Progress"]) },
			{ label: __("Blocked"), value: cint(summary.Blocked) },
			{ label: __("Failed"), value: cint(summary.Failed) },
		];
		const completed_pct = Math.round((cint(summary.Completed) / total) * 10000) / 100;

		$summary.html(`
			<div class="af-progress-summary-grid">
				${stats
					.map(
						(s) => `
					<div>
						<div class="af-progress-stat-value">${s.value}</div>
						<div class="af-progress-stat-label">${s.label}</div>
					</div>
				`
					)
					.join("")}
			</div>
			<div class="af-progress-track" style="margin-top: 12px;">
				<div class="af-progress-fill green" style="width: ${completed_pct}%;"></div>
			</div>
			<div class="af-version-policy text-muted">${completed_pct}% ${__("completed")}</div>
		`);

		if (!work_orders || !work_orders.length) {
			$body.html(`<div class="af-empty-state">${__("No Work Orders for this execution yet")}</div>`);
			return;
		}

		const rows = work_orders
			.map(
				(wo) => `
					<tr>
						<td>
							<div class="af-table-title">${frappe.utils.escape_html(wo.work_order_title || wo.name)}</div>
							<div class="af-table-sub">${frappe.utils.escape_html(wo.name)}</div>
						</td>
						<td>${frappe.utils.escape_html(wo.work_order_type || "—")}</td>
						<td>${this.renderStatusBadge(wo.status)}</td>
						<td>${wo.started_at ? frappe.datetime.str_to_user(wo.started_at) : "—"}</td>
						<td>${wo.completed_at ? frappe.datetime.str_to_user(wo.completed_at) : "—"}</td>
					</tr>
				`
			)
			.join("");

		$body.html(`
			<table class="af-table">
				<thead>
					<tr>
						<th>${__("Work Order")}</th>
						<th>${__("Type")}</th>
						<th>${__("Status")}</th>
						<th>${__("Started At")}</th>
						<th>${__("Completed At")}</th>
					</tr>
				</thead>
				<tbody>${rows}</tbody>
			</table>
		`);
	}

	// 15.5.5 — Orchestrator Dashboard Summary. Rolled-up, system-wide count of
	// orchestrated multi-agent runs (AI Commands using the Work Order system,
	// not the single-agent Full Pipeline default) by active/queued/completed —
	// see ai_factory.ai_factory.orchestrator.get_orchestrator_dashboard_summary.
	// Deliberately just four stat counts, reusing the same
	// af-progress-summary-grid stat styling as Work Order Progress above — no
	// raw Work Order or AI Command listing, no new CSS needed.
	renderOrchestratorSummary(summary) {
		const $body = this.$wrapper.find(".af-orchestrator-summary-body");
		const total = cint(summary && summary.total_orchestrated_runs);

		if (!total) {
			$body.html(`<div class="af-empty-state">${__("No orchestrated multi-agent runs yet")}</div>`);
			return;
		}

		const stats = [
			{ label: __("Total"), value: total },
			{ label: __("Active"), value: cint(summary.active_runs) },
			{ label: __("Queued"), value: cint(summary.queued_runs) },
			{ label: __("Completed"), value: cint(summary.completed_runs) },
		];

		$body.html(`
			<div class="af-progress-summary-grid">
				${stats
					.map(
						(s) => `
					<div>
						<div class="af-progress-stat-value">${s.value}</div>
						<div class="af-progress-stat-label">${s.label}</div>
					</div>
				`
					)
					.join("")}
			</div>
		`);
	}

	// 15.1.4 — Agent Memory & Runtime Context Foundation. Simple, read-only
	// display of the latest 5 active memories system-wide (not scoped to the
	// currently viewed execution — see runtime.refresh_dashboard). Nothing
	// interactive, no new Dashboard layout — one more small card, same shape
	// as Agent Assignments above.
	renderAgentMemory(memories) {
		const $body = this.$wrapper.find(".af-agent-memory-body");

		if (!memories || !memories.length) {
			$body.html(`<div class="af-empty-state">${__("No relevant agent memory found")}</div>`);
			return;
		}

		const rows = memories
			.map(
				(m) => `
					<tr>
						<td>${frappe.utils.escape_html(m.memory_title || "—")}</td>
						<td>${frappe.utils.escape_html(m.project_app || "—")}</td>
						<td>${frappe.utils.escape_html(m.agent_name || m.agent_code || "—")}</td>
						<td>${frappe.utils.escape_html(m.memory_type || "—")}</td>
						<td>${frappe.utils.escape_html(m.memory_priority || "—")}</td>
					</tr>
				`
			)
			.join("");

		$body.html(`
			<table class="af-table">
				<thead>
					<tr>
						<th>${__("Memory Title")}</th>
						<th>${__("Project App")}</th>
						<th>${__("Agent")}</th>
						<th>${__("Type")}</th>
						<th>${__("Priority")}</th>
					</tr>
				</thead>
				<tbody>${rows}</tbody>
			</table>
		`);
	}

	// 15.1.5 — Agent Skills & Tool Registry. Rolled-up counts only (see
	// ai_factory.ai_factory.skills.get_skills_tools_summary) — never a raw
	// skill/tool listing here, matching that registry's System-Manager-only
	// permissions. Nothing interactive, no new Dashboard layout.
	renderSkillsToolsSummary(summary) {
		const $body = this.$wrapper.find(".af-skills-tools-body");

		if (!summary) {
			$body.html(`<div class="af-empty-state">${__("No skills/tools data available")}</div>`);
			return;
		}

		// 15.1.11 fix: "Agents With Verified Skills" removed from this card —
		// the default seed never sets is_verified, so this always read a
		// misleading 0 on a fresh install. "Agents With Skills" (a more
		// useful, always-accurate number) now lives on the Agent
		// Certification & Readiness card instead (see renderAgentCertification)
		// — showing it here too would just recreate the "duplicate metric"
		// problem this same release fixes elsewhere. agents_with_verified_skills
		// is still returned by get_skills_tools_summary for any future
		// Agent-Management-specific view; it's simply not rendered on the
		// main dashboard.
		$body.html(`
			<table class="af-table">
				<tbody>
					<tr>
						<td>${__("Total Active Skills")}</td>
						<td>${frappe.utils.escape_html(String(summary.total_active_skills ?? 0))}</td>
					</tr>
					<tr>
						<td>${__("Total Active Tools")}</td>
						<td>${frappe.utils.escape_html(String(summary.total_active_tools ?? 0))}</td>
					</tr>
					<tr>
						<td>${__("High-Risk Tools Requiring Approval")}</td>
						<td>${frappe.utils.escape_html(String(summary.high_risk_tools_requiring_approval ?? 0))}</td>
					</tr>
				</tbody>
			</table>
		`);
	}

	// 15.1.6 — Agent Performance & KPIs. Rolled-up counts + top-performer /
	// needing-attention lists only (see
	// ai_factory.ai_factory.kpi.get_agent_performance_summary) — never a raw
	// AI Factory Agent KPI listing, matching that doctype's System-Manager-
	// only permissions. Nothing interactive, no new Dashboard layout.
	renderAgentPerformance(summary) {
		const $summary = this.$wrapper.find(".af-agent-performance-summary");
		const $lists = this.$wrapper.find(".af-agent-performance-lists");

		if (!summary) {
			$summary.html(`<div class="af-empty-state">${__("No agent performance data available")}</div>`);
			$lists.html("");
			return;
		}

		$summary.html(`
			<table class="af-table">
				<tbody>
					<tr>
						<td>${__("Overall Average Success Rate")}</td>
						<td>${frappe.utils.escape_html(String(summary.average_success_rate ?? 0))}%</td>
					</tr>
					<tr>
						<td>${__("Total Completed Assignments")}</td>
						<td>${frappe.utils.escape_html(String(summary.total_completed_assignments ?? 0))}</td>
					</tr>
					<tr>
						<td>${__("Total Failed Assignments")}</td>
						<td>${frappe.utils.escape_html(String(summary.total_failed_assignments ?? 0))}</td>
					</tr>
				</tbody>
			</table>
		`);

		const renderAgentList = (title, agents) => {
			const heading = `<div style="font-weight: 600; margin-top: 12px; margin-bottom: 6px;">${__(title)}</div>`;
			if (!agents || !agents.length) {
				return `${heading}<div class="af-empty-state">${__("No rated agents yet")}</div>`;
			}
			const rows = agents
				.map(
					(a) => `
						<tr>
							<td>${frappe.utils.escape_html(a.agent_name || a.agent_code || "—")}</td>
							<td>${frappe.utils.escape_html(a.performance_grade || "—")}</td>
							<td>${frappe.utils.escape_html(String(a.reliability_score ?? 0))}%</td>
						</tr>
					`
				)
				.join("");
			return `
				${heading}
				<table class="af-table">
					<thead>
						<tr>
							<th>${__("Agent")}</th>
							<th>${__("Grade")}</th>
							<th>${__("Reliability")}</th>
						</tr>
					</thead>
					<tbody>${rows}</tbody>
				</table>
			`;
		};

		$lists.html(
			renderAgentList("Top Performing Agents", summary.top_performing_agents) +
				renderAgentList("Agents Needing Attention", summary.agents_needing_attention)
		);
	}

	// 15.1.7 — Agent Collaboration & Handoffs. Latest 5 active handoffs
	// system-wide (see ai_factory.ai_factory.handoffs.get_recent_handoffs) —
	// nothing interactive, no new Dashboard layout, same plain-table shape as
	// Agent Assignments/Agent Memory above.
	renderAgentHandoffs(handoffs) {
		const $body = this.$wrapper.find(".af-agent-handoffs-body");

		if (!handoffs || !handoffs.length) {
			$body.html(`<div class="af-empty-state">${__("No agent handoffs recorded yet")}</div>`);
			return;
		}

		const rows = handoffs
			.map(
				(h) => `
					<tr>
						<td>${frappe.utils.escape_html(h.from_agent_name || h.from_agent_code || "System")}</td>
						<td>${frappe.utils.escape_html(h.to_agent_name || h.to_agent_code || "—")}</td>
						<td>${frappe.utils.escape_html(h.handoff_type || "—")}</td>
						<td>${this.renderStatusBadge(h.handoff_status)}</td>
						<td>${frappe.utils.escape_html(h.priority || "—")}</td>
					</tr>
				`
			)
			.join("");

		$body.html(`
			<table class="af-table">
				<thead>
					<tr>
						<th>${__("From Agent")}</th>
						<th>${__("To Agent")}</th>
						<th>${__("Type")}</th>
						<th>${__("Status")}</th>
						<th>${__("Priority")}</th>
					</tr>
				</thead>
				<tbody>${rows}</tbody>
			</table>
		`);
	}

	// 15.1.8 — Agent Learning & Specialization. Rolled-up counts + top/
	// improved/low-confidence agent lists only (see
	// ai_factory.ai_factory.specialization.get_specialization_dashboard_summary)
	// — never a raw Specialization/Learning Event listing. Nothing
	// interactive, no new Dashboard layout.
	renderAgentLearning(summary) {
		const $summary = this.$wrapper.find(".af-agent-learning-summary");
		const $lists = this.$wrapper.find(".af-agent-learning-lists");

		if (!summary) {
			$summary.html(`<div class="af-empty-state">${__("No learning/specialization data available")}</div>`);
			$lists.html("");
			return;
		}

		$summary.html(`
			<table class="af-table">
				<tbody>
					<tr>
						<td>${__("Recent Learning Events (7 days)")}</td>
						<td>${frappe.utils.escape_html(String(summary.recent_learning_events_count ?? 0))}</td>
					</tr>
				</tbody>
			</table>
		`);

		const renderSpecializationList = (title, rows) => {
			const heading = `<div style="font-weight: 600; margin-top: 12px; margin-bottom: 6px;">${__(title)}</div>`;
			if (!rows || !rows.length) {
				return `${heading}<div class="af-empty-state">${__("No data yet")}</div>`;
			}
			const body = rows
				.map(
					(r) => `
						<tr>
							<td>${frappe.utils.escape_html(r.agent_name || r.agent_code || "—")}</td>
							<td>${frappe.utils.escape_html(r.specialization_name || "—")}</td>
							<td>${frappe.utils.escape_html(r.specialization_level || "—")}</td>
							<td>${frappe.utils.escape_html(String(r.confidence_score ?? 0))}%</td>
						</tr>
					`
				)
				.join("");
			return `
				${heading}
				<table class="af-table">
					<thead>
						<tr>
							<th>${__("Agent")}</th>
							<th>${__("Specialization")}</th>
							<th>${__("Level")}</th>
							<th>${__("Confidence")}</th>
						</tr>
					</thead>
					<tbody>${body}</tbody>
				</table>
			`;
		};

		const improvedHeading = `<div style="font-weight: 600; margin-top: 12px; margin-bottom: 6px;">${__(
			"Most Improved Agents"
		)}</div>`;
		const improvedRows = summary.most_improved_agents || [];
		const improvedHtml = !improvedRows.length
			? `${improvedHeading}<div class="af-empty-state">${__("No data yet")}</div>`
			: `
				${improvedHeading}
				<table class="af-table">
					<thead>
						<tr>
							<th>${__("Agent")}</th>
							<th>${__("Positive Learning Events")}</th>
						</tr>
					</thead>
					<tbody>${improvedRows
						.map(
							(r) => `
								<tr>
									<td>${frappe.utils.escape_html(r.agent_name || r.agent_code || "—")}</td>
									<td>${frappe.utils.escape_html(String(r.positive_event_count ?? 0))}</td>
								</tr>
							`
						)
						.join("")}</tbody>
				</table>
			`;

		$lists.html(
			renderSpecializationList("Top Specialized Agents", summary.top_specialized_agents) +
				improvedHtml +
				renderSpecializationList("Agents With Low Confidence", summary.low_confidence_specializations)
		);
	}

	// 15.1.9 — Agent Certification & Readiness. Rolled-up counts only (see
	// ai_factory.ai_factory.certification.get_certification_dashboard_summary)
	// — never a raw Certification/Readiness Check listing. Nothing
	// interactive, no new Dashboard layout.
	//
	// 15.1.11 fix: simplified to the 5 metrics spec section 5 recommends
	// (Active Agents / Agents With Skills / Certified Agents / Production
	// Ready Agents / Agents Needing Attention) — "Certified Agents" now
	// counts Certified + Certified with Conditions (see
	// get_certification_dashboard_summary's own docstring for why a
	// literal-only "Certified" filter read a misleading 0), and the
	// per-check "Latest Readiness Checks" detail table is no longer
	// rendered here (moved conceptually to Agent Management — the data is
	// still returned by the backend, just not shown on the main
	// dashboard). agents_with_skills comes from the Skills & Tools summary,
	// not this one, so it's passed in separately rather than duplicating
	// that query here.
	renderAgentCertification(summary, skillsToolsSummary) {
		const $summary = this.$wrapper.find(".af-agent-certification-summary");
		const $checks = this.$wrapper.find(".af-agent-certification-checks");
		$checks.html("");

		if (!summary) {
			$summary.html(`<div class="af-empty-state">${__("No certification/readiness data available")}</div>`);
			return;
		}

		const agentsWithSkills = skillsToolsSummary ? String(skillsToolsSummary.agents_with_skills ?? 0) : __("Not calculated");

		$summary.html(`
			<table class="af-table">
				<tbody>
					<tr>
						<td>${__("Active Agents")}</td>
						<td>${frappe.utils.escape_html(String(summary.active_agents_count ?? 0))}</td>
					</tr>
					<tr>
						<td>${__("Agents With Skills")}</td>
						<td>${frappe.utils.escape_html(agentsWithSkills)}</td>
					</tr>
					<tr>
						<td>${__("Certified Agents")}</td>
						<td>${frappe.utils.escape_html(String(summary.certified_count ?? 0))}</td>
					</tr>
					<tr>
						<td>${__("Production Ready Agents")}</td>
						<td>${frappe.utils.escape_html(String(summary.production_ready_count ?? 0))}</td>
					</tr>
					<tr>
						<td>${__("Agents Needing Attention")}</td>
						<td>${frappe.utils.escape_html(String(summary.agents_needing_attention_count ?? 0))}</td>
					</tr>
				</tbody>
			</table>
		`);
	}

	// 15.1.10 — Agent Role Profiles & Professional Identity. Rolled-up
	// counts only (see
	// ai_factory.ai_factory.role_profiles.get_role_profile_dashboard_summary)
	// — never a raw agent listing. Nothing interactive, no new Dashboard
	// layout.
	renderRoleProfiles(summary) {
		const $body = this.$wrapper.find(".af-role-profile-body");

		if (!summary) {
			$body.html(`<div class="af-empty-state">${__("No role profile data available")}</div>`);
			return;
		}

		$body.html(`
			<table class="af-table">
				<tbody>
					<tr>
						<td>${__("Profiles Completed")}</td>
						<td>${frappe.utils.escape_html(String(summary.profiles_completed ?? 0))} / ${frappe.utils.escape_html(
							String(summary.total_active_agents ?? 0)
						)}</td>
					</tr>
					<tr>
						<td>${__("Profiles Missing Responsibilities")}</td>
						<td>${frappe.utils.escape_html(String(summary.profiles_missing_responsibilities ?? 0))}</td>
					</tr>
					<tr>
						<td>${__("Profiles Missing System Prompt")}</td>
						<td>${frappe.utils.escape_html(String(summary.profiles_missing_system_prompt ?? 0))}</td>
					</tr>
				</tbody>
			</table>
		`);
	}

	// ---------------------------------------------------------------------
	// Remaining supporting renderers (banners, plan, audit, templates, etc.)
	// ---------------------------------------------------------------------

	render_error_summary(error_summary, warning_summary) {
		const $card = this.$wrapper.find(".af-error-summary-card");
		const $title = this.$wrapper.find(".af-error-summary-title");
		const $body = this.$wrapper.find(".af-error-summary-body");

		if (error_summary) {
			$card.show().removeClass("af-error-summary-card-warning");
			$title.text(__("Error Summary"));
			$body.html(`
				<div class="af-error-row"><strong>${__("Failed Step")}:</strong> ${frappe.utils.escape_html(error_summary.failed_step || "")}</div>
				<div class="af-error-row"><strong>${__("Cause")}:</strong> ${frappe.utils.escape_html(error_summary.cause || "")}</div>
				<div class="af-error-row"><strong>${__("Suggested Fix")}:</strong> ${frappe.utils.escape_html(error_summary.suggested_fix || "")}</div>
				<div class="af-error-row"><strong>${__("Retry Available")}:</strong> ${error_summary.retry_allowed ? __("Yes") : __("No")}</div>
				${error_summary.retry_count ? `<div class="af-error-row"><strong>${__("Retry Count")}:</strong> ${error_summary.retry_count}</div>` : ""}
			`);
			return;
		}

		// 15.4.7 — no blocking failure, but Workspace Validation left a
		// non-blocking warning (Enforce Workspace Validation disabled): same
		// card, "Warning Summary" heading instead of "Error Summary".
		if (warning_summary) {
			$card.show().addClass("af-error-summary-card-warning");
			$title.text(__("Warning Summary"));
			$body.html(`
				<div class="af-error-row">${frappe.utils.escape_html(
					__("Workspace Validation failed but did not block build completion.")
				)}</div>
				<div class="af-error-row"><strong>${__("Step")}:</strong> ${frappe.utils.escape_html(warning_summary.step || "")}</div>
				<div class="af-error-row"><strong>${__("Cause")}:</strong> ${frappe.utils.escape_html(warning_summary.cause || "")}</div>
				<div class="af-error-row"><strong>${__("Recommended Action")}:</strong> ${frappe.utils.escape_html(warning_summary.suggested_fix || "")}</div>
			`);
			return;
		}

		$card.hide().removeClass("af-error-summary-card-warning");
	}

	render_persisted_audit_report(command) {
		const has_report = !!(command && command.runtime_audit_report);
		const text = has_report ? command.runtime_audit_report : __('No report generated yet. Click "Generate Audit Report".');
		this.$wrapper.find(".ai-audit-report-body").text(text);

		// 15.0.17: the report is now generated automatically at the end of every
		// execution (success, failure, or cancel) — this badge is just a quick
		// visual cue that one is already there, no click needed.
		this.$wrapper
			.find(".ai-audit-report-badge")
			.attr("class", `af-badge af-badge-${has_report ? "green" : "gray"} ai-audit-report-badge`)
			.text(has_report ? __("Generated") : __("Not generated yet"));
	}

	// Version info is static for the life of the page — fetched once here
	// rather than on every 5s refresh_data() poll.
	load_version_info() {
		frappe.call({
			method: "ai_factory.api.get_release_info",
			callback: (r) => {
				this.version_info = r.message;
				this.render_version_info(r.message);
				this.$wrapper.find('.af-kpi-card[data-kpi="version"] .af-kpi-value').text(
					r.message ? `v${r.message.ai_factory_version}` : "—"
				);
			},
		});
	}

	render_version_info(info) {
		const $body = this.$wrapper.find(".af-version-body");
		if (!info) {
			$body.html(`<div class="af-empty-state">${__("Unable to load version info")}</div>`);
			return;
		}
		$body.html(`
			<div class="af-health-row">
				<span class="af-health-row-label">${__("AI Factory")}</span>
				<span>${frappe.utils.escape_html(info.ai_factory_version)}</span>
			</div>
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Frappe")}</span>
				<span>${frappe.utils.escape_html(info.frappe_version)}</span>
			</div>
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Release Family")}</span>
				<span>${frappe.utils.escape_html(info.release_family)}</span>
			</div>
			<div class="af-version-policy text-muted">${frappe.utils.escape_html(info.version_policy)}</div>
		`);
	}

	// 15.2.0 Roadmap Runner foundation: rolled-up roadmap progress only (see
	// ai_factory.ai_factory.roadmap.get_roadmap_progress's own docstring for
	// why it never raises) — Active roadmap, current phase, next/current
	// build, progress %, and completed/total builds. Purely informational;
	// never triggers execution. Refreshed on every poll, same as every other
	// dashboard card.
	renderRoadmapProgress(progress) {
		const $body = this.$wrapper.find(".af-roadmap-body");
		if (!progress) {
			$body.html(`<div class="af-empty-state">${__("Loading...")}</div>`);
			return;
		}
		if (!progress.roadmap_code) {
			const message = progress.blocked_reason || __("No active roadmap yet");
			$body.html(`<div class="af-empty-state">${frappe.utils.escape_html(message)}</div>`);
			return;
		}

		const next_build = progress.next_build;
		// Left unescaped here — every row is escaped exactly once below.
		const next_build_label = next_build
			? `${next_build.build_version} — ${next_build.build_title || ""}`
			: progress.blocked_reason || __("None remaining");

		// 15.2.1 — AI CTO Planning Engine: show the latest plan for the next
		// build, if one has been generated yet. No plan yet is a normal,
		// expected state (this build only prepares plans on demand) — shown
		// as "—", not an error.
		const plan = progress.latest_plan;
		const plan_rows = plan
			? `
				<div class="af-health-row">
					<span class="af-health-row-label">${__("Planning Status")}</span>
					${this.renderStatusBadge(plan.planning_status)}
				</div>
				<div class="af-health-row">
					<span class="af-health-row-label">${__("Approval Required")}</span>
					<span>${cint(plan.approval_required) ? __("Yes") : __("No")}</span>
				</div>
				<div class="af-health-row">
					<span class="af-health-row-label">${__("Selected Primary Agent")}</span>
					<span>${frappe.utils.escape_html(plan.primary_agent || "—")}</span>
				</div>
			`
			: `
				<div class="af-health-row">
					<span class="af-health-row-label">${__("Planning Status")}</span>
					<span>${__("No plan generated yet")}</span>
				</div>
			`;

		$body.html(`
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Active Roadmap")}</span>
				<span>${frappe.utils.escape_html(progress.roadmap_name || "—")}</span>
			</div>
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Current Phase")}</span>
				<span>${frappe.utils.escape_html(progress.active_phase || "—")}</span>
			</div>
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Next Build")}</span>
				<span>${frappe.utils.escape_html(next_build_label)}</span>
			</div>
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Completed Builds")}</span>
				<span>${cint(progress.completed_builds)}/${cint(progress.total_builds)}</span>
			</div>
			<div class="af-progress-track" style="margin-top: 6px;">
				<div class="af-progress-fill blue" style="width: ${flt(progress.progress_percent) || 0}%;"></div>
			</div>
			<div class="af-version-policy text-muted">${flt(progress.progress_percent) || 0}% ${__("complete")}</div>
			${plan_rows}
		`);
	}

	// 15.2.2 Autonomous Build Controller: rolled-up controller status only
	// (see get_build_controller_summary's own docstring for why it never
	// raises) — controller status, current roadmap build, automation mode,
	// runtime execution status, next build, approval status, last result.
	// Continue/Approve/Pause actions are shown only when they'd actually do
	// something for the current controller state, and only to System
	// Managers (server-side gate is authoritative regardless).
	renderBuildControllerSummary(summary) {
		const $body = this.$wrapper.find(".af-build-controller-body");
		const $actions = this.$wrapper.find(".af-build-controller-actions");

		if (!summary || !summary.controller_code) {
			$body.html(`<div class="af-empty-state">${__("No build controller yet")}</div>`);
			$actions.hide();
			return;
		}

		const next_build = summary.next_build;
		const next_build_label = next_build ? `${next_build.build_version} — ${next_build.build_title || ""}` : __("None remaining");
		const last_result = summary.failure_reason || summary.result_summary;

		$body.html(`
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Controller Status")}</span>
				${this.renderStatusBadge(summary.controller_status)}
			</div>
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Current Roadmap Build")}</span>
				<span>${frappe.utils.escape_html(`${summary.build_version || "—"} ${summary.build_title || ""}`.trim())}</span>
			</div>
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Automation Mode")}</span>
				<span>${frappe.utils.escape_html(summary.automation_mode || "—")}</span>
			</div>
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Runtime Execution Status")}</span>
				<span>${frappe.utils.escape_html(summary.runtime_status || "—")}</span>
			</div>
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Next Build")}</span>
				<span>${frappe.utils.escape_html(next_build_label)}</span>
			</div>
			<div class="af-health-row">
				<span class="af-health-row-label">${__("Approval Status")}</span>
				<span>${frappe.utils.escape_html(summary.approval_status || "—")}</span>
			</div>
			${
				cint(summary.workspace_update_required)
					? `<div class="af-health-row">
						<span class="af-health-row-label">${__("Workspace Sync")}</span>
						${this.renderStatusBadge(summary.workspace_sync_status || "Not Required")}
					</div>`
					: ""
			}
			${
				last_result
					? `<div class="af-command-message" style="margin-top: 8px;">${frappe.utils.escape_html(last_result)}</div>`
					: ""
			}
		`);

		if (!frappe.user.has_role("System Manager")) {
			$actions.hide();
			return;
		}

		const can_continue = summary.controller_status === "Completed" && summary.automation_mode === "Autonomous";
		const can_approve = summary.approval_status === "Pending";
		const can_pause = summary.controller_status === "Running";

		this.$wrapper.find(".btn-continue-next-build").toggle(can_continue);
		this.$wrapper.find(".btn-approve-controller").toggle(can_approve);
		this.$wrapper.find(".btn-pause-controller").toggle(can_pause);
		$actions.toggle(can_continue || can_approve || can_pause);
		// controller_code doubles as the docname (autoname: field:controller_code).
		this._latest_build_controller_name = summary.controller_code || this._latest_build_controller_name;
	}

	// 15.3.4 — Project Health Summary. Rolled-up per-project health only (see
	// ai_factory.ai_factory.project_health.get_project_health_summary) —
	// last execution result, open issues count, staleness — never a raw
	// per-execution listing. Nothing interactive, no new Dashboard layout.
	renderProjectHealth(projects) {
		const $body = this.$wrapper.find(".af-project-health-body");

		if (!projects || !projects.length) {
			$body.html(`<div class="af-empty-state">${__("No registered projects yet")}</div>`);
			return;
		}

		const rows = projects
			.map(
				(p) => `
					<tr>
						<td>${frappe.utils.escape_html(p.app_name || "—")}</td>
						<td>${frappe.utils.escape_html(p.project_status || "—")}</td>
						<td>${this.renderStatusBadge(p.health_status)}</td>
						<td>${p.last_execution_status ? this.renderStatusBadge(p.last_execution_status) : "—"}</td>
						<td>${p.last_execution_at ? frappe.datetime.str_to_user(p.last_execution_at) : "—"}</td>
						<td>${frappe.utils.escape_html(String(p.open_issues ?? 0))}</td>
						<td>${p.is_stale ? __("Yes") : __("No")}</td>
					</tr>
				`
			)
			.join("");

		$body.html(`
			<table class="af-table">
				<thead>
					<tr>
						<th>${__("Project")}</th>
						<th>${__("Status")}</th>
						<th>${__("Health")}</th>
						<th>${__("Last Execution")}</th>
						<th>${__("Last Execution At")}</th>
						<th>${__("Open Issues")}</th>
						<th>${__("Stale")}</th>
					</tr>
				</thead>
				<tbody>${rows}</tbody>
			</table>
		`);
	}

	// 15.5.7 — Workspace Live Reconciliation and Certification: re-verifies
	// every Phase 2.5 Build Controller's recorded workspace_validation_status
	// against the Workspace's actual, live contents right now (see
	// workspace_sync.reconcile_phase_2_5_build_controllers's own docstring)
	// — read-only, reports discrepancies, never corrects them and never
	// changes a Build Controller record itself. Purely informational.
	renderWorkspaceReconciliation(summary) {
		const $body = this.$wrapper.find(".af-workspace-reconciliation-body");
		const $badge = this.$wrapper.find(".af-workspace-reconciliation-badge");

		if (!summary || !summary.rows || !summary.rows.length) {
			$body.html(`<div class="af-empty-state">${__("No Phase 2.5 Build Controllers yet")}</div>`);
			$badge.attr("class", "af-badge af-badge-gray af-workspace-reconciliation-badge").text(__("No Data"));
			return;
		}

		const discrepancy_count = cint(summary.discrepancy_count);
		$badge
			.attr("class", `af-badge af-badge-${discrepancy_count ? "red" : "green"} af-workspace-reconciliation-badge`)
			.text(discrepancy_count ? __("{0} Discrepancy(ies)", [discrepancy_count]) : __("All Reconciled"));

		const rows = summary.rows
			.map(
				(row) => `
					<tr>
						<td>${frappe.utils.escape_html(`${row.build_version || "—"} ${row.build_title || ""}`.trim())}</td>
						<td>${frappe.utils.escape_html(row.controller_code || "—")}</td>
						<td>${this.renderStatusBadge(row.stored_workspace_validation_status || "Not Required")}</td>
						<td>${row.live_workspace_validation_status ? this.renderStatusBadge(row.live_workspace_validation_status) : "—"}</td>
						<td>${
							!row.workspace_update_required
								? "—"
								: row.discrepancy
									? `<span class="af-badge af-badge-red">${__("Discrepancy")}</span>`
									: `<span class="af-badge af-badge-green">${__("Match")}</span>`
						}</td>
					</tr>
				`
			)
			.join("");

		$body.html(`
			<table class="af-table">
				<thead>
					<tr>
						<th>${__("Build")}</th>
						<th>${__("Controller")}</th>
						<th>${__("Stored Status")}</th>
						<th>${__("Live Status")}</th>
						<th>${__("Reconciliation")}</th>
					</tr>
				</thead>
				<tbody>${rows}</tbody>
			</table>
		`);
	}

	render_claude_disabled_banner(settings) {
		const $banner = this.$wrapper.find(".ai-claude-disabled-banner");
		if (settings && !cint(settings.enable_claude_execution)) {
			$banner.show();
		} else {
			$banner.hide();
		}
	}

	render_manual_review_banner(command) {
		const $banner = this.$wrapper.find(".ai-manual-review-banner");
		const $checklist = this.$wrapper.find(".af-checklist-card");
		const finished = command && ["Completed", "Completed With Warnings", "Failed"].includes(command.status);
		const needs_review = command && cint(command.requires_manual_review) && finished;

		if (needs_review && command.status === "Completed") {
			$banner
				.attr("class", "af-banner-success ai-manual-review-banner")
				.html(`${__("Ready for frontend manual testing")} — ${__("verify the change using the checklist below.")}`)
				.show();
			$checklist.addClass("af-highlight");
		} else if (needs_review && command.status === "Completed With Warnings") {
			$banner
				.attr("class", "af-banner-warning ai-manual-review-banner")
				.html(
					`${__("Completed with warnings")} — ${__(
						"Workspace Validation failed but did not block build completion. Verify the change using the checklist below."
					)}`
				)
				.show();
			$checklist.addClass("af-highlight");
		} else if (needs_review) {
			$banner
				.attr("class", "ai-manual-review-banner")
				.html(__("Manual review required — this execution has not been verified by a human yet."))
				.show();
			$checklist.removeClass("af-highlight");
		} else {
			$banner.hide();
			$checklist.removeClass("af-highlight");
		}
	}

	render_cto_plan(command) {
		const $body = this.$wrapper.find(".ai-cto-plan-body");
		$body.text((command && command.ai_cto_plan) || __("No AI CTO plan generated yet"));
	}

	render_execution_summary_rows(command) {
		const $body = this.$wrapper.find(".af-summary-rows");
		const rows = [
			{ label: __("Files Changed"), value: command && command.files_changed },
			{ label: __("Git Diff Summary"), value: command && command.git_diff_summary },
			{ label: __("Test Result"), value: command && command.test_result },
			{ label: __("Build Result"), value: command && command.build_result },
			{ label: __("Migration Result"), value: command && command.migrate_result },
			{ label: __("Final Result"), value: command && command.final_result },
			{
				label: __("Manual Review Required"),
				value: command ? (cint(command.requires_manual_review) ? __("Yes") : __("No")) : "",
			},
		];

		$body.html(
			rows
				.map(
					(r) => `
				<details class="af-summary-row">
					<summary>${r.label}</summary>
					<pre class="af-mono-block">${frappe.utils.escape_html(r.value || __("(not available yet)"))}</pre>
				</details>
			`
				)
				.join("")
		);
	}
};
