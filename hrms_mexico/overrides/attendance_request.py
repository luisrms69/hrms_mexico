# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Regularización y rectificación de asistencia sobre `Attendance Request` nativo (ADR-0005/0009).

Se reutiliza el DocType nativo `Attendance Request` (submittable; el *submit* nativo es la aprobación
de RR. HH.). El **motivo** es el campo **nativo** `reason`, ampliado por Customize Form con los motivos
de incidencia MX (`recognition.MX_REGULARIZATION_REASONS`); una solicitud con uno de esos motivos es una
**regularización MX**. `hrms_mexico` añade por Custom Fields solo la evidencia y —para R8— el vínculo de
rectificación (interno), aplicando reglas por hooks y una subclase, **sin** modificar el core ni los
`Employee Checkin`:

- **Una fecha por solicitud** cuando es una regularización MX.
- **Explicación obligatoria** en regularizaciones MX.
- **Aprobador:** trazabilidad **nativa** del Workflow / historial (ya no se usa un Custom Field de autorizador).
- **R7:** ninguna solicitud (ordinaria ni rectificación) puede abarcar fechas de un periodo cerrado.
- **R8 (solo antes del cierre):** una rectificación es una **nueva** `Attendance Request` vinculada a
  la original (`custom_mx_rectifica_a`); la original queda intacta y aprobada. El solapamiento nativo
  se relaja **solo** para esa pareja (subclase `MXAttendanceRequest`), sin debilitar las ordinarias.
  El cambio operativo lo aplica el `on_submit` nativo (re-marca el `Attendance`).
"""

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, format_date, getdate
from hrms.hr.doctype.attendance_request.attendance_request import AttendanceRequest

from hrms_mexico.overrides.attendance import periodo_cerrado
from hrms_mexico.recognition import MX_REGULARIZATION_REASONS


def _is_mx_regularization(doc) -> bool:
	"""Regularización MX = el motivo nativo `reason` es uno de los motivos de incidencia MX."""
	return doc.get("reason") in MX_REGULARIZATION_REASONS


# --------------------------------------------------------------------------- doc_events


def before_validate(doc, method=None):
	"""Autocompletado del formulario simplificado (campos ocultos que el empleado no captura), ANTES de las
	validaciones nativas y del chequeo de obligatorios → no hay obligatorio-oculto que pueda bloquear la UI.

	- `to_date` = `from_date` cuando viene vacío (la solicitud abarca una sola fecha; no se sobreescribe si
	  llega provisto, p. ej. un rango por API no-MX).
	- `shift` = turno asignado al empleado en la fecha (solo regularizaciones MX; mejora la precisión de
	  periodo cerrado/resumen). Solo cuando viene vacío; vía API nativa, sin tocar marcajes.
	"""
	if doc.get("from_date") and not doc.get("to_date"):
		doc.to_date = doc.from_date
	if _is_mx_regularization(doc) and doc.get("from_date") and not doc.get("shift"):
		shift = _scheduled_shift_on(doc.employee, doc.from_date)
		if shift:
			doc.shift = shift


def _scheduled_shift_on(employee, date):
	"""Turno (Shift Type) asignado al empleado en `date`, vía API nativa (`get_employee_shift`), o None."""
	from frappe.utils import get_datetime
	from hrms.hr.doctype.shift_assignment.shift_assignment import get_employee_shift

	sd = get_employee_shift(employee, get_datetime(f"{getdate(date)} 12:00:00"), consider_default_shift=True)
	if sd and sd.get("shift_type"):
		return sd.shift_type.name
	return None


def validate(doc, method=None):
	"""Reglas MX: una fecha, explicación obligatoria, rectificación válida y prohibición de fechas cerradas."""
	_validate_una_fecha_mx(doc)
	_validate_explicacion_mx(doc)
	_validate_rectificacion(doc)
	_bloquear_fechas_cerradas(doc)


def _validate_explicacion_mx(doc):
	"""La regularización MX exige explicación (el `explanation` nativo). Se valida en servidor para que
	aplique por igual en Desk, PWA y API, sin Property Setter sobre el campo nativo."""
	if not _is_mx_regularization(doc):
		return
	if not (doc.get("explanation") or "").strip():
		frappe.throw(
			_("Indique una explicación de la incidencia para la regularización."),
			title=_("Explicación requerida"),
		)


def _validate_una_fecha_mx(doc):
	if not _is_mx_regularization(doc):
		return
	if getdate(doc.from_date) != getdate(doc.to_date):
		frappe.throw(
			_(
				"Una regularización de asistencia (México) abarca una sola fecha: «desde» y «hasta» deben coincidir."
			),
			title=_("Una fecha por solicitud"),
		)


def _bloquear_fechas_cerradas(doc):
	"""R7: ninguna solicitud puede afectar fechas consolidadas en un resumen definitivo.

	Aplica también a las rectificaciones: una fecha cerrada NO se rectifica (ADR-0009)."""
	if not (doc.from_date and doc.to_date):
		return
	for i in range(date_diff(doc.to_date, doc.from_date) + 1):
		fecha = add_days(doc.from_date, i)
		cerrado = periodo_cerrado(doc.employee, fecha, doc.get("shift"))
		if cerrado:
			frappe.throw(
				_(
					"Periodo cerrado: no se puede solicitar ni rectificar asistencia del {0}. Está"
					" consolidado en el resumen definitivo {1}, que no admite cambios ni rectificaciones."
				).format(frappe.bold(format_date(fecha)), frappe.bold(cerrado)),
				title=_("Periodo cerrado"),
			)


def _validate_rectificacion(doc):
	"""Integridad del vínculo `custom_mx_rectifica_a` (R8), sin tocar la solicitud original."""
	rect = doc.get("custom_mx_rectifica_a")
	if not rect:
		return

	if rect == doc.name:
		frappe.throw(_("Una rectificación no puede referenciarse a sí misma."), title=_("Rectificación"))

	original = frappe.db.get_value(
		"Attendance Request",
		rect,
		["docstatus", "employee", "from_date", "to_date", "reason"],
		as_dict=True,
	)
	if not original:
		frappe.throw(_("La solicitud que se rectifica no existe."), title=_("Rectificación"))
	if original.docstatus != 1:
		frappe.throw(_("Solo se rectifica una solicitud aprobada (docstatus=1)."), title=_("Rectificación"))
	if original.employee != doc.employee:
		frappe.throw(
			_("La rectificación debe ser del mismo empleado que la solicitud original."),
			title=_("Rectificación"),
		)
	if original.reason not in MX_REGULARIZATION_REASONS:
		frappe.throw(
			_("Solo se rectifican regularizaciones MX (motivo de incidencia)."), title=_("Rectificación")
		)
	# Evitar rectificaciones contradictorias: una sola rectificación activa por original.
	otra = frappe.db.exists(
		"Attendance Request",
		{
			"custom_mx_rectifica_a": rect,
			"docstatus": ("<", 2),
			"name": ("!=", doc.name or "New Attendance Request"),
		},
	)
	if otra:
		frappe.throw(
			_("Ya existe otra rectificación activa ({0}) para esa solicitud.").format(otra),
			title=_("Rectificación duplicada"),
		)


def before_submit(doc, method=None):
	"""Registra el responsable de la rectificación. El **aprobador** de la solicitud ordinaria queda en la
	trazabilidad **nativa** (Workflow / `Version` / submitter), sin Custom Field de autorizador."""
	if doc.get("custom_mx_rectifica_a") and not doc.get("custom_mx_rectificado_por"):
		doc.custom_mx_rectificado_por = frappe.session.user


# --------------------------------------------------------------------------- override_doctype_class


class MXAttendanceRequest(AttendanceRequest):
	"""Subclase que **solo** relaja el solape cuando la solicitud es una rectificación.

	Para toda solicitud ordinaria (`custom_mx_rectifica_a` vacío) se conserva íntegra la validación
	nativa (`super().validate_request_overlap()`). Para una rectificación, se excluye del chequeo la
	solicitud original referenciada (y solo esa), permitiendo que coexistan la original aprobada y su
	rectificación sin debilitar la regla para las demás.
	"""

	def validate_no_attendance_to_create(self):
		"""Una rectificación MX puede no cambiar el *estatus* del `Attendance` (su efecto son los
		minutos reconocidos, que lee `recognition` de la solicitud vigente). HRMS rechazaría ese
		submit por "no hay asistencia que crear"; se omite **solo** para rectificaciones, conservando
		intacta la validación nativa para las solicitudes ordinarias."""
		if self.get("custom_mx_rectifica_a"):
			return
		return super().validate_no_attendance_to_create()

	def validate_request_overlap(self):
		rect = self.get("custom_mx_rectifica_a")
		if not rect:
			return super().validate_request_overlap()

		if not self.name:
			self.name = "New Attendance Request"

		Request = frappe.qb.DocType("Attendance Request")
		query = (
			frappe.qb.from_(Request)
			.select(Request.name)
			.where(
				(Request.employee == self.employee)
				& (Request.docstatus < 2)
				& (Request.name != self.name)
				& (Request.name != rect)  # excluye la solicitud original que se rectifica
				& (self.to_date >= Request.from_date)
				& (self.from_date <= Request.to_date)
			)
		)
		if self.shift:
			query = query.where(Request.shift == self.shift)

		overlapping = query.run(as_dict=True)
		if overlapping:
			self.throw_overlap_error(overlapping[0].name)
