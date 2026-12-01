# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Regularización y rectificación de asistencia sobre `Attendance Request` nativo (ADR-0005/0009).

Se reutiliza el DocType nativo `Attendance Request` (submittable; el *submit* nativo es la aprobación
de RR. HH.). `hrms_mexico` añade por Custom Fields la categoría MX, los minutos reconocidos, la
evidencia, el autorizador y —para R8— el vínculo de rectificación, aplicando reglas por hooks y una
subclase, **sin** modificar el core ni los `Employee Checkin`:

- **Una fecha por solicitud** cuando es una regularización MX.
- **Autorizador** al aprobar (submit).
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


def _is_mx_regularization(doc) -> bool:
	return bool(doc.get("custom_mx_categoria"))


# --------------------------------------------------------------------------- doc_events


def validate(doc, method=None):
	"""Reglas MX: una fecha, rectificación válida y prohibición de fechas cerradas."""
	_validate_una_fecha_mx(doc)
	_validate_rectificacion(doc)
	_bloquear_fechas_cerradas(doc)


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
		["docstatus", "employee", "from_date", "to_date", "custom_mx_categoria"],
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
	if not original.custom_mx_categoria:
		frappe.throw(_("Solo se rectifican regularizaciones MX (con categoría)."), title=_("Rectificación"))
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
	"""Registra autorizador (regularización) y responsable de la rectificación."""
	if _is_mx_regularization(doc) and not doc.get("custom_mx_autorizador"):
		doc.custom_mx_autorizador = frappe.session.user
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
