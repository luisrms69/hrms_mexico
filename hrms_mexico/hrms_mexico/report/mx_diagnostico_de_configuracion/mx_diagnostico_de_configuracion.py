# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Script Report de SOLO LECTURA: diagnóstico operativo de asistencia (HRMS México) para RR. HH.

Reescrito para ser comprensible: agrupa los hallazgos por **tema**, con **semáforo** y tarjetas de
resumen, y para cada incidencia explica **Problema · Consecuencia · Qué hacer · Dónde** en lenguaje
común. No modifica nada, no crea DocTypes ni Workspaces y no ejecuta correcciones.

Distingue severidades reales: **error** (impide operar), **incompleto** (configurado a medias),
**deshabilitado** (apagado; puede ser válido), **advertencia** (atención, no bloquea), **correcto**, y
**sin verificar** (información que no puede comprobarse desde la aplicación, p. ej. si el worker del
servidor está vivo). No afirma que el procesamiento funciona solo porque el ajuste esté habilitado.
"""

import frappe
from frappe import _
from frappe.utils import date_diff, getdate, now_datetime, nowdate
from frappe.utils.scheduler import is_scheduler_inactive

MX_TZ = "America/Mexico_City"
_PROCESS_AFTER_DIAS = 60  # antigüedad a partir de la cual process_attendance_after merece revisión

# Severidades → etiqueta visible + indicador de color (Frappe report_summary / badges)
SEV = {
	"error": ("🔴 Error", "Red"),
	"incompleto": ("🟠 Incompleto", "Orange"),
	"advertencia": ("🟠 Advertencia", "Orange"),
	"deshabilitado": ("⚫ Deshabilitado", "Gray"),
	"ok": ("🟢 Correcto", "Green"),
	"sin_verificar": ("⚪ Sin verificar", "Blue"),
}
_BLOQUEAN = {"error", "incompleto"}


def execute(filters=None):
	findings = _collect()
	columns = _columns()
	data = [_as_row(f) for f in findings]
	message = _header_html(findings)
	report_summary = _summary(findings)
	return columns, data, message, None, report_summary


# ------------------------------------------------------------------ presentación
def _columns():
	return [
		{"label": _("Tema"), "fieldname": "tema", "fieldtype": "Data", "width": 230},
		{"label": _("Estado"), "fieldname": "estado", "fieldtype": "Data", "width": 130},
		{"label": _("Problema"), "fieldname": "problema", "fieldtype": "Data", "width": 300},
		{"label": _("Consecuencia"), "fieldname": "consecuencia", "fieldtype": "Data", "width": 300},
		{"label": _("Qué hacer"), "fieldname": "accion", "fieldtype": "Data", "width": 320},
		{"label": _("Dónde se corrige"), "fieldname": "donde", "fieldtype": "Data", "width": 230},
	]


def _as_row(f):
	etiqueta, _color = SEV[f["sev"]]
	return {
		"tema": f["tema"],
		"estado": etiqueta,
		"problema": f["problema"],
		"consecuencia": f.get("consecuencia", ""),
		"accion": f.get("accion", ""),
		"donde": f.get("donde", ""),
	}


def _summary(findings):
	errores = sum(1 for f in findings if f["sev"] == "error")
	incompletos = sum(1 for f in findings if f["sev"] == "incompleto")
	advert = sum(1 for f in findings if f["sev"] == "advertencia")
	ok = sum(1 for f in findings if f["sev"] == "ok")
	if errores or incompletos:
		general = (_("No puede operar"), "Red")
	elif advert:
		general = (_("Opera con observaciones"), "Orange")
	else:
		general = (_("Listo para operar"), "Green")
	return [
		{"label": _("Estado general"), "value": general[0], "indicator": general[1], "datatype": "Data"},
		{
			"label": _("Errores / incompletos"),
			"value": errores + incompletos,
			"indicator": "Red",
			"datatype": "Int",
		},
		{"label": _("Advertencias"), "value": advert, "indicator": "Orange", "datatype": "Int"},
		{"label": _("Correctos"), "value": ok, "indicator": "Green", "datatype": "Int"},
	]


def _header_html(findings):
	bloqueantes = [f for f in findings if f["sev"] in _BLOQUEAN]
	if bloqueantes:
		color, titulo, sub = (
			"#b94a48",
			_("🔴 El sistema NO puede operar automáticamente"),
			_("Hay {0} punto(s) que impiden generar asistencia o alertas. Revíselos abajo.").format(
				len(bloqueantes)
			),
		)
	elif any(f["sev"] == "advertencia" for f in findings):
		color, titulo, sub = (
			"#f0ad4e",
			_("🟠 El sistema opera, con observaciones"),
			_("No hay bloqueos, pero hay puntos que conviene atender."),
		)
	else:
		color, titulo, sub = (
			"#5cb85c",
			_("🟢 Configuración lista para operar"),
			_("Sin incidencias detectadas."),
		)
	return f"""
	<div style="border-left:6px solid {color};padding:10px 14px;margin:6px 0;background:#fafafa">
	  <div style="font-size:15px;font-weight:600">{titulo}</div>
	  <div style="color:#666;margin-top:3px">{sub}</div>
	  <div style="color:#888;margin-top:6px;font-size:12px">
	    {_("Leyenda")}: 🔴 {_("impide operar")} · 🟠 {_("incompleto/atención")} · ⚫ {_("deshabilitado (puede ser válido)")}
	    · 🟢 {_("correcto")} · ⚪ {_("no verificable desde esta pantalla (servidor)")}.
	  </div>
	</div>"""


def _f(tema, sev, problema, consecuencia="", accion="", donde=""):
	return {
		"tema": tema,
		"sev": sev,
		"problema": problema,
		"consecuencia": consecuencia,
		"accion": accion,
		"donde": donde,
	}


# ------------------------------------------------------------------ recolección por tema
def _collect():
	rows = []
	rows += _tema_procesamiento()
	rows += _tema_turnos()
	rows += _tema_alertas()
	rows += _tema_empleados()
	rows += _tema_permisos()
	return rows


def _tema_procesamiento():
	T = _("1. Procesamiento automático de asistencia")
	out = []
	if is_scheduler_inactive():
		out.append(
			_f(
				T,
				"error",
				_("El procesamiento automático está DETENIDO."),
				_("No se generan asistencias ni se envían alertas, aunque los empleados marquen."),
				_("Solicitar a soporte habilitar el procesamiento automático (scheduler) del sitio."),
				_("Servidor — no se activa desde esta pantalla."),
			)
		)
	else:
		out.append(
			_f(
				T,
				"ok",
				_("El procesamiento automático está habilitado."),
				_("Las tareas programadas pueden ejecutarse."),
				donde=_("Ajustes del sistema."),
			)
		)
	# Lo que NO puede comprobarse desde la app.
	out.append(
		_f(
			T,
			"sin_verificar",
			_("Si el servidor está realmente ejecutando las tareas en este momento."),
			_(
				"El ajuste puede estar habilitado y aun así el servidor no procesar (requiere revisión de soporte)."
			),
			_("Pedir a soporte confirmar el estado del 'worker'/scheduler y la última ejecución."),
			_("Servidor."),
		)
	)
	return out


def _tema_turnos():
	T = _("2. Turnos y marcajes")
	out = []
	for st in frappe.get_all(
		"Shift Type",
		fields=[
			"name",
			"enable_auto_attendance",
			"last_sync_of_checkin",
			"auto_update_last_sync",
			"process_attendance_after",
		],
	):
		donde = _("Turno: {0}").format(st.name)
		if not st.enable_auto_attendance:
			out.append(
				_f(
					T,
					"deshabilitado",
					_("Turno «{0}»: asistencia automática desactivada.").format(st.name),
					_("Los marcajes de este turno no generan asistencia automáticamente."),
					_("Activar «Habilitar asistencia automática» si este turno debe generar asistencia."),
					donde,
				)
			)
			continue
		# Activada: verificar que esté COMPLETA para poder procesar.
		if not st.last_sync_of_checkin:
			out.append(
				_f(
					T,
					"incompleto",
					_("Turno «{0}»: asistencia automática activada pero sin sincronización inicial.").format(
						st.name
					),
					_(
						"Aunque la casilla está activada, este turno NO genera asistencia hasta fijar la sincronización."
					),
					_(
						"Fijar «Última sincronización de marcajes» o activar «Actualizar última sincronización automáticamente»."
					),
					donde,
				)
			)
		else:
			out.append(
				_f(
					T,
					"ok",
					_("Turno «{0}»: asistencia automática activada y sincronizada.").format(st.name),
					donde=donde,
				)
			)
		if (
			st.process_attendance_after
			and date_diff(nowdate(), getdate(st.process_attendance_after)) > _PROCESS_AFTER_DIAS
		):
			out.append(
				_f(
					T,
					"advertencia",
					_("Turno «{0}»: «Procesar asistencia desde» es una fecha antigua ({1}).").format(
						st.name, st.process_attendance_after
					),
					_("Al procesar, podría marcar AUSENCIAS de fechas históricas no deseadas."),
					_("Ajustar «Procesar asistencia desde» a la fecha de inicio real del periodo."),
					donde,
				)
			)
	return out


def _tema_alertas():
	T = _("3. Alertas y comunicaciones")
	out = []
	for company in frappe.get_all("Company", pluck="name"):
		s = frappe.db.get_value(
			"MX Attendance Settings",
			{"company": company},
			[
				"name",
				"alerta_activa",
				"responsable_rrhh",
				"plantilla_aviso",
				"plantilla_escalamiento",
				"aviso_ausencia_activa",
				"ausencia_escalamiento_activo",
				"horas_escalamiento",
				"plantilla_ausencia",
				"aviso_omision_entrada_activa",
				"omision_escalamiento_activo",
				"plantilla_omision",
			],
			as_dict=True,
		)
		donde = _("MX Attendance Settings — {0}").format(company)
		if not s:
			out.append(
				_f(
					T,
					"advertencia",
					_("Empresa «{0}»: sin configuración de alertas.").format(company),
					_("No se preparan alertas de asistencia para esta empresa."),
					_("Crear «MX Attendance Settings» si esta empresa usa alertas."),
					donde,
				)
			)
			continue
		if s.alerta_activa and not s.responsable_rrhh:
			out.append(
				_f(
					T,
					"error",
					_("Empresa «{0}»: alertas activas SIN responsable de RR. HH.").format(company),
					_("Con alertas activas pero sin responsable, no se prepara ni envía ninguna alerta."),
					_("Asignar «Responsable de RR. HH.»."),
					donde,
				)
			)
		elif s.alerta_activa:
			out.append(
				_f(T, "ok", _("Empresa «{0}»: alertas activas con responsable.").format(company), donde=donde)
			)
		else:
			out.append(
				_f(
					T,
					"deshabilitado",
					_("Empresa «{0}»: alertas desactivadas.").format(company),
					_("No se preparan avisos de salida olvidada ni de llegada tarde."),
					_("Activar «Alertas activas» si se desean las comunicaciones."),
					donde,
				)
			)
		# Aviso de AUSENCIA TOTAL (independiente de las demás alertas; apagado por defecto).
		if s.aviso_ausencia_activa and not s.responsable_rrhh:
			out.append(
				_f(
					T,
					"error",
					_("Empresa «{0}»: aviso de ausencia total activo SIN responsable de RR. HH.").format(
						company
					),
					_(
						"Con el aviso de ausencia activo pero sin responsable, no se prepara ni envía ninguno."
					),
					_("Asignar «Responsable de RR. HH.» o desactivar «Aviso de ausencia total activo»."),
					donde,
				)
			)
		elif s.aviso_ausencia_activa:
			out.append(
				_f(
					T,
					"ok",
					_("Empresa «{0}»: aviso de ausencia total activo con responsable.").format(company),
					donde=donde,
				)
			)
			# Escalamiento de ausencia activo pero sin horas para escalar → incompleto.
			if s.ausencia_escalamiento_activo and not s.horas_escalamiento:
				out.append(
					_f(
						T,
						"incompleto",
						_("Empresa «{0}»: escalamiento de ausencia activo sin «Horas para escalar».").format(
							company
						),
						_("El escalamiento no se dispararía por falta del umbral de horas."),
						_("Fijar «Horas para escalar» (> 0) o desactivar el escalamiento de ausencia."),
						donde,
					)
				)
		else:
			out.append(
				_f(
					T,
					"deshabilitado",
					_("Empresa «{0}»: aviso de ausencia total desactivado.").format(company),
					_("No se preparan avisos por ausencia total (día laborable con turno y sin marcaje)."),
					_(
						"Activar «Aviso de ausencia total activo» cuando se autorice su uso (apagado por defecto)."
					),
					donde,
				)
			)
		# Aviso de OMISIÓN DE ENTRADA (intra-día; independiente; apagado por defecto).
		if s.aviso_omision_entrada_activa and not s.responsable_rrhh:
			out.append(
				_f(
					T,
					"error",
					_("Empresa «{0}»: aviso de omisión de entrada activo SIN responsable de RR. HH.").format(
						company
					),
					_("Con el aviso de omisión activo pero sin responsable, no se prepara ni envía ninguno."),
					_("Asignar «Responsable de RR. HH.» o desactivar «Aviso de omisión de entrada activo»."),
					donde,
				)
			)
		elif s.aviso_omision_entrada_activa:
			out.append(
				_f(
					T,
					"ok",
					_("Empresa «{0}»: aviso de omisión de entrada activo con responsable.").format(company),
					donde=donde,
				)
			)
			if s.omision_escalamiento_activo and not s.horas_escalamiento:
				out.append(
					_f(
						T,
						"incompleto",
						_("Empresa «{0}»: escalamiento de omisión activo sin «Horas para escalar».").format(
							company
						),
						_("El escalamiento no se dispararía por falta del umbral de horas."),
						_("Fijar «Horas para escalar» (> 0) o desactivar el escalamiento de omisión."),
						donde,
					)
				)
		else:
			out.append(
				_f(
					T,
					"deshabilitado",
					_("Empresa «{0}»: aviso de omisión de entrada desactivado.").format(company),
					_(
						"No se preparan avisos por omisión de entrada (turno iniciado sin registro de entrada)."
					),
					_(
						"Activar «Aviso de omisión de entrada activo» cuando se autorice su uso (apagado por defecto)."
					),
					donde,
				)
			)
		# Plantillas referenciadas pero inexistentes → advertencia (usaría el mensaje por defecto).
		for campo, tpl in (
			("aviso", s.plantilla_aviso),
			("escalamiento", s.plantilla_escalamiento),
			("ausencia total", s.plantilla_ausencia),
			("omisión de entrada", s.plantilla_omision),
		):
			if tpl and not frappe.db.exists("Email Template", tpl):
				out.append(
					_f(
						T,
						"advertencia",
						_("Empresa «{0}»: la plantilla de {1} «{2}» no existe.").format(company, campo, tpl),
						_("Se usaría el mensaje por defecto del sistema en lugar de la plantilla."),
						_("Crear la Email Template o corregir la referencia."),
						donde,
					)
				)
	# Jornadas abiertas pendientes (reutiliza la detección de alertas, solo lectura).
	try:
		from hrms_mexico import alerts

		pendientes = [
			j
			for j in alerts._find_open_journeys(now_datetime())
			if not alerts._is_regularized(j["employee"], j["date"])
		]
		if pendientes:
			out.append(
				_f(
					T,
					"advertencia",
					_("{0} jornada(s) abierta(s) pendiente(s) (entrada sin salida).").format(len(pendientes)),
					_("Generan avisos de salida olvidada mientras no se regularicen."),
					_("Regularizar mediante Attendance Request (nunca se inventa una salida)."),
					_("Attendance Request."),
				)
			)
	except Exception:
		pass
	return out


def _tema_empleados():
	T = _("4. Empleados sin configuración suficiente")
	out = []
	# Empleados activos con usuario pero sin turno (default_shift) → si marcan, no se resuelve turno.
	emps = frappe.get_all(
		"Employee",
		filters={"status": "Active"},
		fields=["name", "employee_name", "user_id", "default_shift"],
	)
	sin_turno = []
	for e in emps:
		if not e.user_id:
			continue
		if e.default_shift:
			continue
		# ¿tiene alguna Shift Assignment activa? (si sí, no es incidencia)
		if frappe.db.exists("Shift Assignment", {"employee": e.name, "status": "Active", "docstatus": 1}):
			continue
		sin_turno.append(e.employee_name or e.name)
	if sin_turno:
		muestra = ", ".join(sin_turno[:8]) + (" …" if len(sin_turno) > 8 else "")
		out.append(
			_f(
				T,
				"advertencia",
				_("{0} empleado(s) activo(s) con usuario pero sin turno: {1}").format(
					len(sin_turno), muestra
				),
				_(
					"Si marcan asistencia, no se resolverá su turno y no se generará asistencia ni llegada tarde."
				),
				_("Asignar «Turno por defecto» en el empleado o crear una Asignación de Turno."),
				_("Empleado > Turno por defecto / Shift Assignment."),
			)
		)
	else:
		out.append(
			_f(T, "ok", _("Todos los empleados activos con usuario tienen turno."), donde=_("Empleado."))
		)
	return out


def _tema_permisos():
	T = _("5. Permisos y responsables")
	out = []
	# Responsables de RR. HH. referenciados que no tengan el rol HR Manager → advertencia.
	responsables = set(frappe.get_all("MX Attendance Settings", pluck="responsable_rrhh") or [])
	for user in [u for u in responsables if u]:
		roles = set(frappe.get_roles(user))
		if "HR Manager" not in roles:
			out.append(
				_f(
					T,
					"advertencia",
					_("El responsable «{0}» no tiene el rol «HR Manager».").format(user),
					_("Podría no ver ni aprobar las solicitudes/alertas de asistencia."),
					_("Asignar el rol «HR Manager» (y «HR User» si administra turnos)."),
					_("Usuario > Roles."),
				)
			)
	if not out:
		out.append(_f(T, "ok", _("Responsables de RR. HH. con rol adecuado."), donde=_("Usuario > Roles.")))
	return out
