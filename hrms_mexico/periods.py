# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Periodicidad del documento de asistencia (bloque 5).

La empresa configura en `MX Attendance Settings` la periodicidad (Semanal / Quincenal / Mensual) y, para
la semanal, el día de inicio de semana. A partir de una fecha de referencia se **propone** el periodo
(inicio/fin) al crear un **nuevo** resumen. Es solo una propuesta: no modifica resúmenes históricos ni
periodos ya confirmados (ADR-0009). Cortes:

- **Semanal:** 7 días desde el día de inicio configurado (por defecto lunes).
- **Quincenal:** 1-15 y 16-fin de mes (quincena natural mexicana).
- **Mensual:** 1-fin de mes.
"""

import frappe
from frappe import _
from frappe.utils import add_days, get_first_day, get_last_day, getdate, nowdate

# Roles de RR. HH. autorizados a consultar/proponer periodos (crean resúmenes). Administrator incluido.
_RRHH_ROLES = {"HR User", "HR Manager", "System Manager", "Administrator"}

# Lunes=0 … Domingo=6 (coincide con datetime.date.weekday()).
_WEEKDAYS = {
	"Lunes": 0,
	"Martes": 1,
	"Miércoles": 2,
	"Jueves": 3,
	"Viernes": 4,
	"Sábado": 5,
	"Domingo": 6,
}

_DEFAULT_PERIODICIDAD = "Quincenal"
_DEFAULT_DIA_INICIO = "Lunes"


def _settings(company):
	if not company:
		return None
	name = frappe.db.get_value("MX Attendance Settings", {"company": company}, "name")
	return frappe.get_cached_doc("MX Attendance Settings", name) if name else None


def propose_period(company, reference_date=None):
	"""Devuelve `(period_start, period_end)` (date) propuestos para `reference_date` según la
	periodicidad configurada de la empresa. Si no hay configuración, usa Quincenal por defecto."""
	ref = getdate(reference_date or nowdate())
	s = _settings(company)
	periodicidad = (getattr(s, "periodicidad", None) if s else None) or _DEFAULT_PERIODICIDAD

	if periodicidad == "Semanal":
		start_dow = _WEEKDAYS.get(
			(getattr(s, "dia_inicio_semana", None) if s else None) or _DEFAULT_DIA_INICIO, 0
		)
		delta = (ref.weekday() - start_dow) % 7
		start = add_days(ref, -delta)
		end = add_days(start, 6)
	elif periodicidad == "Mensual":
		start = get_first_day(ref)
		end = get_last_day(ref)
	else:  # Quincenal (natural MX: 1-15 / 16-fin)
		if ref.day <= 15:
			start = ref.replace(day=1)
			end = ref.replace(day=15)
		else:
			start = ref.replace(day=16)
			end = get_last_day(ref)

	return getdate(start), getdate(end)


@frappe.whitelist()
def get_proposed_period(company: str, reference_date: str | None = None):
	"""Envoltura whitelisted para prefijar el periodo en el formulario de un nuevo resumen.

	Restringido a usuarios de RR. HH. (quienes crean resúmenes) y controlado por Company: el
	solicitante debe tener acceso de lectura a esa Company (respeta User Permission)."""
	user = frappe.session.user
	if not (_RRHH_ROLES & set(frappe.get_roles(user))):
		frappe.throw(
			_("Solo personal de RR. HH. puede consultar el periodo propuesto."),
			frappe.PermissionError,
		)
	if not company or not frappe.has_permission("Company", "read", company):
		frappe.throw(
			_("No tiene acceso a la empresa indicada."),
			frappe.PermissionError,
		)
	start, end = propose_period(company, reference_date)
	s = _settings(company)
	return {
		"period_start": str(start),
		"period_end": str(end),
		"periodicidad": (getattr(s, "periodicidad", None) if s else None) or _DEFAULT_PERIODICIDAD,
	}
