# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Aislamiento de lectura del documento individual por empleado (bloque 5).

El trabajador debe poder **consultar su propio** `MX Attendance Summary` (documento individual del
periodo) para acusarlo, pero no el de otros. Se usan los mecanismos nativos de permisos
(`permission_query_conditions` + `has_permission`), atados al `user_id` del empleado. RR. HH./System
Manager/Administrator ven todos (consulta/expediente). El rol Employee solo tiene lectura (no crea,
escribe, confirma ni cancela resúmenes).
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
		return "1=0"  # usuario sin empleado vinculado → no ve ningún resumen
	return f"`tabMX Attendance Summary`.employee = {frappe.db.escape(emp)}"


def has_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if user == "Administrator" or (_PRIVILEGED & set(frappe.get_roles(user))):
		return True
	emp = _employee_of(user)
	return bool(emp and doc.get("employee") == emp)
