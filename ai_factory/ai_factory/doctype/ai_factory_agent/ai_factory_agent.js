// Copyright (c) 2026, Globcom Qatar and contributors
// For license information, please see license.txt

// 15.1.2 — Agent Prompt Compiler Foundation. Read-only preview only: calls
// the System-Manager-only preview_compiled_agent_prompt API and shows the
// result in a dialog. Never executes Claude Code, never touches files,
// never creates an execution.
//
// 15.1.6 — Agent Performance & KPIs. "View Performance KPI" is the same
// read-only-dialog pattern: calls the System-Manager-only
// get_agent_kpi_summary API and shows the result. Never recalculates,
// creates, or modifies anything.
//
// 15.1.7 — Agent Collaboration & Handoffs. "View Handoff Inbox" is the same
// read-only-dialog pattern: calls the System-Manager-only
// get_agent_inbox_summary API and shows this agent's Sent (pending) handoffs.
// Never accepts, rejects, completes, or otherwise modifies anything.
//
// 15.1.8 — Agent Learning & Specialization. "View Specialization Summary" is
// the same read-only-dialog pattern: calls the System-Manager-only
// get_agent_specialization_view API and shows this agent's primary/top
// specialization plus its most recent learning events. Never creates or
// recomputes anything.
//
// 15.1.9 — Agent Certification & Readiness. "Run Readiness Check" and
// "Certify Agent" are the two write-triggering actions on this form (spec
// section 9) — both System-Manager-only (frappe.only_for, enforced
// server-side): the first runs the 8-check scoring rubric and shows the
// result without certifying anything; the second does the same and then
// upserts this agent's "General Readiness" certification record from it.
//
// 15.1.10 — Agent Role Profiles & Professional Identity. "Apply Default
// Role Profile" (force=false — only fills blank fields, never touches
// customized content) and "Force Refresh Role Profile" (force=true, with a
// confirmation dialog since it can overwrite real customization) both call
// the System-Manager-only apply_agent_role_profile_view API.
//
// 15.1.12 — Agent Form Button Cleanup. All 8 actions above are unchanged —
// same methods, same args, same dialogs — only *how they're presented*
// changed:
// - Grouped into 5 dropdown menus (Prompt / Performance / Workflow /
//   Certification / Admin) via frm.add_custom_button's third argument,
//   instead of 8 separate top-level header buttons.
// - Certification and Admin are only added when the current user has the
//   System Manager role (frappe.user.has_role) — every one of the 8
//   underlying whitelisted methods already enforces this server-side
//   (frappe.only_for("System Manager")), so this is a client-side visibility
//   cleanup on top of an unchanged server-side gate, not a new permission
//   boundary. Prompt/Performance/Workflow stay unconditionally visible per
//   spec section 3 ("safe view actions can remain visible to users with
//   proper read access") — today that's a no-op in practice, since AI
//   Factory Agent itself grants read only to System Manager (unchanged,
//   out of scope for this release), but the grouping logic itself doesn't
//   hardcode that assumption.
// - frm.clear_custom_buttons() runs first on every refresh so re-rendering
//   (save, reload_doc, tab switch back) never accumulates duplicate
//   buttons — refresh(frm) fires more than once per form lifecycle, and
//   two of the actions below call frm.reload_doc() themselves.
frappe.ui.form.on("AI Factory Agent", {
	refresh(frm) {
		if (frm.is_new()) return;

		// Prevents duplicate grouped buttons from piling up across repeated
		// refresh(frm) calls (initial load, save, reload_doc, tab switches).
		frm.clear_custom_buttons();

		const is_system_manager = frappe.user.has_role("System Manager");

		add_prompt_group_buttons(frm);
		add_performance_group_buttons(frm);
		add_workflow_group_buttons(frm);

		if (is_system_manager) {
			add_certification_group_buttons(frm);
			add_admin_group_buttons(frm);
		}
	},
});

// Group: Prompt
function add_prompt_group_buttons(frm) {
	frm.add_custom_button(
		__("Preview Compiled Prompt"),
		() => {
			frappe.call({
				method: "ai_factory.ai_factory.prompts.preview_compiled_agent_prompt",
				args: { agent_code: frm.doc.agent_code },
				freeze: true,
				freeze_message: __("Compiling prompt..."),
				callback: (r) => {
					if (!r.message) return;
					frappe.msgprint({
						title: __("Compiled Prompt Preview — {0}", [frm.doc.agent_name || frm.doc.agent_code]),
						wide: true,
						message: `<pre style="white-space: pre-wrap; font-size: 12px; max-height: 60vh; overflow: auto;">${frappe.utils.escape_html(
							r.message.compiled_prompt
						)}</pre>`,
					});
				},
			});
		},
		__("Prompt")
	);
}

// Group: Performance
function add_performance_group_buttons(frm) {
	frm.add_custom_button(
		__("View Performance KPI"),
		() => {
			frappe.call({
				method: "ai_factory.ai_factory.kpi.get_agent_kpi_summary",
				args: { agent_code: frm.doc.agent_code },
				freeze: true,
				freeze_message: __("Loading KPI summary..."),
				callback: (r) => {
					if (!r.message) return;
					const kpi = r.message;
					const rows = [
						[__("Performance Grade"), kpi.performance_grade || "Not Rated"],
						[__("Reliability Score"), `${kpi.reliability_score ?? 0}%`],
						[__("Success Rate"), `${kpi.success_rate ?? 0}%`],
						[__("Last Success"), kpi.last_success_at || __("(none yet)")],
						[__("Last Failure"), kpi.last_failure_at || __("(none yet)")],
					];
					frappe.msgprint({
						title: __("Performance KPI — {0}", [frm.doc.agent_name || frm.doc.agent_code]),
						message: `<table class="table table-bordered">${rows
							.map(([label, value]) => `<tr><td>${frappe.utils.escape_html(label)}</td><td>${frappe.utils.escape_html(String(value))}</td></tr>`)
							.join("")}</table>`,
					});
				},
			});
		},
		__("Performance")
	);

	frm.add_custom_button(
		__("View Specialization Summary"),
		() => {
			frappe.call({
				method: "ai_factory.ai_factory.specialization.get_agent_specialization_view",
				args: { agent_code: frm.doc.agent_code },
				freeze: true,
				freeze_message: __("Loading specialization summary..."),
				callback: (r) => {
					const summary = r.message || {};
					const primary = summary.primary_specialization;
					const top = summary.top_specialization;
					const rows = [
						[__("Primary Specialization"), primary ? primary.specialization_name : __("(none marked)")],
						[__("Highest Confidence Specialization"), top ? top.specialization_name : __("(none yet)")],
						[__("Specialization Level"), top ? top.specialization_level : __("Not Rated")],
						[__("Confidence Score"), top ? `${top.confidence_score ?? 0}%` : "0%"],
					];
					const events = summary.recent_learning_events || [];
					const eventRows = events
						.map(
							(e) => `
								<tr>
									<td>${frappe.utils.escape_html(e.learning_type || "—")}</td>
									<td>${frappe.utils.escape_html(e.specialization_category || "—")}</td>
									<td>${e.is_positive ? __("Positive") : __("Negative")}</td>
									<td>${frappe.utils.escape_html(e.summary || "—")}</td>
								</tr>
							`
						)
						.join("");
					const eventsTable = events.length
						? `<table class="table table-bordered"><thead><tr><th>${__("Type")}</th><th>${__(
								"Category"
						  )}</th><th>${__("Signal")}</th><th>${__("Summary")}</th></tr></thead><tbody>${eventRows}</tbody></table>`
						: `<div>${__("No learning events recorded for this agent yet.")}</div>`;
					frappe.msgprint({
						title: __("Specialization Summary — {0}", [frm.doc.agent_name || frm.doc.agent_code]),
						wide: true,
						message: `<table class="table table-bordered">${rows
							.map(([label, value]) => `<tr><td>${frappe.utils.escape_html(label)}</td><td>${frappe.utils.escape_html(String(value))}</td></tr>`)
							.join("")}</table><div style="margin-top: 12px; font-weight: 600;">${__(
							"Recent Learning Events"
						)}</div>${eventsTable}`,
					});
				},
			});
		},
		__("Performance")
	);
}

// Group: Workflow
function add_workflow_group_buttons(frm) {
	frm.add_custom_button(
		__("View Handoff Inbox"),
		() => {
			frappe.call({
				method: "ai_factory.ai_factory.handoffs.get_agent_inbox_summary",
				args: { agent_code: frm.doc.agent_code },
				freeze: true,
				freeze_message: __("Loading handoff inbox..."),
				callback: (r) => {
					const handoffs = r.message || [];
					const rows = handoffs
						.map(
							(h) => `
								<tr>
									<td>${frappe.utils.escape_html(h.from_agent_name || h.from_agent_code || "System")}</td>
									<td>${frappe.utils.escape_html(h.handoff_type || "—")}</td>
									<td>${frappe.utils.escape_html(h.priority || "—")}</td>
									<td>${frappe.utils.escape_html(h.summary || "—")}</td>
								</tr>
							`
						)
						.join("");
					const message = handoffs.length
						? `<table class="table table-bordered"><thead><tr><th>${__("From")}</th><th>${__("Type")}</th><th>${__(
								"Priority"
						  )}</th><th>${__("Summary")}</th></tr></thead><tbody>${rows}</tbody></table>`
						: `<div>${__("No pending (Sent) handoffs for this agent.")}</div>`;
					frappe.msgprint({
						title: __("Handoff Inbox — {0}", [frm.doc.agent_name || frm.doc.agent_code]),
						wide: true,
						message,
					});
				},
			});
		},
		__("Workflow")
	);
}

// Group: Certification (System Manager only — see refresh(frm) gate above)
function add_certification_group_buttons(frm) {
	frm.add_custom_button(
		__("Run Readiness Check"),
		() => {
			frappe.call({
				method: "ai_factory.ai_factory.certification.run_readiness_check_view",
				args: { agent_code: frm.doc.agent_code },
				freeze: true,
				freeze_message: __("Running readiness checks..."),
				callback: (r) => {
					const result = r.message || {};
					const checks = result.checks || [];
					const rows = checks
						.map(
							(c) => `
								<tr>
									<td>${frappe.utils.escape_html(c.category || "—")}</td>
									<td>${frappe.utils.escape_html(c.title || "—")}</td>
									<td>${frappe.utils.escape_html(c.status || "—")}</td>
									<td>${frappe.utils.escape_html(String(c.score ?? 0))}</td>
									<td>${frappe.utils.escape_html(c.message || "—")}</td>
								</tr>
							`
						)
						.join("");
					const checksTable = checks.length
						? `<table class="table table-bordered"><thead><tr><th>${__("Category")}</th><th>${__(
								"Check"
						  )}</th><th>${__("Status")}</th><th>${__("Score")}</th><th>${__("Message")}</th></tr></thead><tbody>${rows}</tbody></table>`
						: `<div>${__("No checks were run.")}</div>`;
					frappe.msgprint({
						title: __("Readiness Check — {0} (score {1}/100)", [frm.doc.agent_name || frm.doc.agent_code, result.total_score ?? 0]),
						wide: true,
						message: checksTable,
					});
				},
			});
		},
		__("Certification")
	);

	frm.add_custom_button(
		__("Certify Agent"),
		() => {
			frappe.call({
				method: "ai_factory.ai_factory.certification.certify_agent_view",
				args: { agent_code: frm.doc.agent_code, certification_type: "General Readiness" },
				freeze: true,
				freeze_message: __("Certifying agent..."),
				callback: (r) => {
					const cert = r.message || {};
					const rows = [
						[__("Certification Status"), cert.certification_status || "—"],
						[__("Readiness Level"), cert.readiness_level || "—"],
						[__("Certification Score"), `${cert.certification_score ?? 0}%`],
						[__("Certified At"), cert.certified_at || __("(never)")],
						[__("Conditions"), cert.conditions || __("(none)")],
						[__("Failure Reasons"), cert.failure_reasons || __("(none)")],
					];
					frappe.msgprint({
						title: __("Certification Result — {0}", [frm.doc.agent_name || frm.doc.agent_code]),
						wide: true,
						message: `<table class="table table-bordered">${rows
							.map(([label, value]) => `<tr><td>${frappe.utils.escape_html(label)}</td><td>${frappe.utils.escape_html(String(value))}</td></tr>`)
							.join("")}</table>`,
					});
				},
			});
		},
		__("Certification")
	);
}

// Group: Admin (System Manager only — see refresh(frm) gate above)
function add_admin_group_buttons(frm) {
	frm.add_custom_button(
		__("Apply Default Role Profile"),
		() => {
			frappe.call({
				method: "ai_factory.ai_factory.role_profiles.apply_agent_role_profile_view",
				args: { agent_code: frm.doc.agent_code, force: 0 },
				freeze: true,
				freeze_message: __("Applying default role profile..."),
				callback: (r) => {
					const result = r.message || {};
					frappe.msgprint({
						title: __("Role Profile Applied — {0}", [frm.doc.agent_name || frm.doc.agent_code]),
						message: `<div>${__("Fields populated")}: ${frappe.utils.escape_html((result.fields_populated || []).join(", ") || __("(none — already up to date)"))}</div>
							<div style="margin-top: 8px;">${__("Skipped (custom content preserved)")}: ${frappe.utils.escape_html(
								(result.skipped_custom_fields || []).join(", ") || __("(none)")
							)}</div>`,
					});
					frm.reload_doc();
				},
			});
		},
		__("Admin")
	);

	frm.add_custom_button(
		__("Force Refresh Role Profile"),
		() => {
			frappe.confirm(
				__("This will overwrite ANY customized content in {0}'s role profile fields with the default text. Continue?", [
					frm.doc.agent_name || frm.doc.agent_code,
				]),
				() => {
					frappe.call({
						method: "ai_factory.ai_factory.role_profiles.apply_agent_role_profile_view",
						args: { agent_code: frm.doc.agent_code, force: 1 },
						freeze: true,
						freeze_message: __("Force refreshing role profile..."),
						callback: (r) => {
							const result = r.message || {};
							frappe.msgprint({
								title: __("Role Profile Force-Refreshed — {0}", [frm.doc.agent_name || frm.doc.agent_code]),
								message: `<div>${__("Fields populated")}: ${frappe.utils.escape_html((result.fields_populated || []).join(", ") || __("(none)"))}</div>`,
							});
							frm.reload_doc();
						},
					});
				}
			);
		},
		__("Admin")
	);
}
