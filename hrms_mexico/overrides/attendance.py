# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Integridad y cierre de `Attendance` (R4 trazabilidad + R7 periodo cerrado).

Diseño aprobado (ADR-0009):

- **Periodo cerrado = evidencia definitiva.** Si existe un `MX Attendance Summary` confirmado
  (`docstatus=1`) que cubre al empleado+fecha(+turno), ninguna operación ordinaria de la aplicación
  puede crear, modificar, cancelar ni eliminar la `Attendance` de ese periodo. El rechazo ocurre
  **antes** de alterar los datos (no se admite "cambiar y conciliar después").

- **Trazabilidad (R4).** Los cambios por `db_set` (que no dejan `Version`) se registran con un
  `Comment` en la propia `Attendance` (antes→después, usuario, documento de origen). Las
  cancelaciones manuales exigen motivo; las automáticas identifican su documento de origen.

Puntos de intercepción (todos extensiones soportadas de Frappe, sin tocar HRMS):
- `validate`      → crea/actualiza por el camino normal (`save`/`insert`).
- `before_change` → actualiza por `doc.db_set` (document.py llama `before_change` **antes** de escribir).
- `before_cancel` / `on_trash` → cancelación / eliminación.
- `on_change` / `on_cancel` → auditoría (no bloquean).
"""

import frappe
from frappe import _
from frappe.utils import format_date, getdate

# Campos cuya mutación es relevante para auditoría/cumplimiento.
CAMPOS_AUDITADOS = (
	"status",
	"working_hours",
	"docstatus",
	"half_day_status",
	"leave_type",
	"leave_application",
	"attendance_request",
	"in_time",
	"out_time",
	"shift",
)

# Documentos de origen que, cuando están en curso, legitiman una operación automática en cascada.
_ORIGENES = (("attendance_request", "Attendance Request"), ("leave_application", "Leave Application"))


def periodo_cerrado(employee: str, date, shift: str | None = None) -> str | None:
	"""Devuelve el nombre del `MX Attendance Summary` confirmado que cierra (employee, date, shift),
	o ``None`` si el periodo está abierto.

	Reglas de cobertura por turno (coherentes con la consolidación del resumen):
	- Resumen **sin** `shift_type` → cubre todos los turnos del empleado en el periodo.
	- Resumen **con** `shift_type` → cubre solo ese turno.
	- Una `Attendance` sin turno solo la cierra un resumen sin turno.
	"""
	if not (employee and date):
		return None

	Summary = frappe.qb.DocType("MX Attendance Summary")
	q = (
		frappe.qb.from_(Summary)
		.select(Summary.name)
		.where(
			(Summary.employee == employee)
			& (Summary.docstatus == 1)
			& (Summary.period_start <= getdate(date))
			& (Summary.period_end >= getdate(date))
		)
	)
	sin_turno = (Summary.shift_type.isnull()) | (Summary.shift_type == "")
	if shift:
		q = q.where(sin_turno | (Summary.shift_type == shift))
	else:
		q = q.where(sin_turno)

	res = q.limit(1).run(pluck=True)
	return res[0] if res else None


def _es_cascada(doc) -> bool:
	"""¿La operación proviene de un documento de origen actualmente en proceso (submit/cancel)?

	Usa `frappe.flags.currently_saving`, que contiene `(doctype, name)` de los documentos cuyo
	ciclo de guardado/cancelación está en curso (frappe/model/document.py). Permite distinguir una
	cancelación en cascada legítima (p. ej. `Attendance Request.on_cancel`) de una manual directa.
	"""
	actuales = getattr(frappe.flags, "currently_saving", None) or []
	for campo, dt in _ORIGENES:
		name = doc.get(campo)
		if name and (dt, name) in actuales:
			return True
	return False


def _throw_periodo_cerrado(doc, operacion: str):
	cerrado = periodo_cerrado(doc.employee, doc.get("attendance_date"), doc.get("shift"))
	if cerrado:
		frappe.throw(
			_(
				"Periodo cerrado: no se puede {0} la asistencia del {1} para {2}. El periodo está"
				" consolidado en el resumen definitivo {3}, que es evidencia y no admite cambios."
			).format(
				operacion,
				frappe.bold(format_date(doc.get("attendance_date"))),
				frappe.bold(doc.employee),
				frappe.bold(cerrado),
			),
			title=_("Periodo cerrado"),
		)


# --------------------------------------------------------------------------- R7: bloqueos


def guard_write(doc, method=None):
	"""`validate` (save/insert) y `before_change` (db_set): bloquea crear/modificar en periodo cerrado."""
	# En borrador nuevo aún no hay fecha fiable si no se fijó; periodo_cerrado tolera None.
	_throw_periodo_cerrado(doc, _("crear o modificar"))


def guard_cancel(doc, method=None):
	"""`before_cancel`: bloquea cancelar en periodo cerrado y exige motivo en cancelación manual."""
	_throw_periodo_cerrado(doc, _("cancelar"))

	# R4: la cancelación manual (no en cascada de un documento de origen) exige motivo.
	if not _es_cascada(doc):
		motivo = (doc.get("custom_mx_motivo_cancelacion") or "").strip()
		if not motivo:
			frappe.throw(
				_(
					"Indique el motivo en «Motivo de cancelación (MX)» antes de cancelar la asistencia."
					" Las cancelaciones manuales deben quedar justificadas."
				),
				title=_("Motivo requerido"),
			)


def guard_delete(doc, method=None):
	"""`on_trash`: bloquea eliminar en periodo cerrado. (La evidencia de borrado la deja
	`Deleted Document` de forma nativa)."""
	_throw_periodo_cerrado(doc, _("eliminar"))


# --------------------------------------------------------------------------- R4: auditoría


def audit_db_set(doc, method=None):
	"""`on_change`: registra en un `Comment` los cambios hechos por `db_set` (que no dejan `Version`).

	Se omite cuando el cambio vino por un `save()` normal (ese ya deja `Version`): en ese caso
	`(doctype, name)` está en `currently_saving` durante `on_change`; en un `db_set` no lo está.
	"""
	if doc.is_new():
		return
	actuales = getattr(frappe.flags, "currently_saving", None) or []
	if (doc.doctype, doc.name) in actuales:
		return  # save normal → Version ya lo registra

	before = doc.get_doc_before_save()
	if not before:
		return

	cambios = [(f, before.get(f), doc.get(f)) for f in CAMPOS_AUDITADOS if doc.get(f) != before.get(f)]
	if not cambios:
		return

	origen = doc.get("attendance_request") or doc.get("leave_application")
	detalle = "; ".join(f"{f}: {a!r} → {b!r}" for f, a, b in cambios)
	doc.add_comment(
		"Info",
		_("Cambio técnico (db_set) por {0}{1}. {2}").format(
			frappe.session.user,
			(" " + _("vía {0}").format(origen)) if origen else "",
			detalle,
		),
	)


def audit_cancel(doc, method=None):
	"""`on_cancel`: deja constancia de la causa de la cancelación (complementa `Version`)."""
	if _es_cascada(doc):
		for campo, dt in _ORIGENES:
			name = doc.get(campo)
			actuales = getattr(frappe.flags, "currently_saving", None) or []
			if name and (dt, name) in actuales:
				doc.add_comment("Info", _("Cancelación automática originada por {0} {1}.").format(dt, name))
				return
	doc.add_comment(
		"Info",
		_("Cancelación manual por {0}. Motivo: {1}").format(
			frappe.session.user, doc.get("custom_mx_motivo_cancelacion") or _("(no indicado)")
		),
	)
