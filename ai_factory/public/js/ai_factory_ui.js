frappe.provide("ai_factory");

// Shared shell/sidebar used by every AI Factory page (Dashboard, Command
// Center, future pages). Loaded via the page_js hook so it's available
// before each page's own on_page_load runs — see hooks.py.

ai_factory.SIDEBAR_NAV = [
	{ key: "dashboard", label: "Dashboard", icon: "fa-line-chart", route: "ai-factory-dashboard" },
	{ key: "command-center", label: "Command Center", icon: "fa-terminal", route: "ai-command-center" },
	{ key: "ai-command", label: "AI Command", icon: "fa-bolt", route: "List/AI Command" },
	// Agent Architecture Foundation (15.1.0) — System Manager only. The
	// DocType's own permissions already block anyone else from reading it;
	// `roles` here just keeps the sidebar from linking normal users to a
	// list view they'd immediately be denied access to.
	{ key: "ai-factory-agent", label: "AI Agents", icon: "fa-users", route: "List/AI Factory Agent", roles: ["System Manager"] },
	{ key: "settings", label: "Settings", icon: "fa-cog", route: "Form/AI Factory Settings" },
];

// Frappe desk bundles an older Font Awesome (icon font, not the FA6 SVG
// set) — some newer icon names (fa-chart-line, fa-table-columns, fa-clock)
// don't exist in it and would render as empty boxes. detect_font_awesome()
// lets the shell fall back to text-only labels instead; every icon in this
// sidebar is always paired with a text label, so hiding .fa never leaves a
// control unreadable.
ai_factory.detect_font_awesome = function () {
	const probe = document.createElement("i");
	probe.className = "fa fa-cube";
	probe.style.position = "absolute";
	probe.style.visibility = "hidden";
	document.body.appendChild(probe);
	const family = getComputedStyle(probe).fontFamily || "";
	document.body.removeChild(probe);
	return /fontawesome/i.test(family);
};

ai_factory.render_ai_factory_sidebar = function (active_page) {
	const nav_html = ai_factory.SIDEBAR_NAV.filter(
		(item) => !item.roles || item.roles.some((role) => frappe.user_roles.includes(role))
	)
		.map(
			(item) => `
			<a class="sidebar-link ${item.key === active_page ? "active" : ""}" data-route="${item.route}">
				<i class="fa ${item.icon}"></i><span>${__(item.label)}</span>
			</a>
		`
		)
		.join("");

	const user_fullname = frappe.session.user_fullname || frappe.session.user || "User";
	const user_role = (frappe.user_roles || [])[0] || "";

	return `
		<aside class="ai-factory-sidebar">
			<div class="ai-factory-brand">
				<div class="brand-icon"><i class="fa fa-cube"></i></div>
				<div>
					<div class="brand-title">${__("AI Factory")}</div>
					<div class="brand-subtitle">${__("Command Center")}</div>
				</div>
			</div>

			<div class="sidebar-section">
				<div class="sidebar-label">${__("Main")}</div>
				${nav_html}
			</div>

			<div class="sidebar-section">
				<div class="sidebar-label">${__("Quick Actions")}</div>
				<button class="quick-action" id="qa-new-command">
					<i class="fa fa-plus"></i><span>${__("New CEO Command")}</span>
				</button>
				<button class="quick-action" id="qa-dashboard">
					<i class="fa fa-columns"></i><span>${__("Runtime Dashboard")}</span>
				</button>
				<button class="quick-action" id="qa-health">
					<i class="fa fa-heartbeat"></i><span>${__("Runtime Health")}</span>
				</button>
				<button class="quick-action" id="qa-recent">
					<i class="fa fa-clock-o"></i><span>${__("Recent Commands")}</span>
				</button>
			</div>

			<div class="sidebar-footer">
				<div class="user-chip">
					<div class="avatar-circle">${frappe.utils.escape_html(user_fullname[0] || "U")}</div>
					<div>
						<div class="user-name">${frappe.utils.escape_html(user_fullname)}</div>
						<div class="user-role">${frappe.utils.escape_html(user_role)}</div>
					</div>
				</div>
			</div>
		</aside>
	`;
};

// Wraps the sidebar + a page's own main content in the one shared shell
// layout. Every AI Factory page should build its markup through this
// instead of hand-rolling its own <aside>/shell wrapper.
ai_factory.create_ai_factory_shell = function (active_page, main_html) {
	const has_fa = ai_factory.detect_font_awesome();
	return `
		<div class="ai-factory-shell ${has_fa ? "" : "no-fa"}">
			${ai_factory.render_ai_factory_sidebar(active_page)}
			<main class="ai-factory-main">${main_html}</main>
		</div>
	`;
};

// Binds the shared sidebar's nav links + quick actions inside $shell (the
// element returned by create_ai_factory_shell, or any ancestor of it).
// opts.on_new_command / opts.on_recent_commands let a page override the two
// quick actions that are meaningfully page-specific (e.g. Command Center
// focuses its own textarea / reloads its own list); every other control is
// fully shared and needs no per-page wiring.
ai_factory.bind_ai_factory_sidebar = function ($shell, opts) {
	opts = opts || {};

	$shell.find(".sidebar-link").on("click", function () {
		const route = $(this).attr("data-route");
		if (route) frappe.set_route(...route.split("/"));
	});

	$shell.find("#qa-new-command").on("click", () => {
		if (opts.on_new_command) opts.on_new_command();
		else frappe.set_route("ai-command-center");
	});
	$shell.find("#qa-dashboard").on("click", () => frappe.set_route("ai-factory-dashboard"));
	$shell.find("#qa-health").on("click", () => ai_factory.show_runtime_health());
	$shell.find("#qa-recent").on("click", () => {
		if (opts.on_recent_commands) opts.on_recent_commands();
		else frappe.set_route("ai-command-center");
	});
};

// Shared "Runtime Health" quick-action dialog — a lightweight, on-demand
// check via the existing get_runtime_health API. Not a replacement for any
// page's own live health polling/badge (e.g. the Dashboard's), just a quick
// look available from anywhere in the shell.
ai_factory.show_runtime_health = function () {
	frappe.call({
		method: "ai_factory.ai_factory.runtime.get_runtime_health",
		freeze: true,
		freeze_message: __("Checking runtime health..."),
		callback: (r) => {
			const health = r.message;
			if (!health) return;
			const rows = (health.checks || [])
				.map(
					(c) =>
						`<div class="af-health-dialog-row"><span>${frappe.utils.escape_html(c.label)}</span><strong class="${
							c.ok ? "is-ok" : "is-bad"
						}">${c.ok ? __("OK") : __("Missing")}</strong></div>`
				)
				.join("");
			frappe.msgprint({
				title: __("Runtime Health: {0}", [health.health_status]),
				indicator: { Healthy: "green", Warning: "orange", Failed: "red" }[health.health_status] || "gray",
				message: `<div class="af-health-dialog">${rows}</div><p class="text-muted" style="margin-top:10px;">${frappe.utils.escape_html(
					health.message || ""
				)}</p>`,
			});
		},
	});
};

// Detects a MariaDB deadlock/lock-wait error in a frappe.call() failure
// response (r passed to an `error:` callback). Scoped to AI Factory's own
// write-triggering calls only — deliberately not a global frappe.request
// error handler, since that would keep firing on unrelated pages for the
// rest of the browser session after the user ever visited an AI Factory page.
ai_factory.is_deadlock_response = function (r) {
	const text = [r && r.exc, r && r._server_messages, r && r.message].filter(Boolean).join(" ");
	return /deadlock|lock wait timeout/i.test(text);
};

// Call from a frappe.call()'s `error:` callback. Shows one clean message
// instead of the raw server exception and returns true if it handled a
// deadlock-flavored error; returns false (shows nothing) otherwise, so the
// caller can fall back to default handling for any other kind of failure.
ai_factory.handle_call_error = function (r) {
	if (!ai_factory.is_deadlock_response(r)) return false;
	frappe.hide_msgprint();
	frappe.msgprint({
		title: __("Please Try Again"),
		indicator: "orange",
		message: __("Runtime is busy updating status. Please retry in a moment."),
	});
	return true;
};
