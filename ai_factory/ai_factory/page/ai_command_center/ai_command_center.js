frappe.provide("ai_factory");

const AI_FACTORY_EXECUTION_MODES = ["Planning Only", "Development", "Review Only", "Full Pipeline"];
// 15.0.17: Full Pipeline is now the default — it runs the complete pipeline
// (including Deployment Agent) for real, so it's no longer a "preview" mode.
const AI_FACTORY_DEFAULT_EXECUTION_MODE = "Full Pipeline";

// 15.2.0 Roadmap Runner foundation: Automation Mode is passed through
// "Run Next Roadmap Build" into the Build Controller/CTO Plan it creates —
// Semi-Autonomous forces an approval gate (Waiting Approval) before that
// controller's first run, Autonomous may chain on its own. The freehand CEO
// Command form above still defaults to (and normally stays) Manual.
const AI_FACTORY_AUTOMATION_MODES = ["Manual", "Semi-Autonomous", "Autonomous"];
const AI_FACTORY_DEFAULT_AUTOMATION_MODE = "Manual";
// 15.3.4 — Preserve Automation Mode: a plain <select> forgets its value on
// every full page reload, re-rendering with AI_FACTORY_DEFAULT_AUTOMATION_MODE
// selected regardless of what the user last picked — which is exactly how a
// "Semi-Autonomous" click could turn into a "Manual" request without anyone
// changing anything. Persisted client-side only; the server never trusts
// this — every call below still sends automation_mode explicitly.
const AI_FACTORY_AUTOMATION_MODE_STORAGE_KEY = "ai_factory_automation_mode";

// Sentinel value for the Project App selector's "+ Create New App" option —
// never a real app name, so it can't collide with anything in available_apps.
const AI_FACTORY_CREATE_NEW_APP = "__create_new_app__";
// Same rule the server enforces in ai_factory.ai_factory.runtime.validate_project_app_name.
const AI_FACTORY_APP_NAME_PATTERN = /^[a-z][a-z0-9_]*$/;

frappe.pages["ai-command-center"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: "AI Command Center",
		single_column: true,
	});

	wrapper.ai_command_center = new ai_factory.CommandCenter(page);
};

frappe.pages["ai-command-center"].on_page_show = function (wrapper) {
	if (wrapper.ai_command_center) {
		wrapper.ai_command_center.load_recent_commands();
		wrapper.ai_command_center.check_running_executions();
	}
};

ai_factory.CommandCenter = class CommandCenter {
	constructor(page) {
		this.page = page;
		this.available_apps = [];
		this.last_created_command = null;
		this.init();
	}

	async init() {
		await this.load_available_apps();
		this.make();
		this.load_recent_commands();
		this.check_running_executions();
		this.load_roadmap_summary();
		this.load_build_controller_status();
	}

	async load_available_apps() {
		try {
			const r = await frappe.call({ method: "ai_factory.api.get_available_apps" });
			this.available_apps = r.message || [];
		} catch (e) {
			console.error(e);
			this.available_apps = [];
		}
	}

	make() {
		const appOptions = this.available_apps
			.map((app) => `<option value="${frappe.utils.escape_html(app.value)}">${frappe.utils.escape_html(app.label)}</option>`)
			.join("");

		const inner_html = `
			<div class="ai-command-center-content">
				<div class="ai-running-execution-banner" style="display: none;"></div>

				<div class="command-header">
					<div>
						<h2>${__("CEO Command Center")}</h2>
						<p>${__("Submit business or technical requirements to the AI Software Factory Runtime.")}</p>
					</div>
					<div class="status-pill">
						<span class="status-dot"></span>${__("Runtime Ready")}
					</div>
				</div>

				<div class="command-grid">
					<section class="command-card command-card-large">
						<div class="card-title"><i class="fa fa-terminal"></i>${__("New CEO Command")}</div>

						<div class="form-group">
							<label>${__("Project App")}</label>
							<select id="project-app" class="form-control">
								<option value="">${__("Select App")}</option>
								${appOptions}
								<option value="${AI_FACTORY_CREATE_NEW_APP}">${__("+ Create New App")}</option>
							</select>
						</div>

						<div class="form-group" id="new-app-name-group" style="display: none;">
							<label>${__("New App Name")}</label>
							<input
								type="text"
								id="new-app-name"
								class="form-control"
								placeholder="${__("my_custom_app")}"
							/>
							<div class="text-muted" style="font-size: 12px; margin-top: 4px;">
								${__("Lowercase snake_case only — start with a letter, then letters, numbers, and underscores.")}
							</div>
						</div>

						<div class="form-group">
							<label>${__("Execution Mode")}</label>
							<select id="execution-mode" class="form-control">
								${AI_FACTORY_EXECUTION_MODES.map(
									(mode) =>
										`<option value="${mode}" ${mode === AI_FACTORY_DEFAULT_EXECUTION_MODE ? "selected" : ""}>${__(mode)}</option>`
								).join("")}
							</select>
						</div>

						<div class="form-group">
							<label>${__("Automation Mode")}</label>
							<select id="automation-mode" class="form-control">
								${AI_FACTORY_AUTOMATION_MODES.map(
									(mode) =>
										`<option value="${mode}" ${mode === this.get_persisted_automation_mode() ? "selected" : ""}>${__(mode)}</option>`
								).join("")}
							</select>
							<div class="ai-automation-mode-note text-muted" style="font-size: 12px; margin-top: 4px; display: none;">
								${__("Automation Mode is prepared. Automatic roadmap execution will activate in upcoming builds.")}
							</div>
						</div>

						<div class="form-group">
							<label>${__("CEO Command")}</label>
							<textarea
								id="ceo-command"
								class="form-control command-textarea"
								rows="8"
								placeholder="${__("Example: Add customer aging report with chart and filters in ai_assistant app...")}"
							></textarea>
							<div class="ai-execution-mode-warning text-muted">
								${__("Real development requires enable_real_development in AI Factory Settings.")}
							</div>
						</div>

						<div class="command-actions">
							<button class="btn btn-primary" id="submit-command">
								<i class="fa fa-play"></i>${__("Execute Command")}
							</button>
							<button class="btn btn-default" id="clear-command">
								<i class="fa fa-eraser"></i>${__("Clear")}
							</button>
						</div>

						<div class="ai-command-created-banner" style="display: none;"></div>
					</section>

					<section class="command-card">
						<div class="card-title"><i class="fa fa-clock-o"></i>${__("Recent AI Commands")}</div>
						<div id="recent-commands" class="recent-command-list">
							<div class="empty-state">${__("Loading recent commands...")}</div>
						</div>
					</section>

					<section class="command-card">
						<div class="card-title"><i class="fa fa-road"></i>${__("Development Roadmap")}</div>
						<div id="roadmap-summary" class="roadmap-summary">
							<div class="empty-state">${__("Loading roadmap...")}</div>
						</div>
						${
							frappe.user.has_role("System Manager")
								? `<div style="margin-top: 10px;">
									<button class="btn btn-default btn-xs" id="preview-cto-plan">
										${__("Preview AI CTO Plan")}
									</button>
									<button class="btn btn-primary btn-xs" id="run-next-roadmap-build">
										${__("Run Next Roadmap Build")}
									</button>
								</div>
								<div id="build-controller-status" style="margin-top: 10px;"></div>`
								: ""
						}
					</section>
				</div>
			</div>
		`;

		this.page.main.html(ai_factory.create_ai_factory_shell("command-center", inner_html));

		this.$shell = this.page.main.find(".ai-factory-shell");
		this.$wrapper = this.page.main.find(".ai-command-center-content");

		ai_factory.bind_ai_factory_sidebar(this.$shell, {
			on_new_command: () => this.$wrapper.find("#ceo-command").focus(),
			on_recent_commands: () => this.load_recent_commands(),
		});
		this.bind_events();
	}

	bind_events() {
		this.$wrapper.find("#clear-command").on("click", () => this.$wrapper.find("#ceo-command").val(""));
		this.$wrapper.find("#submit-command").on("click", () => this.execute_command());
		this.$wrapper.find("#project-app").on("change", (e) => this.toggle_new_app_field($(e.currentTarget).val()));
		this.$wrapper.find("#automation-mode").on("change", (e) => {
			const mode = $(e.currentTarget).val();
			this.toggle_automation_mode_note(mode);
			this.persist_automation_mode(mode);
		});
		this.$wrapper.on("click", "#preview-cto-plan", () => this.preview_cto_plan());
		this.$wrapper.on("click", "#run-next-roadmap-build", () => this.run_next_roadmap_build());
		this.$wrapper.on("click", ".btn-approve-controller", (e) => this.approve_build_controller($(e.currentTarget).attr("data-controller")));
		this.$wrapper.on("click", ".btn-approve-and-run-controller", (e) =>
			this.approve_and_run_build_controller($(e.currentTarget).attr("data-controller"))
		);
		this.$wrapper.on("click", ".btn-reject-controller", (e) => this.reject_build_controller($(e.currentTarget).attr("data-controller")));

		this.$wrapper.on("click", ".btn-start-execution", () => this.start_execution());
		this.$wrapper.on("click", ".btn-open-dashboard", () => {
			if (this.last_created_command) frappe.set_route("ai-factory-dashboard", this.last_created_command);
		});
		this.$wrapper.on("click", ".ai-command-row", (e) => {
			const command = $(e.currentTarget).attr("data-command");
			if (command) frappe.set_route("ai-factory-dashboard", command);
		});
	}

	// Shows the "New App Name" field only when "+ Create New App" is picked —
	// every other Project App selection keeps the existing, unchanged layout.
	toggle_new_app_field(project_app) {
		const is_new = project_app === AI_FACTORY_CREATE_NEW_APP;
		this.$wrapper.find("#new-app-name-group").css("display", is_new ? "" : "none");
		if (!is_new) this.$wrapper.find("#new-app-name").val("");
	}

	// This selector is shared by the freehand CEO Command form above (where
	// Automation Mode is just stored, not acted on) and "Run Next Roadmap
	// Build" below (where, as of 15.3.4, Semi-Autonomous forces a CEO
	// approval gate and Autonomous may chain builds on its own) — the note
	// only shows for the non-Manual case, common to both.
	toggle_automation_mode_note(automation_mode) {
		const is_prepared_only = automation_mode !== AI_FACTORY_DEFAULT_AUTOMATION_MODE;
		this.$wrapper.find(".ai-automation-mode-note").css("display", is_prepared_only ? "" : "none");
	}

	// 15.3.4 — Preserve Automation Mode: read the last-persisted selection
	// (falling back to the default for a first-ever visit or an unrecognized
	// stored value), used only to decide which <option> is initially
	// selected when the page (re)builds its DOM.
	get_persisted_automation_mode() {
		try {
			const stored = window.localStorage.getItem(AI_FACTORY_AUTOMATION_MODE_STORAGE_KEY);
			return AI_FACTORY_AUTOMATION_MODES.includes(stored) ? stored : AI_FACTORY_DEFAULT_AUTOMATION_MODE;
		} catch (e) {
			return AI_FACTORY_DEFAULT_AUTOMATION_MODE;
		}
	}

	persist_automation_mode(automation_mode) {
		try {
			window.localStorage.setItem(AI_FACTORY_AUTOMATION_MODE_STORAGE_KEY, automation_mode);
		} catch (e) {
			// localStorage unavailable (private browsing, quota, etc.) — the
			// selection still works for this page load, it just won't survive
			// a refresh. Never blocks the user over this.
		}
	}

	// The one place that reads the live DOM value for an action that's about
	// to actually request/run something (as opposed to get_persisted_automation_mode,
	// which only seeds the initial <option selected> on render) — preview and
	// run both go through this so they always agree with what's on screen.
	get_selected_automation_mode() {
		return this.$wrapper.find("#automation-mode").val() || AI_FACTORY_DEFAULT_AUTOMATION_MODE;
	}

	// Resolves the Project App selector to the app name that should actually
	// be sent to the server: the picked existing app, or (when "+ Create New
	// App" is selected) the typed New App Name, validated client-side first
	// for immediate feedback. The server re-validates the same rule
	// regardless (ai_factory.ai_factory.runtime.validate_project_app_name) —
	// this is a friendlier first pass, not the only line of defense.
	// Returns the resolved app name, or null (after showing a message) if
	// nothing usable was entered.
	resolve_project_app() {
		const selected = this.$wrapper.find("#project-app").val();

		if (selected !== AI_FACTORY_CREATE_NEW_APP) {
			return selected || null;
		}

		const new_app_name = (this.$wrapper.find("#new-app-name").val() || "").trim();
		if (!new_app_name) {
			frappe.msgprint(__("New App Name is required."));
			return null;
		}
		if (!AI_FACTORY_APP_NAME_PATTERN.test(new_app_name)) {
			frappe.msgprint(
				__(
					"New App Name must be lowercase snake_case: start with a letter, and use only lowercase letters, numbers, and underscores (e.g. my_custom_app)."
				)
			);
			return null;
		}
		return new_app_name;
	}

	check_running_executions() {
		// on_page_show fires right after on_page_load — including on the very
		// first load, before the async init()/make() above has had a chance to
		// build the DOM. Skip rather than throw on this.$wrapper.find(...);
		// init() already calls this itself once make() finishes.
		if (!this.$wrapper) return;
		frappe.call({
			method: "ai_factory.ai_factory.runtime.get_active_executions",
			callback: (r) => {
				const running = (r.message || []).filter((c) => c.name !== this.last_created_command);
				this.render_running_banner(running);
			},
		});
	}

	render_running_banner(running) {
		const $banner = this.$wrapper.find(".ai-running-execution-banner");
		if (!running.length) {
			$banner.hide();
			return;
		}
		$banner
			.html(
				running
					.map((c) =>
						__("{0} is currently running ({1}).", [
							`<strong>${frappe.utils.escape_html(c.command_title || c.name)}</strong>`,
							frappe.utils.escape_html(c.status || ""),
						])
					)
					.join("<br>")
			)
			.show();
	}

	execute_command() {
		const selected_app = this.$wrapper.find("#project-app").val();
		const is_new_app = selected_app === AI_FACTORY_CREATE_NEW_APP;
		const execution_mode = this.$wrapper.find("#execution-mode").val() || AI_FACTORY_DEFAULT_EXECUTION_MODE;
		const automation_mode = this.$wrapper.find("#automation-mode").val() || AI_FACTORY_DEFAULT_AUTOMATION_MODE;
		const command_message = this.$wrapper.find("#ceo-command").val().trim();

		if (!selected_app) {
			frappe.msgprint(__("Please select a Project App."));
			return;
		}

		const project_app = this.resolve_project_app();
		if (!project_app) return; // resolve_project_app already showed why

		if (!command_message) {
			frappe.msgprint(__("Please enter a CEO Command."));
			return;
		}

		frappe.call({
			method: "ai_factory.api.create_ai_command",
			args: { command_message, project_app, execution_mode, automation_mode },
			freeze: true,
			freeze_message: is_new_app ? __("Creating new app and AI Command...") : __("Creating AI Command..."),
			callback: (r) => {
				if (r.message && r.message.ai_command) {
					this.last_created_command = r.message.ai_command;
					frappe.show_alert({ message: __("AI Command {0} created", [r.message.ai_command]), indicator: "green" });
					this.$wrapper.find("#ceo-command").val("");
					this.$wrapper.find("#new-app-name").val("");
					this.toggle_new_app_field(this.$wrapper.find("#project-app").val());
					this.render_created_banner(r.message.ai_command);
					this.load_recent_commands();
				}
			},
			error: (r) => ai_factory.handle_call_error(r),
		});
	}

	render_created_banner(ai_command) {
		this.$wrapper
			.find(".ai-command-created-banner")
			.html(
				`
			<div class="ai-command-created-inner">
				<span>${__("{0} is ready. Start execution to run the AI CTO → Claude Code → Test pipeline.", [
					`<strong>${frappe.utils.escape_html(ai_command)}</strong>`,
				])}</span>
				<div class="ai-command-created-actions">
					<button class="btn btn-primary btn-xs btn-start-execution">${__("Start Execution")}</button>
					<button class="btn btn-default btn-xs btn-open-dashboard">${__("Open Live Dashboard")}</button>
				</div>
			</div>
			<div class="ai-command-created-warning text-muted">
				${__("After execution completes, use the Frontend Validation Checklist on the dashboard before accepting changes.")}
			</div>
		`
			)
			.show();
	}

	start_execution() {
		if (!this.last_created_command) return;

		frappe.call({
			method: "ai_factory.ai_factory.runtime.start_development_execution",
			args: { ai_command: this.last_created_command },
			freeze: true,
			freeze_message: __("Starting execution..."),
			callback: (r) => {
				if (r.message) {
					frappe.show_alert({ message: __("Execution started"), indicator: "blue" });
					frappe.set_route("ai-factory-dashboard", this.last_created_command);
				}
			},
			error: (r) => ai_factory.handle_call_error(r),
		});
	}

	load_recent_commands() {
		// Same first-load race as check_running_executions() above.
		if (!this.$wrapper) return;
		frappe.call({
			method: "ai_factory.api.get_dashboard_data",
			callback: (r) => {
				const commands = ((r.message && r.message.recent_commands) || []).slice(0, 5);
				this.render_recent_commands(commands);
			},
		});
	}

	render_recent_commands(commands) {
		const $list = this.$wrapper.find("#recent-commands");

		if (!commands.length) {
			$list.html(`<div class="empty-state">${__("No AI Commands yet")}</div>`);
			return;
		}

		const status_colors = {
			Draft: "gray",
			Planning: "blue",
			"Running Claude Code": "orange",
			Testing: "blue",
			Completed: "green",
			// 15.4.7 — Enforce Workspace Validation disabled: non-blocking
			// Workspace Validation failure completes the build with a warning.
			"Completed With Warnings": "orange",
			Failed: "red",
		};

		$list.html(
			commands
				.map((c) => {
					const color = status_colors[c.status] || "gray";
					return `
					<div class="recent-command-item ai-command-row" data-command="${frappe.utils.escape_html(c.name)}">
						<div class="recent-command-top">
							<span class="recent-project">${frappe.utils.escape_html(c.project_app || "")}</span>
							<span class="recent-status recent-status-${color}">${frappe.utils.escape_html(c.status || "")}</span>
						</div>
						<div class="recent-command-text">${frappe.utils.escape_html(c.command_title || c.name)}</div>
						<div class="recent-command-date">${frappe.datetime.str_to_user(c.creation)}</div>
					</div>
				`;
				})
				.join("")
		);
	}

	// 15.2.0 Roadmap Runner foundation: a minimal, read-only summary next to
	// the Command Center — Active Roadmap, Next Build, Automation Mode.
	// Never triggers execution; purely informational.
	load_roadmap_summary() {
		if (!this.$wrapper) return;
		frappe.call({
			method: "ai_factory.ai_factory.roadmap.get_roadmap_progress",
			callback: (r) => this.render_roadmap_summary(r.message || {}),
		});
	}

	render_roadmap_summary(progress) {
		const $body = this.$wrapper.find("#roadmap-summary");

		if (!progress || !progress.roadmap_code) {
			const message = (progress && progress.blocked_reason) || __("No active roadmap yet");
			$body.html(`<div class="empty-state">${frappe.utils.escape_html(message)}</div>`);
			return;
		}

		const next_build = progress.next_build;
		// Left unescaped here — every row's value is escaped exactly once,
		// uniformly, in the rows.map() below.
		const next_build_label = next_build
			? `${next_build.build_version} — ${next_build.build_title || ""}`
			: progress.blocked_reason || __("None remaining");

		const rows = [
			{ label: __("Active Roadmap"), value: progress.roadmap_name },
			{ label: __("Current Version"), value: progress.current_version },
			{ label: __("Progress"), value: `${progress.completed_builds || 0}/${progress.total_builds || 0} builds (${progress.progress_percent || 0}%)` },
			{ label: __("Next Build"), value: next_build_label },
			{ label: __("Automation Mode"), value: progress.automation_mode },
		];

		$body.html(
			`<div class="af-meta-grid">` +
				rows
					.map(
						(row) => `
					<div class="af-meta-item">
						<div class="af-meta-item-label">${row.label}</div>
						<div class="af-meta-item-value">${frappe.utils.escape_html(row.value || "—")}</div>
					</div>
				`
					)
					.join("") +
				`</div>`
		);
	}

	// 15.2.1 AI CTO Planning Engine: uses the active roadmap to preview (or
	// idempotently generate, if none exists yet) the CTO Plan for the next
	// eligible build. Never executes Claude Code and never starts runtime
	// execution — purely a read/preview action. System Manager only,
	// enforced server-side regardless of this button's client-side gate.
	//
	// 15.3.4: passes the currently-selected Automation Mode through to the
	// plan it previews/generates — previously this always previewed with
	// automation_mode unset (falling back to the roadmap's default), which
	// could silently create a CTO Plan in a different mode than the one the
	// CEO is about to request via "Run Next Roadmap Build" right below it.
	preview_cto_plan() {
		const automation_mode = this.get_selected_automation_mode();
		frappe.call({
			method: "ai_factory.ai_factory.cto_planning.preview_next_cto_plan",
			args: { automation_mode },
			freeze: true,
			freeze_message: __("Preparing AI CTO plan preview..."),
			callback: (r) => {
				if (r.message) this.render_cto_plan_dialog(r.message);
			},
			error: (r) => ai_factory.handle_call_error(r),
		});
	}

	// 15.2.2 Autonomous Build Controller: uses the active roadmap and the
	// Automation Mode already selected above. Creates/reuses a CTO plan and
	// Build Controller, then starts execution through the existing runtime
	// pipeline if it's Ready — or reports why it's Waiting Approval/Blocked
	// instead. System Manager only, enforced server-side. Does not force
	// every command through the roadmap — the CEO Command form above is
	// completely unaffected by this button.
	//
	// 15.3.4 — Preserve Automation Mode: the requested mode is shown in the
	// confirmation prompt (so the CEO sees exactly what's about to be sent
	// before it's sent) and is compared against what the server actually
	// stored on success. ai_factory.ai_factory.build_controller.
	// create_build_controller_for_plan now refuses (with a clear error) to
	// silently reuse an existing controller in a different mode, so this
	// mismatch should never actually fire — the check here is a client-side
	// backstop, not the enforcement point.
	run_next_roadmap_build() {
		const automation_mode = this.get_selected_automation_mode();

		frappe.confirm(
			__("Run the next roadmap build in {0} mode? This starts a real execution through the AI Factory runtime pipeline.", [
				automation_mode,
			]),
			() => {
				frappe.call({
					method: "ai_factory.ai_factory.build_controller.run_next_roadmap_build",
					args: { automation_mode },
					freeze: true,
					freeze_message: __("Starting next roadmap build..."),
					callback: (r) => {
						const result = r.message || {};
						if (result.automation_mode && result.automation_mode !== automation_mode) {
							frappe.msgprint({
								title: __("Automation Mode Mismatch"),
								indicator: "red",
								message: __(
									"Requested {0} but Build Controller {1} is set to {2}. Review it before retrying.",
									[automation_mode, result.name || "", result.automation_mode]
								),
							});
						}
						this.load_build_controller_status();
						this.load_roadmap_summary();
					},
					error: (r) => ai_factory.handle_call_error(r),
				});
			}
		);
	}

	// 15.2.3 approval action controls: shows the current Build Controller's
	// status and, only when it's waiting for approval, the Approve / Update
	// and Run / Reject buttons. Loaded on page load (so a controller left
	// Waiting Approval from an earlier visit is still actionable) and
	// refreshed after every action and after "Run Next Roadmap Build".
	load_build_controller_status() {
		if (!this.$wrapper) return;
		frappe.call({
			method: "ai_factory.ai_factory.build_controller.get_build_controller_summary",
			callback: (r) => this.render_build_controller_status(r.message || {}),
		});
	}

	render_build_controller_status(summary) {
		const $body = this.$wrapper.find("#build-controller-status");
		if (!$body.length) return;

		if (!summary || !summary.controller_code) {
			$body.html("");
			return;
		}

		const status = summary.controller_status || "";
		const color =
			{
				Running: "blue",
				Completed: "green",
				Failed: "red",
				Blocked: "orange",
				Cancelled: "gray",
				"Waiting Approval": "orange",
				Ready: "green",
			}[status] || "gray";

		const rows = [
			{ label: __("Build Controller"), value: summary.controller_code },
			{ label: __("Controller Status"), value: summary.controller_status },
			{ label: __("Approval Required"), value: cint(summary.approval_required) ? __("Yes") : __("No") },
			{ label: __("Approval Status"), value: summary.approval_status },
			{ label: __("Automation Mode"), value: summary.automation_mode },
			{ label: __("Roadmap Build"), value: `${summary.build_version || ""} ${summary.build_title || ""}`.trim() },
		];

		const rows_html = `<div class="af-meta-grid">${rows
			.map(
				(row) => `
					<div class="af-meta-item">
						<div class="af-meta-item-label">${row.label}</div>
						<div class="af-meta-item-value">${frappe.utils.escape_html(row.value || "—")}</div>
					</div>
				`
			)
			.join("")}</div>`;

		const controller_code = frappe.utils.escape_html(summary.controller_code);
		const waiting_approval = summary.approval_status === "Pending";

		const actions_html = waiting_approval
			? `
				<div style="margin-top: 10px;">
					<button class="btn btn-default btn-xs btn-approve-controller" data-controller="${controller_code}">
						${__("Approve")}
					</button>
					<button class="btn btn-primary btn-xs btn-approve-and-run-controller" data-controller="${controller_code}">
						${__("Update and Run")}
					</button>
					<button class="btn btn-danger btn-xs btn-reject-controller" data-controller="${controller_code}">
						${__("Reject")}
					</button>
				</div>
			`
			: "";

		// 15.3.2A — Claude Code failure diagnostics: failure_reason now carries the
		// full diagnostic (return code, command executed, cwd, selected agent,
		// prompt template/preview, last 100 lines of output — see
		// ai_factory.ai_factory.runtime._format_claude_failure_report) instead of a
		// bare "Claude Code exited with code N", so it's worth its own scrollable
		// panel rather than squeezing it into the meta grid above.
		const error_panel_html =
			status === "Failed" && summary.failure_reason
				? `
					<div class="af-error-panel" style="margin-top: 10px;">
						<div class="af-meta-item-label">${__("Failure Reason")}</div>
						<div class="af-mono-block">${frappe.utils.escape_html(summary.failure_reason)}</div>
					</div>
				`
				: "";

		$body.html(`
			<span class="af-badge af-badge-${color}">${frappe.utils.escape_html(status)}</span>
			${rows_html}
			${error_panel_html}
			${actions_html}
		`);
	}

	approve_build_controller(controller_name) {
		if (!controller_name) return;
		frappe.confirm(__("Approve this Build Controller? It will not start automatically."), () => {
			frappe.call({
				method: "ai_factory.ai_factory.build_controller.approve_build_controller",
				args: { controller_name },
				freeze: true,
				callback: () => {
					frappe.show_alert({ message: __("Build Controller approved"), indicator: "green" });
					this.load_build_controller_status();
					this.load_roadmap_summary();
				},
				error: (r) => ai_factory.handle_call_error(r),
			});
		});
	}

	approve_and_run_build_controller(controller_name) {
		if (!controller_name) return;
		frappe.confirm(
			__("Approve and run this Build Controller now? This starts a real execution through the AI Factory runtime pipeline."),
			() => {
				frappe.call({
					method: "ai_factory.ai_factory.build_controller.approve_and_run_build_controller",
					args: { controller_name },
					freeze: true,
					freeze_message: __("Approving and running build controller..."),
					callback: () => {
						frappe.show_alert({ message: __("Build Controller approved and running"), indicator: "blue" });
						this.load_build_controller_status();
						this.load_roadmap_summary();
					},
					error: (r) => ai_factory.handle_call_error(r),
				});
			}
		);
	}

	reject_build_controller(controller_name) {
		if (!controller_name) return;
		frappe.prompt(
			[{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason (optional)") }],
			(values) => {
				frappe.call({
					method: "ai_factory.ai_factory.build_controller.reject_build_controller",
					args: { controller_name, reason: values.reason || "" },
					freeze: true,
					callback: () => {
						frappe.show_alert({ message: __("Build Controller rejected"), indicator: "red" });
						this.load_build_controller_status();
						this.load_roadmap_summary();
					},
					error: (r) => ai_factory.handle_call_error(r),
				});
			},
			__("Reject Build Controller"),
			__("Reject")
		);
	}

	render_cto_plan_dialog(plan) {
		const rows = [
			{ label: __("Build"), value: `${plan.build_version || ""} — ${plan.build_title || ""}` },
			{ label: __("Planning Status"), value: plan.planning_status },
			{ label: __("Primary Agent"), value: plan.primary_agent },
			{ label: __("Supporting Agents"), value: plan.supporting_agents },
			{ label: __("Approval Required"), value: cint(plan.approval_required) ? __("Yes") : __("No") },
			{ label: __("Approval Reason"), value: plan.approval_reason },
		];

		const summary_html = rows
			.map(
				(row) => `
				<div class="af-meta-item" style="margin-bottom: 8px;">
					<div class="af-meta-item-label">${row.label}</div>
					<div class="af-meta-item-value">${frappe.utils.escape_html(row.value || "—")}</div>
				</div>
			`
			)
			.join("");

		const dialog = new frappe.ui.Dialog({
			title: __("AI CTO Plan Preview — {0}", [plan.plan_code || ""]),
			size: "large",
			fields: [{ fieldname: "plan_html", fieldtype: "HTML" }],
		});
		dialog.fields_dict.plan_html.$wrapper.html(`
			<div class="ai-factory-shell">
				${summary_html}
				<hr>
				<div class="af-mono-block" style="white-space: normal;">${plan.development_plan || ""}</div>
			</div>
		`);
		dialog.show();
	}
};
