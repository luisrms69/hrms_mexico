# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Utilidades de prueba para la política de permisos (v0.5.0).

La prohibición absoluta de suplantación (D1) exige que el acuse lo cree **el propio trabajador**
(usuario vinculado al empleado por `user_id`), sin excepción por rol. Estas utilidades crean/vinculan
ese usuario y permiten ejecutar un bloque como ese usuario.
"""

import frappe


def ensure_employee_user(employee: str) -> str:
	"""Garantiza que `employee` tenga un usuario vinculado (rol Employee) y devuelve su email.

	Vincula con `db.set_value` para no re-disparar la validación del Employee en tests."""
	email = frappe.db.get_value("Employee", employee, "user_id")
	if email:
		return email
	email = f"{employee.lower()}.qa@example.com"
	if not frappe.db.exists("User", email):
		u = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "QA",
				"last_name": str(employee),
				"user_type": "System User",
				"send_welcome_email": 0,
				"enabled": 1,
				"roles": [{"role": "Employee"}],
			}
		)
		# ignore_validate: evita que la validación del User descarte el rol en el entorno de prueba.
		u.flags.ignore_validate = True
		u.insert(ignore_permissions=True)
	frappe.db.set_value("Employee", employee, "user_id", email)
	frappe.clear_cache(user=email)
	return email


class as_user:
	"""Context manager: ejecuta el bloque como `user` y restaura la sesión al salir."""

	def __init__(self, user):
		self.user = user
		self._prev = None

	def __enter__(self):
		self._prev = frappe.session.user
		frappe.set_user(self.user)
		return self.user

	def __exit__(self, *exc):
		frappe.set_user(self._prev or "Administrator")
		return False
