# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Protección de periodo cerrado frente a `Employee Attendance Tool` (R7, ADR-0009).

El camino de **alta** de la herramienta usa `attendance.insert()+submit()` → pasa por el controlador
de `Attendance` y lo atrapa el guard de periodo cerrado. Pero el camino de **media jornada** usa
`frappe.qb.update(Attendance)` (SQL directo) que **no** dispara hooks. Para cerrar esa ruta se
envuelve el método whitelisted `mark_employee_attendance` vía `override_whitelisted_methods`,
rechazando la operación **antes** de ejecutarla si la fecha está cerrada para algún empleado afectado.

No modifica HRMS: delega en la función nativa tras validar.
"""

import datetime
import json

import frappe
from frappe import _
from frappe.utils import format_date, getdate
from hrms.hr.doctype.employee_attendance_tool.employee_attendance_tool import (
	mark_employee_attendance as _native_mark_employee_attendance,
)

from hrms_mexico.overrides.attendance import periodo_cerrado


def _as_list(value):
	if isinstance(value, str):
		try:
			return json.loads(value)
		except ValueError, TypeError:
			return [value] if value else []
	return value or []


@frappe.whitelist(methods=["POST"])
def mark_employee_attendance(
	employee_list: list | str,
	status: str,
	date: str | datetime.date,
	leave_type: str | None = None,
	company: str | None = None,
	late_entry: int | None = None,
	early_exit: int | None = None,
	shift: str | None = None,
	mark_half_day: bool | None = False,
	half_day_status: str | None = None,
	half_day_employee_list: list | str | None = None,
) -> None:
	"""Valida periodo cerrado para todos los empleados afectados y delega en el método nativo."""
	afectados = set(_as_list(employee_list)) | set(_as_list(half_day_employee_list))
	for employee in afectados:
		cerrado = periodo_cerrado(employee, date, shift)
		if cerrado:
			frappe.throw(
				_(
					"Periodo cerrado: no se puede marcar/actualizar asistencia del {0} para {1}."
					" El periodo está consolidado en el resumen definitivo {2}."
				).format(
					frappe.bold(format_date(getdate(date))), frappe.bold(employee), frappe.bold(cerrado)
				),
				title=_("Periodo cerrado"),
			)

	return _native_mark_employee_attendance(
		employee_list=employee_list,
		status=status,
		date=date,
		leave_type=leave_type,
		company=company,
		late_entry=late_entry,
		early_exit=early_exit,
		shift=shift,
		mark_half_day=mark_half_day,
		half_day_status=half_day_status,
		half_day_employee_list=half_day_employee_list,
	)
