# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Alertas de asistencia MX — salida olvidada (F01), llegada tarde, ausencia total y omisión de entrada.

**Canal:** correo electrónico nativo de Frappe (`frappe.sendmail`, `now=False`), que **prepara** la fila
en `Email Queue` (verificable) y respeta el bloqueo de envío (`mute_emails`): bajo bloqueo la fila queda
en estado *Not Sent* y no se envía. **No** se usa `Notification Log` como canal. **Cadencia:** job cada
**5 minutos** (ver `hooks.scheduler_events`).

**F01 — salida olvidada:** jornadas con **IN sin OUT** cuyo turno ya terminó más una **tolerancia**
configurable; avisa al empleado y al responsable de RR. HH. (y opcionalmente a supervisor/usuario
adicional), con **escalamiento** si no se atiende. **No** crea OUT ficticios, **no** modifica
`Employee Checkin`, **no** presume ausencias y **no** toca la PWA.

**Llegada tarde:** primera entrada posterior al inicio del turno más `late_entry_grace_period` (tolerancia
**nativa** del `Shift Type`; sin parámetros duplicados), solo en turnos con `enable_late_entry_marking`.
Un único aviso por marcaje (sin escalamiento); mismos destinatarios que el aviso F01. Distingue
**llegada tarde** (hay marcaje de entrada tardío) de **falta de entrada** (sin marcaje), que **no** se
implementa en esta etapa por requerir una definición funcional distinta.

**Ausencia total:** consume la asistencia **nativa** (`Attendance` con `status="Absent"`, `docstatus=1`),
que la auto-asistencia nativa crea en días laborables con turno y **sin ningún marcaje**, respetando
festivos (no se marca) y permisos (quedan "On Leave"). No re-deriva turnos/descansos/festivos: delega en
el nativo. Avisa a RR. HH. (y, opcional, supervisor/usuario adicional/empleado), con escalamiento
opcional. Dedup por **clave natural** empleado+fecha+turno, que sobrevive a la cancelación/regeneración
de la `Attendance`. Independiente de las demás alertas (`aviso_ausencia_activa`).

**Omisión de entrada:** aviso **intra-día** cuando el **inicio de turno + tolerancia** (configurable,
`omision_tolerancia_minutos`, independiente de la llegada tarde) ya pasó y el empleado **no** ha registrado
entrada. Enumera turnos con la API nativa (`get_assigned_employees`/`get_employee_shift`), excluye festivos
(`should_mark_attendance`), descansos (sin turno), permisos aprobados y regularizaciones. **No** crea
marcajes. Dedup por clave natural con sellos **independientes** de la ausencia
(`omision_entrada_avisada_el`); si el empleado marca su entrada deja de ser candidato (el escalamiento no
continúa). Distinta de la **llegada tarde** (sí hubo marcaje) y de la **ausencia total** (fin de día). La
omisión y la ausencia pueden generarse el mismo día (incidencias distintas). Apagada por defecto
(`aviso_omision_entrada_activa`).

Dedup/escalamiento: control estructurado **`MX Attendance Alert`** (una fila por marcaje, `employee_checkin`
único). La unicidad a nivel BD + un bloqueo `for_update` serializan corridas concurrentes; el **envío y el
sello van en la MISMA transacción del job**, así que una interrupción antes del commit revierte ambos
(encolado y sello) y el siguiente ciclo reintenta sin duplicar. Configuración y plantillas:
`MX Attendance Settings`, **una por empresa**.

Respeta turnos nocturnos (usa el `shift_end` real), descansos / jornadas sin turno (sin `shift_end` → no
se evalúan) y jornadas aún dentro de turno (todavía no vence la tolerancia).
"""

from datetime import datetime, timedelta

import frappe
from frappe.utils import add_to_date, get_datetime, get_time, getdate, now_datetime

from hrms_mexico.hrms_mexico.doctype.mx_attendance_summary.mx_attendance_summary import MXAttendanceSummary
from hrms_mexico.recognition import MX_REGULARIZATION_REASONS

# Ventana de búsqueda de incidencias recientes. 14 días (antes 3) para tolerar interrupciones del
# scheduler sin perder jornadas abiertas: el dedup por marcaje (`MX Attendance Alert` único) y el
# respeto a regularizaciones evitan re-avisar lo ya atendido o resuelto.
_LOOKBACK_DAYS = 14
# Antigüedad (horas tras el vencimiento del aviso) a partir de la cual una jornada abierta se considera
# ATRASADA: recuperada mucho después de su ventana (p. ej. tras una interrupción del scheduler). Las
# atrasadas se registran e informan UNA vez a RR. HH., SIN aviso urgente al empleado ni escalamiento.
# 24 h = el nudge al empleado del mismo día sigue siendo útil (catch-up normal); a partir de ahí, es
# backlog solo-informativo. Valor ajustable (decisión reversible).
_BACKLOG_AFTER_HOURS = 24
_DEFAULT_TEMPLATES = {
	"aviso": "MX Aviso Jornada Abierta",
	"escalamiento": "MX Escalamiento Jornada Abierta",
	"turno_siguiente": "MX Aviso Jornada Abierta",  # reutiliza la plantilla de aviso
	"llegada_tarde": None,  # opcional: settings.plantilla_llegada_tarde; si no, mensaje por defecto
	"atrasada": None,  # opcional: settings.plantilla_historica; si no, mensaje por defecto (RR. HH.)
	"ausencia": None,  # opcional: settings.plantilla_ausencia; si no, mensaje por defecto (RR. HH.)
	"omision": None,  # opcional: settings.plantilla_omision; si no, mensaje por defecto
}
# Ventana (días) de la omisión de entrada: nudge intra-día; una ventana corta evita re-avisar días
# ya elapsados (eso lo cubre la ausencia total). El dedup por clave natural impide repetir.
_MISSING_LOOKBACK_DAYS = 1


def check_open_journeys(as_of=None):
	"""Entrada del scheduler (cada 5 min). Procesa avisos y escalamientos **por empresa**.

	Incidencias **vigentes** (dentro de `_BACKLOG_AFTER_HOURS` tras el vencimiento): flujo normal
	(empleado + RR. HH., escalamiento). Incidencias **atrasadas** (recuperadas más tarde, p. ej. tras una
	interrupción del scheduler): informe único a RR. HH., sin aviso urgente al empleado ni escalamiento.

	La configuración es una por empresa (`MX Attendance Settings` con `company`), resuelta por
	`Employee.company`. Nunca se usan destinatarios de otra empresa; si falta la configuración de una
	empresa, se registra y se omite (sin detener el scheduler)."""
	as_of = get_datetime(as_of or now_datetime())

	# Regularizada (Attendance Request MX aprobado) → deja de considerarse abierta (no se alerta).
	unresolved = [j for j in _find_open_journeys(as_of) if not _is_regularized(j["employee"], j["date"])]

	cache: dict = {}
	for j in unresolved:
		settings = _settings_for(j["company"], cache)
		if settings is None:
			frappe.logger("hrms_mexico").warning(
				f"MX Attendance Settings: falta configuración para la empresa {j['company']}; se omite la alerta."
			)
			continue
		if not settings.alerta_activa:
			continue
		# Precaución: sin responsable de RR. HH. no se envía (ni se falla); la config lo exige en el form.
		if not settings.responsable_rrhh:
			frappe.logger("hrms_mexico").warning(
				f"MX Attendance Settings ({j['company']}): sin 'Responsable de RR. HH.'; se omite el envío."
			)
			continue
		cutoff = get_datetime(j["shift_end"]) + timedelta(minutes=int(settings.tolerancia_minutos or 0))
		# Incidencia ATRASADA (recuperada mucho después de su ventana): informe único a RR. HH.,
		# SIN aviso urgente al empleado ni escalamiento. No se trata como si acabara de ocurrir.
		if as_of > cutoff + timedelta(hours=_BACKLOG_AFTER_HOURS):
			_process_backlog(settings, j, as_of)
			continue
		# Aviso INMEDIATO a RR. HH. si ya inició el siguiente turno del empleado y la jornada anterior
		# sigue abierta (independiente de la tolerancia/escalamiento).
		_maybe_alert_next_shift(settings, j, as_of)
		# Aviso/escalamiento solo tras fin de turno + tolerancia de ESA empresa (antes, jornada abierta
		# legítima). El umbral de escalamiento (mayor) lo evalúa `_process_journey`.
		if as_of < cutoff:
			continue
		_process_journey(settings, j, as_of)


def check_late_arrivals(as_of=None):
	"""Entrada del scheduler (cada 5 min). Avisa por **llegada tarde con marcaje real** por empresa.

	Tarde = primera entrada posterior a `shift_start + late_entry_grace_period` (tolerancia **nativa** del
	`Shift Type`), solo en turnos con `enable_late_entry_marking`. Un único aviso por marcaje (sin
	escalamiento); destinatarios = empleado + responsable RR. HH. (+ supervisor si se configuró). Respeta
	regularizaciones aprobadas y omite jornadas sin turno. **No** evalúa la *falta de entrada* (sin marcaje),
	que requiere definición funcional aparte."""
	as_of = get_datetime(as_of or now_datetime())
	cache: dict = {}
	for inc in _find_late_arrivals(as_of):
		if _is_regularized(inc["employee"], inc["date"]):
			continue
		settings = _settings_for(inc["company"], cache)
		if settings is None or not settings.alerta_activa or not settings.responsable_rrhh:
			continue
		_process_late_arrival(settings, inc, as_of)


def _find_late_arrivals(as_of):
	"""Primeras entradas tardías (IN posterior al inicio+tolerancia) en turnos que marcan llegada tarde."""
	start = add_to_date(as_of, days=-_LOOKBACK_DAYS)
	checkins = frappe.get_all(
		"Employee Checkin",
		filters={"time": ("between", [start, as_of])},
		fields=["name", "employee", "time", "log_type", "shift", "shift_start"],
		order_by="employee asc, time asc",
	)
	groups: dict[tuple, list] = {}
	for c in checkins:
		if not c.shift or not c.shift_start:
			continue  # sin turno resuelto → no se evalúa llegada tarde
		day = c.shift_start.date()
		groups.setdefault((c.employee, day, c.shift), []).append(frappe._dict(c))

	shift_cfg: dict = {}
	company_of: dict = {}
	late = []
	for (employee, day, shift), logs in groups.items():
		# Primera entrada de la jornada (determina la llegada); si no hay log_type, el primer marcaje.
		ins = [l for l in logs if (l.log_type or "IN") == "IN"]
		if not ins:
			continue
		first_in = min(ins, key=lambda l: l.time)
		if shift not in shift_cfg:
			shift_cfg[shift] = (
				frappe.db.get_value(
					"Shift Type",
					shift,
					["enable_late_entry_marking", "late_entry_grace_period"],
					as_dict=True,
				)
				or frappe._dict()
			)
		cfg = shift_cfg[shift]
		if not cfg.get("enable_late_entry_marking"):
			continue  # el turno no marca llegada tarde → no se alerta (reusa config nativa)
		threshold = get_datetime(first_in.shift_start) + timedelta(
			minutes=int(cfg.get("late_entry_grace_period") or 0)
		)
		if get_datetime(first_in.time) <= threshold:
			continue  # dentro de tolerancia
		if employee not in company_of:
			company_of[employee] = frappe.db.get_value("Employee", employee, "company")
		late.append(
			{
				"employee": employee,
				"company": company_of[employee],
				"date": day,
				"checkin": first_in.name,
				"in_time": first_in.time,
				"shift": shift,
				"shift_start": first_in.shift_start,
			}
		)
	return late


def _process_late_arrival(settings, inc, as_of):
	"""Aviso único de llegada tarde (sin escalamiento), idempotente por marcaje."""
	alert = _get_or_create_alert(inc["checkin"])
	ya = frappe.db.get_value("MX Attendance Alert", alert.name, "llegada_tarde_aviso_el", for_update=True)
	if ya:
		return
	recipients = _recipients_n0(settings, inc["employee"])
	if not recipients:
		return
	template = settings.plantilla_llegada_tarde or _DEFAULT_TEMPLATES["llegada_tarde"]
	subject, message = _render_message(template, inc, kind="llegada_tarde")
	# Enviar/encolar y SELLAR en la misma transacción (si falla el envío, no sella → reintenta sin duplicar).
	_send_alert(recipients, subject, message, inc["checkin"])
	frappe.db.set_value("MX Attendance Alert", alert.name, "llegada_tarde_aviso_el", as_of)


def check_total_absences(as_of=None):
	"""Entrada del scheduler (cada 5 min). Avisa a RR. HH. por **ausencia total** por empresa.

	Reutiliza la detección **nativa**: consume `Attendance` con `status="Absent"` y `docstatus=1`, que la
	auto-asistencia nativa (`process_auto_attendance`) crea solo en días laborables, con turno asignado,
	**sin ningún marcaje**, respetando festivos (no se marca) y permisos (quedan "On Leave", no "Absent").
	No re-deriva turnos/descansos/festivos: delega en el nativo. Dedup por **clave natural**
	empleado+fecha+turno (sobrevive a cancelación/regeneración de la Attendance). Independiente de las demás
	alertas (`aviso_ausencia_activa`). Escalamiento opcional reutilizando 'Horas para escalar'."""
	as_of = get_datetime(as_of or now_datetime())
	cache: dict = {}
	for inc in _find_total_absences(as_of):
		if _is_regularized(inc["employee"], inc["date"]):
			continue  # regularizada (Attendance Request MX aprobado) → no se avisa
		settings = _settings_for(inc["company"], cache)
		if settings is None or not settings.aviso_ausencia_activa or not settings.responsable_rrhh:
			continue
		_process_absence(settings, inc, as_of)


def _find_total_absences(as_of):
	"""Ausencias totales recientes = `Attendance` nativa status=Absent (docstatus=1) dentro de la ventana."""
	start = add_to_date(as_of, days=-_LOOKBACK_DAYS)
	rows = frappe.get_all(
		"Attendance",
		filters={
			"status": "Absent",
			"docstatus": 1,
			"attendance_date": ("between", [start, as_of]),
		},
		fields=["name", "employee", "attendance_date", "shift", "company"],
	)
	company_of: dict = {}
	out = []
	for a in rows:
		company = a.company
		if not company:
			if a.employee not in company_of:
				company_of[a.employee] = frappe.db.get_value("Employee", a.employee, "company")
			company = company_of[a.employee]
		out.append(
			{
				"employee": a.employee,
				"company": company,
				"date": a.attendance_date,
				"shift": a.shift or None,
				"attendance": a.name,
			}
		)
	return out


def _get_or_create_absence_alert(inc):
	"""Control idempotente de la ausencia por **clave natural** (employee+attendance_date+shift). A
	diferencia de F01, no hay `employee_checkin`; el dedup es por la terna, de modo que la cancelación y
	regeneración de la `Attendance` nativa no re-avisa."""
	key = {"employee": inc["employee"], "attendance_date": inc["date"], "shift": inc["shift"]}
	name = frappe.db.exists("MX Attendance Alert", key)
	if name:
		return frappe.get_doc("MX Attendance Alert", name)
	try:
		return frappe.get_doc(
			{"doctype": "MX Attendance Alert", **key, "attendance": inc["attendance"]}
		).insert(ignore_permissions=True)
	except frappe.exceptions.DuplicateEntryError:
		return frappe.get_doc("MX Attendance Alert", key)


def _recipients_ausencia(settings, employee):
	"""RR. HH. (siempre) + supervisor (si se activó y hay Reports To) + usuario adicional (si se activó) +
	empleado ausente (solo si `ausencia_notificar_empleado`). Dedup por usuario."""
	users = {settings.responsable_rrhh}
	if settings.notificar_supervisor:
		supervisor = frappe.db.get_value("Employee", employee, "reports_to")
		if supervisor:
			users.add(_employee_user(supervisor))
	if settings.notificar_usuario_adicional:
		users.add(settings.usuario_adicional or None)
	if settings.ausencia_notificar_empleado:
		users.add(_employee_user(employee))
	return [u for u in users if u]


def _process_absence(settings, inc, as_of):
	"""Aviso de ausencia (idempotente por clave natural) + escalamiento opcional. Envío y sello en la
	MISMA transacción del job: una interrupción antes del commit revierte ambos y el ciclo reintenta."""
	alert = _get_or_create_absence_alert(inc)
	state = frappe.db.get_value(
		"MX Attendance Alert",
		alert.name,
		["ausencia_avisada_el", "ausencia_escalamiento_el"],
		as_dict=True,
		for_update=True,
	)
	template = settings.plantilla_ausencia or _DEFAULT_TEMPLATES["ausencia"]
	if not state.ausencia_avisada_el:
		recipients = _recipients_ausencia(settings, inc["employee"])
		if not recipients:
			return
		subject, message = _render_message(template, inc, kind="ausencia")
		_send_alert(recipients, subject, message, inc["attendance"], ref_doctype="Attendance")
		frappe.db.set_value("MX Attendance Alert", alert.name, "ausencia_avisada_el", as_of)
		return
	# Escalamiento opcional: solo si sigue sin atenderse tras 'Horas para escalar', una sola vez.
	if not settings.ausencia_escalamiento_activo or state.ausencia_escalamiento_el:
		return
	escalate_at = get_datetime(state.ausencia_avisada_el) + timedelta(
		hours=int(settings.horas_escalamiento or 0)
	)
	if as_of < escalate_at:
		return
	recipients = _recipients_escalation(settings)
	if not recipients:
		return
	subject, message = _render_message(template, inc, kind="ausencia")
	_send_alert(recipients, subject, message, inc["attendance"], ref_doctype="Attendance")
	frappe.db.set_value("MX Attendance Alert", alert.name, "ausencia_escalamiento_el", as_of)


def check_missing_entries(as_of=None):
	"""Entrada del scheduler (cada 5 min). Avisa por **omisión de entrada** por empresa.

	Omisión = día laborable con turno asignado en el que el **inicio de turno + tolerancia** ya pasó y el
	empleado **no ha registrado ninguna entrada**. Es un aviso **intra-día** (el empleado aún puede marcar):
	distinto de la **llegada tarde** (sí hubo marcaje) y de la **ausencia total** (fin de día, vía
	`Attendance=Absent`). Reutiliza la API **nativa** para enumerar turnos (`get_assigned_employees`),
	resolver horarios (`get_employee_shift`, respeta nocturnos) y excluir festivos
	(`should_mark_attendance`); excluye además descansos (sin turno), permisos aprobados y regularizaciones.
	**No** crea marcajes ni altera nada nativo. Dedup por clave natural empleado+fecha+turno, con sellos
	**independientes** de la ausencia (`omision_entrada_avisada_el`). Si el empleado registra su entrada,
	deja de ser candidato → el escalamiento no continúa. Apagada por defecto (`aviso_omision_entrada_activa`)."""
	as_of = get_datetime(as_of or now_datetime())
	cache: dict = {}
	for inc in _find_missing_entries(as_of):
		settings = _settings_for(inc["company"], cache)
		if settings is None or not settings.aviso_omision_entrada_activa or not settings.responsable_rrhh:
			continue
		cutoff = get_datetime(inc["shift_start"]) + timedelta(
			minutes=int(settings.omision_tolerancia_minutos or 0)
		)
		if as_of < cutoff:
			continue  # aún dentro de la tolerancia de omisión
		_process_missing_entry(settings, inc, as_of)


def _find_missing_entries(as_of):
	"""Candidatos de omisión: (empleado, día, turno) con turno asignado, sin entrada registrada, excluyendo
	festivos (nativo), descansos (sin turno), permisos y regularizaciones. Devuelve shift_start/shift_end
	reales (nativos). La tolerancia por empresa se aplica en `check_missing_entries` (no aquí)."""
	from hrms.hr.doctype.shift_assignment.shift_assignment import get_employee_shift

	days = []
	d = getdate(add_to_date(as_of, days=-_MISSING_LOOKBACK_DAYS))
	last = getdate(as_of)
	while d <= last:
		days.append(d)
		d = getdate(add_to_date(d, days=1))

	company_of: dict = {}
	seen: set = set()
	out = []
	for st_name in frappe.get_all("Shift Type", pluck="name"):
		st = frappe.get_cached_doc("Shift Type", st_name)
		start_time = get_time(st.start_time)
		for day in days:
			# Empleados asignados a este turno ese día (Shift Assignment vigente + turno por defecto).
			for emp in st.get_assigned_employees(day, consider_default_shift=True):
				key = (emp, day)
				if key in seen:
					continue  # un empleado tiene un solo turno efectivo por día
				# Resolver el turno REAL del empleado ese día (confirma asignación y da horarios nativos).
				probe = datetime.combine(day, start_time) + timedelta(minutes=1)
				sd = get_employee_shift(emp, probe, consider_default_shift=True)
				if not sd or not sd.get("shift_type") or sd.shift_type.name != st.name:
					continue  # ese día su turno efectivo es otro (o descanso)
				start_dt = sd.get("start_datetime")
				end_dt = sd.get("end_datetime")
				if not start_dt:
					continue
				seen.add(key)
				if not st.should_mark_attendance(emp, str(day)):
					continue  # festivo (exclusión nativa)
				if _is_regularized(emp, day) or _on_approved_leave(emp, day):
					continue  # permiso aprobado / regularización MX
				# ¿Ya registró entrada? Cualquier marcaje dentro de la ventana del turno = NO es omisión.
				if frappe.db.exists(
					"Employee Checkin",
					{"employee": emp, "time": ("between", [sd.get("actual_start") or start_dt, end_dt])},
				):
					continue
				if emp not in company_of:
					company_of[emp] = frappe.db.get_value("Employee", emp, "company")
				out.append(
					{
						"employee": emp,
						"company": company_of[emp],
						"date": day,
						"shift": st.name,
						"shift_start": start_dt,
						"shift_end": end_dt,
						"attendance": None,
					}
				)
	return out


def _on_approved_leave(employee, date):
	"""¿Permiso (Leave Application) aprobado y confirmado que cubre la fecha?"""
	return bool(
		frappe.db.exists(
			"Leave Application",
			{
				"employee": employee,
				"docstatus": 1,
				"status": "Approved",
				"from_date": ("<=", date),
				"to_date": (">=", date),
			},
		)
	)


def _recipients_omision(settings, employee):
	"""RR. HH. (siempre) + supervisor (si se activó y hay Reports To) + usuario adicional (si se activó) +
	empleado (solo si `omision_notificar_empleado`). Dedup por usuario."""
	users = {settings.responsable_rrhh}
	if settings.notificar_supervisor:
		supervisor = frappe.db.get_value("Employee", employee, "reports_to")
		if supervisor:
			users.add(_employee_user(supervisor))
	if settings.notificar_usuario_adicional:
		users.add(settings.usuario_adicional or None)
	if settings.omision_notificar_empleado:
		users.add(_employee_user(employee))
	return [u for u in users if u]


def _process_missing_entry(settings, inc, as_of):
	"""Aviso de omisión (idempotente por clave natural, sello independiente de la ausencia) + escalamiento
	opcional. Envío y sello en la MISMA transacción del job. El escalamiento no continúa si el empleado dejó
	de ser candidato (registró entrada): `_find_missing_entries` ya no lo devuelve."""
	alert = _get_or_create_absence_alert(inc)
	state = frappe.db.get_value(
		"MX Attendance Alert",
		alert.name,
		["omision_entrada_avisada_el", "omision_escalamiento_el"],
		as_dict=True,
		for_update=True,
	)
	template = settings.plantilla_omision or _DEFAULT_TEMPLATES["omision"]
	if not state.omision_entrada_avisada_el:
		recipients = _recipients_omision(settings, inc["employee"])
		if not recipients:
			return
		subject, message = _render_message(template, inc, kind="omision")
		_send_alert(recipients, subject, message, inc["employee"], ref_doctype="Employee")
		frappe.db.set_value("MX Attendance Alert", alert.name, "omision_entrada_avisada_el", as_of)
		return
	if not settings.omision_escalamiento_activo or state.omision_escalamiento_el:
		return
	escalate_at = get_datetime(state.omision_entrada_avisada_el) + timedelta(
		hours=int(settings.horas_escalamiento or 0)
	)
	if as_of < escalate_at:
		return
	recipients = _recipients_escalation(settings)
	if not recipients:
		return
	subject, message = _render_message(template, inc, kind="omision")
	_send_alert(recipients, subject, message, inc["employee"], ref_doctype="Employee")
	frappe.db.set_value("MX Attendance Alert", alert.name, "omision_escalamiento_el", as_of)


def _settings_for(company, cache):
	"""Configuración de alertas de la empresa (una por empresa) o ``None`` si no existe."""
	if company not in cache:
		name = frappe.db.exists("MX Attendance Settings", {"company": company})
		cache[company] = frappe.get_cached_doc("MX Attendance Settings", name) if name else None
	return cache[company]


# ------------------------------------------------------------------ detección
def _find_open_journeys(as_of):
	"""Jornadas con entrada sin salida que tienen turno (`shift_end`). Agrupa como el resumen. Incluye
	empresa (`Employee.company`), hora de entrada y turno para la plantilla."""
	start = add_to_date(as_of, days=-_LOOKBACK_DAYS)
	checkins = frappe.get_all(
		"Employee Checkin",
		filters={"time": ("between", [start, as_of])},
		fields=["name", "employee", "time", "log_type", "shift", "shift_start", "shift_end"],
		order_by="employee asc, time asc",
	)

	groups: dict[tuple, list] = {}
	for c in checkins:
		day = c.shift_start.date() if c.shift_start else get_datetime(c.time).date()
		groups.setdefault((c.employee, day, c.shift or None), []).append(frappe._dict(c))

	company_of: dict = {}
	open_journeys = []
	for (employee, day, shift), logs in groups.items():
		if MXAttendanceSummary._is_complete(logs):
			continue  # jornada cerrada (todos sus pares) → no es olvido de salida
		shift_ends = [l.shift_end for l in logs if l.shift_end]
		if not shift_ends:
			continue  # sin turno (descanso / sin asignación) → no se evalúa
		if employee not in company_of:
			company_of[employee] = frappe.db.get_value("Employee", employee, "company")
		open_journeys.append(
			{
				"employee": employee,
				"company": company_of[employee],
				"date": day,
				"checkin": logs[-1].name,
				"in_time": logs[0].time,
				"shift": shift,
				"shift_end": max(shift_ends),
			}
		)
	return open_journeys


def _is_regularized(employee, date):
	"""¿Existe un Attendance Request MX aprobado que cubra la fecha? MX = el motivo nativo `reason` es uno
	de los motivos de incidencia MX (ya no un Custom Field de categoría)."""
	return bool(
		frappe.db.exists(
			"Attendance Request",
			{
				"employee": employee,
				"docstatus": 1,
				"from_date": ("<=", date),
				"to_date": (">=", date),
				"reason": ("in", list(MX_REGULARIZATION_REASONS)),
			},
		)
	)


# ------------------------------------------------------------------ aviso inmediato: inició el siguiente turno
def _next_shift_started(journey, as_of):
	"""¿Ya inició un turno POSTERIOR del empleado mientras esta jornada sigue abierta?

	Señal **primaria (turno PROGRAMADO, sin requerir un nuevo marcaje):** el turno vigente/anterior a
	`as_of` (resuelto por `get_employee_shift` nativo desde Shift Assignment / turno por defecto) inicia
	**después** del fin de esta jornada → significa que el siguiente turno ya comenzó por calendario.
	Respeta nocturnos (usa `actual_start`), descansos (si el turno más reciente sigue siendo el de la
	jornada, no se dispara) y cambios de turno.

	Señal **secundaria (respaldo):** existe un marcaje de un turno posterior (cuando no hay asignación
	nativa que resolver, p. ej. marcaje con turno manual).
	"""
	shift_end = get_datetime(journey["shift_end"])
	# (a) Turno programado: no depende de un nuevo Check-in.
	try:
		from hrms.hr.doctype.shift_assignment.shift_assignment import get_employee_shift

		sd = get_employee_shift(
			journey["employee"],
			get_datetime(as_of),
			consider_default_shift=True,
			next_shift_direction="reverse",
		)
		start = sd.get("actual_start") if sd else None
		if start and get_datetime(start) > shift_end:
			return True
	except Exception:
		frappe.logger("hrms_mexico").warning(
			f"next_shift: no se pudo resolver el turno programado de {journey['employee']}"
		)
	# (b) Respaldo por evidencia: marcaje de un turno posterior.
	later = frappe.get_all(
		"Employee Checkin",
		filters=[
			["employee", "=", journey["employee"]],
			["shift_start", ">", journey["shift_end"]],
			["shift_start", "<=", as_of],
		],
		limit=1,
	)
	return bool(later)


def _recipients_hr(settings):
	"""Responsables de RR. HH. de la empresa (responsable + usuario adicional si está activado). Dedup."""
	users = {settings.responsable_rrhh}
	if settings.notificar_usuario_adicional:
		users.add(settings.usuario_adicional or None)
	return [u for u in users if u]


def _maybe_alert_next_shift(settings, journey, as_of):
	"""Aviso **inmediato** a RR. HH. cuando inició el siguiente turno y la jornada anterior sigue abierta.

	Independiente del plazo ordinario de tolerancia/escalamiento. Dedup por `aviso_turno_siguiente_el`
	(una sola vez por incidencia). Reutiliza destinatarios, Notification Log y plantilla de aviso. No crea
	OUT ficticio ni toca el `Employee Checkin`.
	"""
	if not _next_shift_started(journey, as_of):
		return
	recipients = _recipients_hr(settings)
	if not recipients:
		return
	alert = _get_or_create_alert(journey["checkin"])
	# Bloqueo de fila: serializa corridas concurrentes sobre ESTA incidencia.
	ya_enviado = frappe.db.get_value(
		"MX Attendance Alert", alert.name, "aviso_turno_siguiente_el", for_update=True
	)
	if ya_enviado:
		return
	template = settings.plantilla_aviso or _DEFAULT_TEMPLATES["turno_siguiente"]
	subject, message = _render_message(template, journey, kind="turno_siguiente")
	# Enviar y SELLAR en la misma transacción (si el envío falla, no sella → reintenta sin duplicar).
	_send_alert(recipients, subject, message, journey["checkin"])
	frappe.db.set_value("MX Attendance Alert", alert.name, "aviso_turno_siguiente_el", as_of)


# ------------------------------------------------------------------ proceso por jornada (idempotente)
def _process_journey(settings, journey, as_of):
	alert = _get_or_create_alert(journey["checkin"])
	# Bloqueo de fila: serializa corridas concurrentes sobre ESTA incidencia (el segundo job espera
	# al commit del primero y luego ve el sello).
	state = frappe.db.get_value(
		"MX Attendance Alert",
		alert.name,
		["aviso_enviado_el", "escalamiento_enviado_el"],
		as_dict=True,
		for_update=True,
	)

	if not state.aviso_enviado_el:
		# Enviar y SELLAR en la misma transacción del job: si se interrumpe antes del commit, ambos se
		# revierten (sin duplicar, sin perder). El sello va DESPUÉS del envío (si el envío falla, no sella).
		_send(settings, journey, kind="aviso")
		frappe.db.set_value("MX Attendance Alert", alert.name, "aviso_enviado_el", as_of)
		return  # N0 en esta corrida; el escalamiento, en una posterior

	if not settings.escalamiento_activo or state.escalamiento_enviado_el:
		return
	escalate_at = (
		get_datetime(journey["shift_end"])
		+ timedelta(minutes=int(settings.tolerancia_minutos or 0))
		+ timedelta(hours=int(settings.horas_escalamiento or 0))
	)
	if as_of < escalate_at:
		return
	_send(settings, journey, kind="escalamiento")
	frappe.db.set_value("MX Attendance Alert", alert.name, "escalamiento_enviado_el", as_of)


def _process_backlog(settings, journey, as_of):
	"""Incidencia ATRASADA (recuperada tras una interrupción): informe ÚNICO a RR. HH., sin aviso
	urgente al empleado ni escalamiento. Sella el control para que el flujo ordinario no la reclasifique
	ni escale. Preserva trazabilidad (`atrasada_informada_el`) y dedup (una fila por marcaje)."""
	alert = _get_or_create_alert(journey["checkin"])
	state = frappe.db.get_value(
		"MX Attendance Alert",
		alert.name,
		["aviso_enviado_el", "atrasada_informada_el"],
		as_dict=True,
		for_update=True,
	)
	if state.aviso_enviado_el or state.atrasada_informada_el:
		return  # ya atendida (como vigente o como atrasada) → no duplicar
	recipients = _recipients_hr(settings)  # SOLO RR. HH. (+ usuario adicional opcional); NUNCA el empleado
	if not recipients:
		return
	# Plantilla propia de RR. HH. para incidencia histórica (NO la ordinaria del empleado): si no se
	# configuró `plantilla_historica`, se usa el mensaje por defecto embebido para RR. HH. (_fallback).
	template = settings.plantilla_historica or _DEFAULT_TEMPLATES["atrasada"]
	subject, message = _render_message(template, journey, kind="atrasada")
	# Enviar/encolar y SELLAR en la misma transacción. Se sellan también `aviso_enviado_el` y
	# `escalamiento_enviado_el` para que el flujo ordinario NO dispare el aviso al empleado ni el
	# escalamiento sobre una incidencia ya vencida.
	_send_alert(recipients, subject, message, journey["checkin"])
	frappe.db.set_value(
		"MX Attendance Alert",
		alert.name,
		{"atrasada_informada_el": as_of, "aviso_enviado_el": as_of, "escalamiento_enviado_el": as_of},
	)


def _get_or_create_alert(checkin):
	"""Devuelve (creando si hace falta) el control de la incidencia. El índice único por `employee_checkin`
	garantiza una sola fila incluso con corridas concurrentes. (Con `autoname=hash`, un duplicado de
	`employee_checkin` lo rechaza el índice único de columna → `UniqueValidationError`, no un choque de
	nombre; se captura y se reutiliza la fila existente.)"""
	name = frappe.db.exists("MX Attendance Alert", {"employee_checkin": checkin})
	if name:
		return frappe.get_doc("MX Attendance Alert", name)
	try:
		return frappe.get_doc({"doctype": "MX Attendance Alert", "employee_checkin": checkin}).insert(
			ignore_permissions=True
		)
	except frappe.exceptions.DuplicateEntryError, frappe.exceptions.UniqueValidationError:
		# Otra corrida concurrente la creó primero: reusar esa fila.
		return frappe.get_doc("MX Attendance Alert", {"employee_checkin": checkin})


# ------------------------------------------------------------------ mensaje (Email Template editable)
def _send(settings, journey, kind):
	if kind == "aviso":
		recipients = _recipients_n0(settings, journey["employee"])
		template = settings.plantilla_aviso or _DEFAULT_TEMPLATES["aviso"]
	else:
		recipients = _recipients_escalation(settings)
		template = settings.plantilla_escalamiento or _DEFAULT_TEMPLATES["escalamiento"]
	subject, message = _render_message(template, journey, kind)
	_send_alert(recipients, subject, message, journey["checkin"])


def _render_message(template_name, journey, kind):
	"""Renderiza asunto y cuerpo desde el Email Template (editable) con los datos de la jornada. Si la
	plantilla no existe, usa un mensaje por defecto embebido (para no fallar)."""
	ctx = _context(journey, kind)
	if template_name and frappe.db.exists("Email Template", template_name):
		et = frappe.get_cached_doc("Email Template", template_name)
		# La plantilla es un Email Template administrado solo por System Manager/HR Manager (no entrada
		# de usuario), el mismo patrón que usa Frappe nativo para Email Templates → no es SSTI explotable.
		subject_tpl = et.subject or ""
		body_tpl = et.response_html or et.response or ""
		subject = frappe.render_template(subject_tpl, ctx)  # nosemgrep
		body = frappe.render_template(body_tpl, ctx)  # nosemgrep
		if subject or body:
			return subject, body
	return _fallback(ctx, kind)


def _context(journey, kind):
	emp = (
		frappe.db.get_value(
			"Employee", journey["employee"], ["employee_name", "employee_number", "company"], as_dict=True
		)
		or frappe._dict()
	)
	if kind == "llegada_tarde":
		motivo = frappe._("Entrada registrada después del inicio del turno (llegada tarde).")
	elif kind == "atrasada":
		motivo = frappe._(
			"Jornada abierta detectada de forma tardía (registro para RR. HH.; no es un aviso urgente)."
		)
	elif kind == "ausencia":
		motivo = frappe._(
			"Día laborable con turno asignado y SIN ningún marcaje (ausencia total según la asistencia nativa)."
		)
	elif kind == "omision":
		motivo = frappe._(
			"Inicio de turno + tolerancia superado y SIN registro de entrada (omisión de entrada; aún puede marcar)."
		)
	else:
		motivo = frappe._("Entrada registrada sin salida tras el fin del turno.")
	return {
		"employee": journey["employee"],
		"employee_name": emp.get("employee_name"),
		"employee_number": emp.get("employee_number"),
		"company": emp.get("company"),
		"in_time": journey.get("in_time"),
		"shift": journey.get("shift"),
		"shift_end": journey.get("shift_end"),
		"shift_start": journey.get("shift_start"),
		"fecha": journey.get("date"),
		"motivo": motivo,
		"instruccion": frappe._(
			"Verifique su marcaje o solicite una regularización mediante Attendance Request."
		),
		"es_escalamiento": kind == "escalamiento",
		"es_llegada_tarde": kind == "llegada_tarde",
		"es_ausencia": kind == "ausencia",
		"es_omision": kind == "omision",
	}


def _fallback(ctx, kind):
	if kind == "llegada_tarde":
		titulo = frappe._("Llegada tarde registrada")
		subject = f"{titulo} — {ctx.get('employee_name') or ''}"
		message = frappe._(
			"Empleado: {0} ({1}). Empresa: {2}. Entrada registrada: {3}. Turno: {4}, inicio esperado: {5}. {6}"
		).format(
			ctx.get("employee_name"),
			ctx.get("employee_number") or "-",
			ctx.get("company"),
			ctx.get("in_time"),
			ctx.get("shift") or "-",
			ctx.get("shift_start"),
			ctx.get("instruccion"),
		)
		return subject, message
	if kind == "atrasada":
		titulo = frappe._("Registro de jornada abierta (recuperada tras interrupción)")
		subject = f"{titulo} — {ctx.get('employee_name') or ''}"
		message = frappe._(
			"Registro para RR. HH. (no urgente). Empleado: {0} ({1}). Empresa: {2}. Entrada: {3}. "
			"Turno: {4}, salida esperada: {5}. Jornada abierta detectada de forma tardía; revise y "
			"regularice mediante Attendance Request si corresponde."
		).format(
			ctx.get("employee_name"),
			ctx.get("employee_number") or "-",
			ctx.get("company"),
			ctx.get("in_time"),
			ctx.get("shift") or "-",
			ctx.get("shift_end"),
		)
		return subject, message
	if kind == "ausencia":
		titulo = frappe._("Ausencia total: día laborable sin ningún marcaje")
		subject = f"{titulo} — {ctx.get('employee_name') or ''}"
		message = frappe._(
			"Aviso a RR. HH. Empleado: {0} ({1}). Empresa: {2}. Fecha: {3}. Turno: {4}. "
			"El día tiene turno asignado y NO se registró ningún marcaje (asistencia nativa = Ausente). "
			"Revise y regularice mediante Attendance Request si corresponde."
		).format(
			ctx.get("employee_name"),
			ctx.get("employee_number") or "-",
			ctx.get("company"),
			ctx.get("fecha"),
			ctx.get("shift") or "-",
		)
		return subject, message
	if kind == "omision":
		titulo = frappe._("Omisión de entrada: turno iniciado sin registro de entrada")
		subject = f"{titulo} — {ctx.get('employee_name') or ''}"
		message = frappe._(
			"Empleado: {0} ({1}). Empresa: {2}. Fecha: {3}. Turno: {4}, inicio esperado: {5}. "
			"Ya pasó el inicio del turno más la tolerancia y no se registró la entrada. {6}"
		).format(
			ctx.get("employee_name"),
			ctx.get("employee_number") or "-",
			ctx.get("company"),
			ctx.get("fecha"),
			ctx.get("shift") or "-",
			ctx.get("shift_start"),
			ctx.get("instruccion"),
		)
		return subject, message
	if kind == "escalamiento":
		titulo = frappe._("Escalamiento: jornada sin salida sin atender")
	elif kind == "turno_siguiente":
		titulo = frappe._("Jornada sin salida: ya inició el siguiente turno del empleado")
	else:
		titulo = frappe._("Jornada sin salida registrada")
	subject = f"{titulo} — {ctx.get('employee_name') or ''}"
	message = frappe._(
		"Empleado: {0} ({1}). Empresa: {2}. Entrada: {3}. Turno: {4}, salida esperada: {5}. {6}"
	).format(
		ctx.get("employee_name"),
		ctx.get("employee_number") or "-",
		ctx.get("company"),
		ctx.get("in_time"),
		ctx.get("shift") or "-",
		ctx.get("shift_end"),
		ctx.get("instruccion"),
	)
	return subject, message


# ------------------------------------------------------------------ destinatarios / entrega
def _employee_user(employee):
	return frappe.db.get_value("Employee", employee, "user_id") or None


def _recipients_n0(settings, employee):
	"""Siempre: empleado + responsable de RR. HH. de la empresa. Opcional: supervisor (si se activó y hay
	Reports To) y un usuario adicional. Dedup por usuario (varios roles → una sola notificación)."""
	users = {_employee_user(employee), settings.responsable_rrhh}
	if settings.notificar_supervisor:
		supervisor = frappe.db.get_value("Employee", employee, "reports_to")
		if supervisor:  # sin Reports To -> se omite, no bloquea las demás
			users.add(_employee_user(supervisor))
	if settings.notificar_usuario_adicional:
		users.add(settings.usuario_adicional or None)
	return [u for u in users if u]


def _recipients_escalation(settings):
	"""Escalamiento: responsable de RR. HH. (siempre) + usuario adicional opcional. Dedup."""
	users = {settings.responsable_rrhh}
	if settings.escalar_usuario_adicional:
		users.add(settings.usuario_escalamiento or None)
	return [u for u in users if u]


def _deliver_email(recipients, subject, message, ref, ref_doctype="Employee Checkin"):
	"""Punto ÚNICO de envío — correo nativo de Frappe.

	`now=False` **prepara** la fila en `Email Queue` (verificable: destinatarios, asunto, estado) y
	**respeta el bloqueo de envío** (`mute_emails`): con el bloqueo activo la fila queda en *Not Sent*
	y no se entrega. Se referencia el documento origen (`Employee Checkin` para jornada abierta / llegada
	tarde; `Attendance` para ausencia total) para trazabilidad. Monkeypatcheable en tests para comprobar
	la **preparación** sin envío real."""
	recipients = [r for r in dict.fromkeys(recipients) if r]  # dedup preservando orden, sin vacíos
	if not recipients:
		return
	frappe.sendmail(
		recipients=recipients,
		subject=subject,
		message=message,
		reference_doctype=ref_doctype,
		reference_name=ref,
		now=False,
	)


def _send_alert(recipients, subject, message, ref, ref_doctype="Employee Checkin"):
	"""Compat: entrega por el canal de correo (`_deliver_email`)."""
	_deliver_email(recipients, subject, message, ref, ref_doctype)
