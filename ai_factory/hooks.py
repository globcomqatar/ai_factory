app_name = "ai_factory"
app_title = "AI Factory"
app_publisher = "Globcom Qatar"
app_description = "AI Software Factory Runtime for orchestrating AI development agents"
app_email = "waheed@globcomqatar.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "ai_factory",
# 		"logo": "/assets/ai_factory/logo.png",
# 		"title": "AI Factory",
# 		"route": "/ai_factory",
# 		"has_permission": "ai_factory.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = "/assets/ai_factory/css/ai_factory_ui.css"
# app_include_js = "/assets/ai_factory/js/ai_factory.js"

# include js, css files in header of web template
# web_include_css = "/assets/ai_factory/css/ai_factory.css"
# web_include_js = "/assets/ai_factory/js/ai_factory.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "ai_factory/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page — shared sidebar/shell helpers (ai_factory_ui.js) used by
# every AI Factory desk page so the sidebar is never duplicated per page.
page_js = {
	"ai-factory-dashboard": "public/js/ai_factory_ui.js",
	"ai-command-center": "public/js/ai_factory_ui.js",
}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "ai_factory/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "ai_factory.utils.jinja_methods",
# 	"filters": "ai_factory.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "ai_factory.install.before_install"
# after_install = "ai_factory.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "ai_factory.uninstall.before_uninstall"
# after_uninstall = "ai_factory.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "ai_factory.utils.before_app_install"
# after_app_install = "ai_factory.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "ai_factory.utils.before_app_uninstall"
# after_app_uninstall = "ai_factory.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "ai_factory.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# Runtime stabilization (15.0.5): clear a runtime execution lock that's been
# stuck far longer than any legitimate execution could take (background worker
# crashed) — see ai_factory.ai_factory.runtime.clear_stale_execution_locks for
# the safety margin. Never touches a still-legitimately-running execution.
#
# Agent Certification & Readiness (15.1.9): sweep certifications whose
# expires_at has passed into Expired — see
# ai_factory.ai_factory.certification.expire_old_certifications. Idempotent;
# never touches an already Expired/Revoked record.
#
# Autonomous Build Controller (15.2.2): syncs every Running Build Controller
# from its linked execution every 5 minutes — the actual mechanism that lets
# Autonomous mode continue a chain on its own (see
# build_controller.sync_running_build_controllers's own docstring). Separate
# from the hourly safety-net sweeps above since an active pipeline is far
# more time-sensitive than a stale-lock/expired-certification check.
#
# Workspace Synchronization (15.4.6): a full app-wide reconciliation sweep —
# deliberately NOT run on every pipeline execution (see
# workspace_sync.reconcile_workspace's own docstring: workspace drift comes
# from causes uncorrelated with "a build just ran" — manual doctype
# creation, hand-edited JSON, a deleted link) — belongs with the other
# hourly safety-net sweeps above, not the 5-minute build-controller sync.
scheduler_events = {
	"hourly": [
		"ai_factory.ai_factory.runtime.clear_stale_execution_locks",
		"ai_factory.ai_factory.certification.expire_old_certifications",
		"ai_factory.ai_factory.workspace_sync.reconcile_all_project_workspaces",
	],
	"cron": {
		"*/5 * * * *": ["ai_factory.ai_factory.build_controller.sync_running_build_controllers"],
	},
}

# Testing
# -------

# before_tests = "ai_factory.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "ai_factory.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "ai_factory.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["ai_factory.utils.before_request"]
# after_request = ["ai_factory.utils.after_request"]

# Job Events
# ----------
# before_job = ["ai_factory.utils.before_job"]
# after_job = ["ai_factory.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"ai_factory.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

