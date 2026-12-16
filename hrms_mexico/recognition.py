# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Seam de reconocimiento de jornada (ADR-0004 / ADR-0005).

**Regla de sustitución (ADR-0005):** una regularización MX **aprobada** sustituye (no suma) las horas
nativas de HRMS en el resumen de jornada (`MX Attendance Summary`).

**MVP (2026-12):** se reconoce la **jornada PROGRAMADA del turno** del día (completa, o **media** con el
`half_day` nativo) — **no** un número de minutos capturado a mano. El antiguo Custom Field
`custom_mx_minutos_reconocidos` quedó **obsoleto** (se conserva oculto para no perder histórico; ya no se
consume). Así el tiempo reconocido deriva de la programación del turno, sin falsear el marcaje
(`Employee Checkin` intacto) y sin perder la jornada trabajada.

**Identificación de la regularización MX:** por el **motivo nativo** `Attendance Request.reason`, ampliado
por Customize Form con los motivos de incidencia MX (`MX_REGULARIZATION_REASONS`). Los motivos nativos
(*Work From Home* / *On Duty*) **no** disparan sustitución. Ya no existe un Custom Field de categoría.

El consumidor (`MX Attendance Summary`) no cambia: solo llama a `recognized_minutes_for`.
"""

import frappe
from frappe.utils import get_datetime, getdate

# Motivos de incidencia MX añadidos a `Attendance Request.reason` por Customize Form (Property Setter de
# `options`, que conserva los nativos). Una solicitud aprobada con uno de estos motivos es una
# regularización MX. Fuente única de la lista (código); las opciones del campo se versionan en el fixture
# `property_setter.json` y deben coincidir con esta tupla.
MX_REGULARIZATION_REASONS = (
	"Salida olvidada",
	"Entrada olvidada",
	"Error de marcaje",
	"Omisión de marcaje",
	"Otro",
)


def recognized_minutes_for(employee: str, date) -> int | None:
	"""Minutos de jornada reconocidos para `employee` en `date`, o ``None`` si no hay.

	Contrato:
	- ``None`` → no hay regularización MX aprobada (o el día no tiene turno programado); el resumen usa
	  las horas nativas de HRMS.
	- ``int``  → minutos de la **jornada programada** del turno (media si la solicitud es `half_day`);
	  **sustituyen** (no suman).
	"""
	rows = frappe.get_all(
		"Attendance Request",
		filters={
			"employee": employee,
			"docstatus": 1,
			"from_date": ("<=", date),
			"to_date": (">=", date),
		},
		fields=["reason", "half_day", "half_day_date"],
		order_by="modified desc",
	)
	for r in rows:
		if r.get("reason") in MX_REGULARIZATION_REASONS:
			minutes = _scheduled_shift_minutes(employee, date)
			if minutes is None:
				return None  # sin turno programado → no hay jornada que reconocer; usar horas nativas
			if r.get("half_day") and (
				not r.get("half_day_date") or getdate(r.half_day_date) == getdate(date)
			):
				minutes = minutes // 2
			return int(minutes)
	return None


def _scheduled_shift_minutes(employee: str, date) -> int | None:
	"""Duración (minutos) de la jornada PROGRAMADA del turno del empleado ese día, vía API nativa
	(`get_employee_shift`, respeta nocturnos/Shift Assignment/`default_shift`). ``None`` si no hay turno."""
	from hrms.hr.doctype.shift_assignment.shift_assignment import get_employee_shift

	probe = get_datetime(f"{getdate(date)} 12:00:00")
	sd = get_employee_shift(employee, probe, consider_default_shift=True)
	if not sd or not sd.get("start_datetime") or not sd.get("end_datetime"):
		return None
	return int((sd.end_datetime - sd.start_datetime).total_seconds() // 60)
