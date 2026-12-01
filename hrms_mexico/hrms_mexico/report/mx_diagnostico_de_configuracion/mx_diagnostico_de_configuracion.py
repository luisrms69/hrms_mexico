# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Script Report de SOLO LECTURA: diagnóstico de configuración de asistencia (HRMS México).

Consolida advertencias/errores de configuración relevantes para RR. HH. **sin modificar nada** y **sin**
botones de corrección automática. No crea DocTypes ni Workspaces.

Criterio de clasificación (importante): una configuración **válida para otra modalidad** NO se marca
como Error. Solo es **Error** lo que rompe una función ya configurada (p. ej. alertas activas sin
responsable, o la zona horaria global incorrecta). El resto son **Advertencias** de revisión.
"""

import frappe
from frappe import _
from frappe.utils import date_diff, getdate, now_datetime, nowdate
from frappe.utils.scheduler import is_scheduler_inactive

MX_TZ = "America/Mexico_City"
_PROCESS_AFTER_DIAS = 60  # antigüedad a partir de la cual conviene revisar process_attendance_after


def execute(filters=None):
	return _columns(), _rows()


def _columns():
	return [
		{"label": _("Tipo"), "fieldname": "tipo", "fieldtype": "Data", "width": 110},
		{"label": _("Área"), "fieldname": "area", "fieldtype": "Data", "width": 190},
		{"label": _("Registro"), "fieldname": "registro", "fieldtype": "Data", "width": 220},
		{"label": _("Configuración actual"), "fieldname": "actual", "fieldtype": "Data", "width": 230},
		{"label": _("Recomendado"), "fieldname": "recomendado", "fieldtype": "Data", "width": 240},
		{"label": _("Detalle"), "fieldname": "detalle", "fieldtype": "Data", "width": 340},
	]


def _rows():
	rows = []
	_check_global_timezone(rows)
	_check_scheduler(rows)
	_check_shift_types(rows)
	_check_users_timezone(rows)
	_check_company_settings(rows)
	_check_open_journeys(rows)
	return rows


def _check_global_timezone(rows):
	gtz = frappe.db.get_single_value("System Settings", "time_zone")
	if gtz != MX_TZ:
		rows.append(
			_row(
				"Error",
				_("Zona horaria global"),
				"System Settings",
				gtz,
				MX_TZ,
				_("La zona global fija el almacenamiento de fechas y el default de usuarios nuevos."),
			)
		)
	else:
		rows.append(
			_row(
				"OK",
				_("Zona horaria global"),
				"System Settings",
				gtz,
				MX_TZ,
				_("Correcta. Es también el valor por defecto de los usuarios nuevos."),
			)
		)


def _check_scheduler(rows):
	inactivo = is_scheduler_inactive()
	rows.append(
		_row(
			"Advertencia" if inactivo else "OK",
			_("Scheduler / procesamiento automático"),
			_("Sitio"),
			_("inactivo") if inactivo else _("activo"),
			_("activo durante las pruebas de Auto Attendance"),
			_("Sin scheduler activo, Auto Attendance no se procesa de forma automática."),
		)
	)


def _check_shift_types(rows):
	for st in frappe.get_all(
		"Shift Type",
		fields=[
			"name",
			"enable_auto_attendance",
			"working_hours_calculation_based_on",
			"process_attendance_after",
		],
	):
		if not st.enable_auto_attendance:
			rows.append(
				_row(
					"Advertencia",
					_("Turno · Auto Attendance"),
					st.name,
					_("desactivada"),
					_("activar si el turno debe generar asistencia"),
					_("Válido si este turno NO usa generación automática."),
				)
			)
		if st.working_hours_calculation_based_on == "First Check-in and Last Check-out":
			rows.append(
				_row(
					"Advertencia",
					_("Turno · Cálculo de horas"),
					st.name,
					"First Check-in and Last Check-out",
					_("Every Valid Check-in and Check-out (si la jornada tiene comida)"),
					_("First/Last incluye la pausa de comida; válido solo en jornadas sin pausa."),
				)
			)
		if (
			st.process_attendance_after
			and date_diff(nowdate(), getdate(st.process_attendance_after)) > _PROCESS_AFTER_DIAS
		):
			rows.append(
				_row(
					"Advertencia",
					_("Turno · process_attendance_after"),
					st.name,
					str(st.process_attendance_after),
					_("fecha reciente para evitar relleno histórico"),
					_("Fecha antigua: al activar Auto Attendance puede generar Ausencias históricas."),
				)
			)


def _check_users_timezone(rows):
	for u in frappe.get_all(
		"User",
		filters=[["enabled", "=", 1], ["time_zone", "not in", ["", MX_TZ]]],
		fields=["name", "time_zone"],
	):
		if not u.time_zone:
			continue  # vacío = hereda la global (MX); no es incidencia
		rows.append(
			_row(
				"Advertencia",
				_("Usuario · Zona horaria"),
				u.name,
				u.time_zone,
				MX_TZ,
				_("Afecta cómo ve/captura horas; corregir si opera asistencia (no se cambia aquí)."),
			)
		)


def _check_company_settings(rows):
	for company in frappe.get_all("Company", pluck="name"):
		s = frappe.db.get_value(
			"MX Attendance Settings",
			{"company": company},
			["name", "alerta_activa", "responsable_rrhh"],
			as_dict=True,
		)
		if not s:
			rows.append(
				_row(
					"Advertencia",
					_("Empresa · Config de alertas"),
					company,
					_("sin MX Attendance Settings"),
					_("crear configuración si usa alertas de jornada abierta"),
					_("Sin configuración, no se envían alertas para esta empresa."),
				)
			)
		elif s.alerta_activa and not s.responsable_rrhh:
			rows.append(
				_row(
					"Error",
					_("Empresa · Config de alertas"),
					company,
					_("alertas activas sin Responsable de RR. HH."),
					_("asignar Responsable de RR. HH."),
					_("Con alertas activas pero sin responsable, no se envía ninguna alerta."),
				)
			)


def _check_open_journeys(rows):
	"""Jornadas abiertas pendientes (IN sin OUT con turno). Reutiliza la detección de alertas (read-only)."""
	try:
		from hrms_mexico import alerts

		abiertas = alerts._find_open_journeys(now_datetime())
	except Exception:
		return
	pendientes = [j for j in abiertas if not alerts._is_regularized(j["employee"], j["date"])]
	if pendientes:
		rows.append(
			_row(
				"Advertencia",
				_("Jornadas abiertas"),
				_("{0} pendiente(s)").format(len(pendientes)),
				_("entrada sin salida con turno"),
				_("regularizar mediante Attendance Request"),
				_("Detectadas por el mecanismo de alertas; nunca se inventa una salida."),
			)
		)


def _row(tipo, area, registro, actual, recomendado, detalle):
	return {
		"tipo": tipo,
		"area": area,
		"registro": registro,
		"actual": actual,
		"recomendado": recomendado,
		"detalle": detalle,
	}
