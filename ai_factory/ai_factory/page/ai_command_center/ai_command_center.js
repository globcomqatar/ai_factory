frappe.provide("ai_factory");

const AI_FACTORY_EXECUTION_MODES = ["Planning Only", "Development", "Review Only", "Full Pipeline"];
// 15.0.17: Full Pipeline is now the default — it runs the complete pipeline
// (including Deployment Agent) for real, so it's no longer a "preview" mode.
const AI_FACTORY_DEFAULT_EXECUTION_MODE = "Full Pipeline";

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
			args: { command_message, project_app, execution_mode },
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
};
