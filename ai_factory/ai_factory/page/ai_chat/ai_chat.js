frappe.provide("ai_factory");

const AI_FACTORY_CHAT_EXECUTION_MODES = ["Planning Only", "Development", "Review Only", "Full Pipeline"];
const AI_FACTORY_CHAT_DEFAULT_EXECUTION_MODE = "Full Pipeline";

// Sentinel + validation, mirrored from ai_command_center.js's "+ Create New App"
// flow so the chat's "Send as Command to CTO" dialog behaves identically.
const AI_FACTORY_CHAT_CREATE_NEW_APP = "__create_new_app__";
const AI_FACTORY_CHAT_APP_NAME_PATTERN = /^[a-z][a-z0-9_]*$/;

frappe.pages["ai-chat"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: "AI Chat",
		single_column: true,
	});

	wrapper.ai_chat = new ai_factory.Chat(page);
};

frappe.pages["ai-chat"].on_page_show = function (wrapper) {
	if (wrapper.ai_chat) wrapper.ai_chat.load_sessions();
};

ai_factory.Chat = class Chat {
	constructor(page) {
		this.page = page;
		this.available_apps = [];
		this.current_session = null;
		this.messages = [];
		this.init();
	}

	async init() {
		await this.load_available_apps();
		this.make();
		await this.start_new_session();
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
		const inner_html = `
			<div class="ai-chat-content">
				<div class="ai-chat-layout">
					<aside class="ai-chat-sessions">
						<div class="card-title"><i class="fa fa-comments"></i>${__("Chats")}</div>
						<button class="btn btn-default btn-sm ai-chat-new-btn" id="new-chat-session">
							<i class="fa fa-plus"></i>${__("New Chat")}
						</button>
						<div id="chat-session-list" class="chat-session-list">
							<div class="empty-state">${__("Loading...")}</div>
						</div>
					</aside>

					<section class="ai-chat-main">
						<div class="ai-chat-header">
							<h2>${__("AI Chat")}</h2>
							<button class="btn btn-primary btn-sm" id="send-as-command" disabled>
								<i class="fa fa-bolt"></i>${__("Send as Command to CTO")}
							</button>
						</div>

						<div id="chat-messages" class="ai-chat-messages">
							<div class="empty-state">${__("Say hello to start a conversation.")}</div>
						</div>

						<div class="ai-chat-input-row">
							<textarea
								id="chat-input"
								class="form-control"
								rows="2"
								placeholder="${__("Ask Claude anything about your project...")}"
							></textarea>
							<button class="btn btn-primary" id="send-chat-message">
								<i class="fa fa-paper-plane"></i>${__("Send")}
							</button>
						</div>
						<div class="text-muted ai-chat-disclaimer">
							${__(
								'Chat is read-only — Claude cannot create, modify, or delete files here. Use "Send as Command to CTO" to kick off real development.'
							)}
						</div>
					</section>
				</div>
			</div>
		`;

		this.page.main.html(ai_factory.create_ai_factory_shell("ai-chat", inner_html));

		this.$shell = this.page.main.find(".ai-factory-shell");
		this.$wrapper = this.page.main.find(".ai-chat-content");

		ai_factory.bind_ai_factory_sidebar(this.$shell, {});
		this.bind_events();
	}

	bind_events() {
		this.$wrapper.find("#new-chat-session").on("click", () => this.start_new_session());
		this.$wrapper.find("#send-chat-message").on("click", () => this.send_message());
		this.$wrapper.find("#chat-input").on("keydown", (e) => {
			if (e.key === "Enter" && !e.shiftKey) {
				e.preventDefault();
				this.send_message();
			}
		});
		this.$wrapper.find("#send-as-command").on("click", () => this.open_send_as_command_dialog());
		this.$wrapper.on("click", ".chat-session-item", (e) => {
			const session = $(e.currentTarget).attr("data-session");
			if (session) this.switch_session(session);
		});
	}

	async start_new_session() {
		const r = await frappe.call({ method: "ai_factory.ai_factory.chat.create_chat_session" });
		this.current_session = r.message;
		this.messages = [];
		this.render_messages([]);
		this.$wrapper.find("#send-as-command").prop("disabled", true);
		this.load_sessions();
	}

	async switch_session(session) {
		if (session === this.current_session) return;
		this.current_session = session;
		await this.load_messages();
		this.load_sessions();
	}

	async load_sessions() {
		if (!this.$wrapper) return;
		const r = await frappe.call({ method: "ai_factory.ai_factory.chat.list_chat_sessions" });
		this.render_sessions(r.message || []);
	}

	render_sessions(sessions) {
		const $list = this.$wrapper.find("#chat-session-list");
		if (!sessions.length) {
			$list.html(`<div class="empty-state">${__("No chats yet")}</div>`);
			return;
		}
		$list.html(
			sessions
				.map(
					(s) => `
					<div class="chat-session-item ${s.name === this.current_session ? "active" : ""}" data-session="${frappe.utils.escape_html(
						s.name
					)}">
						<div class="chat-session-title">${frappe.utils.escape_html(s.session_title || __("New Chat"))}</div>
						${
							s.linked_ai_command
								? `<div class="chat-session-linked"><i class="fa fa-bolt"></i> ${frappe.utils.escape_html(s.linked_ai_command)}</div>`
								: ""
						}
					</div>
				`
				)
				.join("")
		);
	}

	async load_messages() {
		const r = await frappe.call({
			method: "ai_factory.ai_factory.chat.get_chat_messages",
			args: { session: this.current_session },
		});
		this.messages = r.message || [];
		this.render_messages(this.messages);
		this.$wrapper.find("#send-as-command").prop("disabled", !this.messages.length);
	}

	render_messages(messages) {
		const $messages = this.$wrapper.find("#chat-messages");
		if (!messages.length) {
			$messages.html(`<div class="empty-state">${__("Say hello to start a conversation.")}</div>`);
			return;
		}
		$messages.html(
			messages
				.map(
					(m) => `
					<div class="chat-bubble chat-bubble-${m.role === "User" ? "user" : "assistant"}">
						<div class="chat-bubble-role">${m.role === "User" ? __("You") : __("Claude")}</div>
						<div class="chat-bubble-text">${frappe.utils.escape_html(m.message).replace(/\n/g, "<br>")}</div>
					</div>
				`
				)
				.join("")
		);
		$messages.scrollTop($messages[0].scrollHeight);
	}

	send_message() {
		const $input = this.$wrapper.find("#chat-input");
		const message = ($input.val() || "").trim();
		if (!message || !this.current_session) return;

		$input.val("").prop("disabled", true);
		this.$wrapper.find("#send-chat-message").prop("disabled", true);

		frappe.call({
			method: "ai_factory.ai_factory.chat.send_chat_message",
			args: { session: this.current_session, message },
			freeze: true,
			freeze_message: __("Waiting for Claude..."),
			callback: () => {
				this.load_messages();
				this.load_sessions();
			},
			error: (r) => {
				if (!ai_factory.handle_call_error(r)) frappe.msgprint(__("Could not send message. Please try again."));
			},
			always: () => {
				$input.prop("disabled", false).focus();
				this.$wrapper.find("#send-chat-message").prop("disabled", false);
			},
		});
	}

	open_send_as_command_dialog() {
		if (!this.current_session) return;

		const user_messages = this.messages.filter((m) => m.role === "User");
		const default_message = user_messages.length ? user_messages[user_messages.length - 1].message : "";

		const app_options = this.available_apps
			.map((app) => app.value)
			.concat([AI_FACTORY_CHAT_CREATE_NEW_APP])
			.join("\n");

		const dialog = new frappe.ui.Dialog({
			title: __("Send as Command to CTO"),
			fields: [
				{ fieldname: "project_app", fieldtype: "Select", label: __("Project App"), options: app_options, reqd: 1 },
				{
					fieldname: "new_app_name",
					fieldtype: "Data",
					label: __("New App Name"),
					depends_on: `eval:doc.project_app == "${AI_FACTORY_CHAT_CREATE_NEW_APP}"`,
					description: __("Lowercase snake_case only, e.g. my_custom_app."),
				},
				{
					fieldname: "execution_mode",
					fieldtype: "Select",
					label: __("Execution Mode"),
					options: AI_FACTORY_CHAT_EXECUTION_MODES.join("\n"),
					default: AI_FACTORY_CHAT_DEFAULT_EXECUTION_MODE,
					reqd: 1,
				},
				{ fieldname: "command_title", fieldtype: "Data", label: __("Command Title") },
				{
					fieldname: "command_message",
					fieldtype: "Small Text",
					label: __("Command Message"),
					default: default_message,
					reqd: 1,
				},
			],
			primary_action_label: __("Create AI Command"),
			primary_action: (values) => {
				let project_app = values.project_app;

				if (project_app === AI_FACTORY_CHAT_CREATE_NEW_APP) {
					const new_app_name = (values.new_app_name || "").trim();
					if (!new_app_name || !AI_FACTORY_CHAT_APP_NAME_PATTERN.test(new_app_name)) {
						frappe.msgprint(
							__(
								"New App Name must be lowercase snake_case: start with a letter, and use only lowercase letters, numbers, and underscores (e.g. my_custom_app)."
							)
						);
						return;
					}
					project_app = new_app_name;
				}

				frappe.call({
					method: "ai_factory.ai_factory.chat.finalize_chat_to_command",
					args: {
						session: this.current_session,
						command_message: values.command_message,
						command_title: values.command_title,
						project_app,
						execution_mode: values.execution_mode,
					},
					freeze: true,
					freeze_message: __("Creating AI Command..."),
					callback: (r) => {
						if (r.message && r.message.ai_command) {
							dialog.hide();
							frappe.show_alert({ message: __("AI Command {0} created", [r.message.ai_command]), indicator: "green" });
							frappe.set_route("ai-factory-dashboard", r.message.ai_command);
						}
					},
					error: (r) => ai_factory.handle_call_error(r),
				});
			},
		});

		dialog.show();
	}
};
