frappe.provide("ai_factory");

// 15.0.16: display-only pipeline simplification — the real AI Execution Step
// records underneath (AI CTO Agent, Preflight Check, Claude Code Agent, File
// Change Capture, Test Runner, Build Runner, Migration Runner, Final Result)
// are unchanged; this just groups them into the cards the dashboard shows.
// Each stage's `steps` lists the real step_name(s) it represents, in
// priority order for ai_factory_pick_representative_step(). No "CEO" card —
// the CEO is the one issuing the command, not a pipeline stage, so the
// pipeline starts at AI CTO Agent.
const AI_FACTORY_PIPELINE_DISPLAY_STAGES = [
	{ key: "AI CTO Agent", label: "AI CTO Agent", icon: "organization", steps: ["AI CTO Agent"] },
	{ key: "Claude Code Agent", label: "Claude Code Agent", icon: "tool", steps: ["Preflight Check", "Claude Code Agent"] },
	{ key: "Review & Test Agent", label: "Review & Test Agent", icon: "quality-3", steps: ["File Change Capture", "Test Runner"] },
	{ key: "Deployment Agent", label: "Deployment Agent", icon: "setting-gear", steps: ["Build Runner", "Migration Runner"] },
	{ key: "Final Result", label: "Final Result", icon: "solid-success", steps: ["Final Result"] },
];

// Picks the step that best represents a display stage grouping several real
// steps: a Failed step always wins (surface the problem), then a Running/live
// one, then — once every step in the group is Completed/Skipped — the last
// one (the group's own final outcome), otherwise the first (nothing started).
function ai_factory_pick_representative_step(by_name, step_names) {
	const group = (step_names || []).map((n) => by_name[n]).filter(Boolean);
	if (!group.length) return null;

	const failed = group.find((s) => s.status === "Failed");
	if (failed) return failed;

	const running = group.find((s) => s.status === "Running" || cint(s.is_live));
	if (running) return running;

	const all_done = group.every((s) => s.status === "Completed" || s.status === "Skipped");
	if (all_done) return group[group.length - 1];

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
	const running_steps = stages.filter((s) => s && (s.status === "Running" || cint(s.is_live))).length;
	const progress_sum = stages.reduce((sum, s) => sum + cint(s && s.progress), 0);

	return {
		total_steps,
		completed_steps,
		failed_steps,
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
};

const AI_FACTORY_LOG_TABS = [
	{ key: "all", label: "All Logs" },
	{ key: "Claude Code Agent", label: "Claude Code" },
	{ key: "Test Runner", label: "Tests" },
	{ key: "Build Runner", label: "Build" },
	{ key: "Migration Runner", label: "Migration" },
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

ai_factory.Dashboard = class Dashboard {
	constructor(page) {
		this.page = page;
		this.auto_refresh = true;
		this.ai_command = null;
		this.active_log_tab = "all";
		this.recent_commands_extra = {};
		this.make();
		this.bind_realtime();
		this.start_polling();
		this.load_version_info();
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
							<div class="af-card-title">${__("Error Summary")}</div>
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
		this.$wrapper.on("click", ".btn-run-smoke-test", () => this.run_smoke_test());
		this.$wrapper.on("click", ".btn-generate-audit", () => this.generate_audit_report());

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
		this.renderCurrentCommand(data.command, data.steps || []);
		this.render_claude_disabled_banner(data.settings || {});
		this.render_manual_review_banner(data.command);
		this.render_cto_plan(data.command);
		this.renderPipeline(data.steps || []);
		this.renderLiveLogs(data);
		this.render_execution_summary_rows(data.command);
		this.renderProgressSummary(ai_factory_compute_stage_summary(data.steps || []));
		this.renderRecentExecutions(data.recent_commands || []);
		this.render_persisted_audit_report(data.command);

		if (data.validation_items !== undefined) {
			this.renderValidationChecklist(data.validation_items, data.command);
		}
		if (data.runtime_health !== undefined) {
			this.renderRuntimeHealth(data.runtime_health);
		}
		if (data.error_summary !== undefined) {
			this.render_error_summary(data.error_summary);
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
		const color = { Running: "blue", Completed: "green", Failed: "red" }[status] || "gray";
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

	renderCurrentCommand(command, steps) {
		const $body = this.$wrapper.find(".af-command-body");

		if (!command) {
			$body.html(`<div class="af-empty-state">${__("Select or create an AI Command to start monitoring execution.")}</div>`);
			return;
		}

		const live_step = (steps || []).find((s) => cint(s.is_live)) || (steps || []).find((s) => s.status === "Running");
		const current_agent = live_step ? ai_factory_display_stage_for_step(live_step.step_name) : "—";
		const is_running = cint(command.is_running);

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

			const state_class =
				status === "Running" || is_live
					? "is-running"
					: status === "Completed"
					? "is-completed"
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

			return `
				${connector}
				<div class="af-pipeline-step ${state_class}">
					<div class="af-pipeline-step-head">
						<span class="af-pipeline-step-num">${idx + 1}</span>
						<span class="af-pipeline-step-icon af-icon">${frappe.utils.icon(stage.icon || "tool", "sm")}</span>
						<span class="af-pipeline-step-title">${frappe.utils.escape_html(stage.label)}</span>
						${is_live ? `<span class="af-live-dot" title="${__("Live")}"></span>` : ""}
					</div>
					<div class="af-pipeline-step-badge">${this.renderStatusBadge(status)}</div>
					${this.renderProgressBar(progress, status)}
					<div class="af-pipeline-step-footer">
						<span>${progress}%</span>
						<span>${duration}${has_error ? ` · <span style="color: var(--af-danger);">${__("Error")}</span>` : ""}</span>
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

	// ---------------------------------------------------------------------
	// Remaining supporting renderers (banners, plan, audit, templates, etc.)
	// ---------------------------------------------------------------------

	render_error_summary(error_summary) {
		const $card = this.$wrapper.find(".af-error-summary-card");
		const $body = this.$wrapper.find(".af-error-summary-body");

		if (!error_summary) {
			$card.hide();
			return;
		}

		$card.show();
		$body.html(`
			<div class="af-error-row"><strong>${__("Failed Step")}:</strong> ${frappe.utils.escape_html(error_summary.failed_step || "")}</div>
			<div class="af-error-row"><strong>${__("Cause")}:</strong> ${frappe.utils.escape_html(error_summary.cause || "")}</div>
			<div class="af-error-row"><strong>${__("Suggested Fix")}:</strong> ${frappe.utils.escape_html(error_summary.suggested_fix || "")}</div>
			<div class="af-error-row"><strong>${__("Retry Available")}:</strong> ${error_summary.retry_allowed ? __("Yes") : __("No")}</div>
			${error_summary.retry_count ? `<div class="af-error-row"><strong>${__("Retry Count")}:</strong> ${error_summary.retry_count}</div>` : ""}
		`);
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
		const finished = command && ["Completed", "Failed"].includes(command.status);
		const needs_review = command && cint(command.requires_manual_review) && finished;

		if (needs_review && command.status === "Completed") {
			$banner
				.attr("class", "af-banner-success ai-manual-review-banner")
				.html(`${__("Ready for frontend manual testing")} — ${__("verify the change using the checklist below.")}`)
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
