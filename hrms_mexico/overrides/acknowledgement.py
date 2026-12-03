# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Aislamiento de acuses por empleado (ADR-0006): cada empleado ve SOLO sus propios acuses.

Se implementa con los mecanismos nativos de permisos de Frappe (`permission_query_conditions` +
`has_permission`), atados al `user_id` del empleado. RR. HH./System Manager/Administrator ven todos
(consulta/expediente). No depende de que exista una User Permission configurada en el sitio.
"""

import frappe

_PRIVILEGED = {"System Manager", "HR Manager", "HR User", "Administrator"}


def _employee_of(user):
	return frappe.db.get_value("Employee", {"user_id": user}, "name")


def get_permission_query_conditions(user=None):
	user = user or frappe.session.user
	if user == "Administrator" or (_PRIVILEGED & set(frappe.get_roles(user))):
		return ""
	emp = _employee_of(user)
	if not emp:
		return "1=0"  # usuario sin empleado vinculado → no ve ningún acuse
	return f"`tabMX Attendance Acknowledgement`.employee = {frappe.db.escape(emp)}"


def has_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if user == "Administrator" or (_PRIVILEGED & set(frappe.get_roles(user))):
		return True
	# En `create`, `doc.employee` aún no está poblado (fetch/validate ocurren DESPUÉS del chequeo de
	# permiso). Los hooks de controlador en Frappe **solo niegan** (`has_controller_permissions`: un
	# retorno falsy niega). Se devuelve True (no vetar); el alta la gobierna el DocPerm del rol Employee
	# y la propiedad (no suplantación) la impone `_validate_sin_suplantacion` en el controlador.
	if ptype == "create":
		return True
	emp = _employee_of(user)
	return bool(emp and doc.get("employee") == emp)
