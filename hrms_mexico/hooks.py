app_name = "hrms_mexico"
app_title = "HRMS México"
app_publisher = "Consultoria en Negocios y Aplicaciones"
app_description = "Cumplimiento laboral mexicano para Frappe HRMS"
app_email = "it@buzola.mx"
app_license = "mit"

# Apps
# ------------------

required_apps = ["erpnext", "hrms"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "hrms_mexico",
# 		"logo": "/assets/hrms_mexico/logo.png",
# 		"title": "HRMS México",
# 		"route": "/hrms_mexico",
# 		"has_permission": "hrms_mexico.api.permission.has_app_permission",
# 	}
# ]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `hrms_mexico/dock/hrms_mexico/hrms_mexico.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/hrms_mexico/css/hrms_mexico.css"
# app_include_js = "/assets/hrms_mexico/js/hrms_mexico.js"

# include js, css files in header of web template
# web_include_css = "/assets/hrms_mexico/css/hrms_mexico.css"
# web_include_js = "/assets/hrms_mexico/js/hrms_mexico.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "hrms_mexico/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "hrms_mexico/public/icons.svg"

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

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "hrms_mexico.utils.jinja_methods",
# 	"filters": "hrms_mexico.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "hrms_mexico.install.before_install"
# after_install = "hrms_mexico.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "hrms_mexico.uninstall.before_uninstall"
# after_uninstall = "hrms_mexico.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "hrms_mexico.utils.before_app_install"
# after_app_install = "hrms_mexico.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "hrms_mexico.utils.before_app_uninstall"
# after_app_uninstall = "hrms_mexico.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "hrms_mexico.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "hrms_mexico.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "hrms_mexico.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["hrms_mexico.search.awesomebar_results"]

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

# ADR-0002 — el rol Employee no puede `write`/`delete` marcajes originales (conserva `create`).
# ADR-0006 — aislamiento del acuse: cada empleado solo ve/accede a sus propios acuses.
# Bloque 5 — aislamiento del documento individual: el empleado solo lee su propio MX Attendance Summary.
has_permission = {
	"Employee Checkin": "hrms_mexico.overrides.employee_checkin.has_permission",
	"MX Attendance Acknowledgement": "hrms_mexico.overrides.acknowledgement.has_permission",
	"MX Attendance Summary": "hrms_mexico.overrides.summary.has_permission",
}

# ADR-0006 — filtra las listas/consultas de acuses al empleado autenticado (RR. HH./admin ven todos).
# Bloque 5 — filtra el documento individual al empleado autenticado (RR. HH./admin ven todos).
permission_query_conditions = {
	"MX Attendance Acknowledgement": "hrms_mexico.overrides.acknowledgement.get_permission_query_conditions",
	"MX Attendance Summary": "hrms_mexico.overrides.summary.get_permission_query_conditions",
}

# Fixtures versionados — Property Setters de inmutabilidad (set_only_once) del marcaje original
# y Custom Fields MX de regularización en Attendance Request (Etapa 3).
fixtures = [
	{
		"dt": "Property Setter",
		"filters": [
			[
				"name",
				"in",
				[
					"Employee Checkin-employee-set_only_once",
					"Employee Checkin-time-set_only_once",
					"Employee Checkin-log_type-set_only_once",
					# Motivo de incidencia MX: amplía las opciones del `reason` nativo (Customize Form),
					# conservando las nativas.
					"Attendance Request-reason-options",
					# Simplificación del formulario (MVP 21-dic): renombra la fecha y oculta campos que el
					# empleado no captura (se autocompletan en servidor). Ver overrides.attendance_request.
					"Attendance Request-from_date-label",
					"Attendance Request-to_date-hidden",
					"Attendance Request-shift-hidden",
					"Attendance Request-half_day-hidden",
					"Attendance Request-include_holidays-hidden",
					# v0.8.1: `to_date` oculto NO puede ser obligatorio sin default (validación nativa
					# `check_hidden_and_mandatory`). Se quita `reqd` del meta; el hook `before_validate`
					# garantiza el valor (to_date = from_date). Sin default artificial.
					"Attendance Request-to_date-reqd",
				],
			]
		],
	},
	{
		"dt": "Custom Field",
		"filters": [
			[
				"name",
				"in",
				[
					"Attendance Request-custom_mx_regularizacion_section",
					"Attendance Request-custom_mx_categoria",
					"Attendance Request-custom_mx_minutos_reconocidos",
					"Attendance Request-custom_mx_column_break",
					"Attendance Request-custom_mx_evidencia",
					"Attendance Request-custom_mx_autorizador",
					# R8 — vínculo de rectificación (nueva solicitud ligada a la original)
					"Attendance Request-custom_mx_rectifica_a",
					"Attendance Request-custom_mx_rectificado_por",
					# R4 — motivo obligatorio en cancelación manual de Attendance
					"Attendance-custom_mx_motivo_cancelacion",
				],
			]
		],
	},
]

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

# ADR-0002 — inmutabilidad de la evidencia del marcaje original (Employee Checkin).
# ADR-0005 (Etapa 3) — reglas de regularización MX sobre Attendance Request nativo.
doc_events = {
	"Employee Checkin": {
		"validate": "hrms_mexico.overrides.employee_checkin.protect_evidence",
		"on_trash": "hrms_mexico.overrides.employee_checkin.block_delete",
	},
	"Attendance Request": {
		"before_validate": "hrms_mexico.overrides.attendance_request.before_validate",
		"validate": "hrms_mexico.overrides.attendance_request.validate",
		"before_submit": "hrms_mexico.overrides.attendance_request.before_submit",
	},
	# R7/R4 (ADR-0009) — protección de periodo cerrado y trazabilidad sobre Attendance.
	# `before_change` cubre las escrituras por `doc.db_set` (que no pasan por `validate`).
	"Attendance": {
		"validate": "hrms_mexico.overrides.attendance.guard_write",
		"before_change": "hrms_mexico.overrides.attendance.guard_write",
		"before_cancel": "hrms_mexico.overrides.attendance.guard_cancel",
		"on_trash": "hrms_mexico.overrides.attendance.guard_delete",
		"on_change": "hrms_mexico.overrides.attendance.audit_db_set",
		"on_cancel": "hrms_mexico.overrides.attendance.audit_cancel",
	},
	# R7 — impedir que la cancelación de un permiso altere un periodo cerrado (ruta cruda set_value).
	"Leave Application": {
		"before_cancel": "hrms_mexico.overrides.leave_application.block_cancel_if_closed",
	},
	# Política de permisos v0.5.0 — inmutabilidad de borrado (a prueba de Administrator) de la
	# configuración MX y de las alertas F01 (los DocPerm no atan a Administrator; ver mx_config).
	"MX Attendance Settings": {
		"on_trash": "hrms_mexico.overrides.mx_config.block_settings_delete",
	},
	"MX Attendance Alert": {
		"on_trash": "hrms_mexico.overrides.mx_config.block_alert_delete",
	},
}

# Override de clase (soportado) — subclase de Attendance Request que relaja el solape SOLO para
# rectificaciones (R8), conservando la validación nativa para solicitudes ordinarias.
override_doctype_class = {  # nosemgrep -- override-doctype-class: uso intencional y documentado (R8, ADR-0001); subclase que extiende el controlador nativo
	"Attendance Request": "hrms_mexico.overrides.attendance_request.MXAttendanceRequest",
}

# Envoltura del método whitelisted del Employee Attendance Tool: bloquea su `qb.update` de media
# jornada sobre fechas de un periodo cerrado (R7) antes de ejecutarlo.
override_whitelisted_methods = {
	"hrms.hr.doctype.employee_attendance_tool.employee_attendance_tool.mark_employee_attendance": "hrms_mexico.overrides.employee_attendance_tool.mark_employee_attendance",
}

# Scheduled Tasks
# ---------------

# F01 (Etapa 3) — alertas por jornada abierta (salida olvidada). Cada hora.
scheduler_events = {
	# Incidencias de asistencia (F01 + llegada tarde + ausencia total + omisión de entrada) cada 5 minutos.
	"cron": {
		"*/5 * * * *": [
			"hrms_mexico.alerts.check_open_journeys",
			"hrms_mexico.alerts.check_late_arrivals",
			"hrms_mexico.alerts.check_total_absences",
			"hrms_mexico.alerts.check_missing_entries",
		],
	},
}

# Testing
# -------

# before_tests = "hrms_mexico.install.before_tests"

# Bootstrap de tests: crea `_Test Company` + setup (vía setup wizard) si la BD está limpia (p. ej. CI).
before_tests = "hrms_mexico.tests.bootstrap.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "hrms_mexico.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "hrms_mexico.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "hrms_mexico.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["hrms_mexico.utils.before_request"]
# after_request = ["hrms_mexico.utils.after_request"]

# Job Events
# ----------
# before_job = ["hrms_mexico.utils.before_job"]
# after_job = ["hrms_mexico.utils.after_job"]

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
# 	"hrms_mexico.auth.validate"
# ]

# on_social_login = "hrms_mexico.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []
