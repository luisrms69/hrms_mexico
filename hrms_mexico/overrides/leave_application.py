# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Protección de periodo cerrado frente a `Leave Application` (R7, ADR-0009).

Al cancelar un permiso aprobado, HRMS cambia el `docstatus` de las `Attendance` derivadas con
`frappe.db.set_value(..., "docstatus", 2)` (leave_application.py `cancel_attendance`) — una ruta
**cruda** que no dispara los hooks de `Attendance`. Para evitar que altere un periodo cerrado, se
bloquea la cancelación del propio `Leave Application` **antes** de que su `on_cancel` se ejecute,
cuando su rango solapa un periodo confirmado.

No modifica HRMS: es un `doc_event` `before_cancel` sobre `Leave Application`.
"""

import frappe
from frappe import _
from frappe.utils import getdate


def block_cancel_if_closed(doc, method=None):
	"""Impide cancelar un permiso cuyo rango solapa un `MX Attendance Summary` confirmado."""
	Summary = frappe.qb.DocType("MX Attendance Summary")
	cerrado = (
		frappe.qb.from_(Summary)
		.select(Summary.name)
		.where(
			(Summary.employee == doc.employee)
			& (Summary.docstatus == 1)
			& (Summary.period_start <= getdate(doc.to_date))
			& (Summary.period_end >= getdate(doc.from_date))
		)
		.limit(1)
		.run(pluck=True)
	)
	if cerrado:
		frappe.throw(
			_(
				"Periodo cerrado: no se puede cancelar este permiso porque afecta fechas consolidadas"
				" en el resumen definitivo {0}. El periodo cerrado es evidencia y no admite cambios."
			).format(frappe.bold(cerrado[0])),
			title=_("Periodo cerrado"),
		)
