# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Protección de inmutabilidad del marcaje original (Employee Checkin).

ADR-0002: los campos de evidencia (`employee`, `time`, `log_type`) son inmutables desde su creación
y el documento no puede eliminarse por los flujos operativos — ni por un rol de RR. HH. Los campos
técnicos de HRMS (`attendance`, `skip_auto_attendance`, turno, ...) siguen siendo actualizables.

La garantía es a nivel de aplicación (validaciones de documento); rutas privilegiadas
(`db_set`/`qb.update`/SQL directo) quedan fuera de alcance de esta etapa (ver ADR-0002/ADR-0008).
"""

import frappe
from frappe import _

# Campos de evidencia del marcaje original — inmutables tras su creación.
EVIDENCE_FIELDS = ("employee", "time", "log_type")


def protect_evidence(doc, method=None):
	"""Impide modificar los campos de evidencia de un `Employee Checkin` ya existente.

	Permite cambios en campos técnicos que HRMS necesita actualizar (p. ej. `attendance`,
	`skip_auto_attendance`, asignación de turno), ya que no forman parte de la evidencia.
	"""
	if doc.is_new():
		return

	changed = [field for field in EVIDENCE_FIELDS if doc.has_value_changed(field)]
	if changed:
		etiquetas = ", ".join(_(doc.meta.get_label(field)) for field in changed)
		frappe.throw(
			_(
				"El marcaje original (Employee Checkin) es evidencia inmutable: no se pueden"
				" modificar los campos {0}. Registre una corrección por separado mediante"
				" Attendance Request."
			).format(etiquetas),
			title=_("Marcaje inmutable"),
		)


def block_delete(doc, method=None):
	"""Bloquea la eliminación del marcaje original (evidencia), para todos los roles."""
	frappe.throw(
		_(
			"El marcaje original (Employee Checkin) no puede eliminarse: es evidencia. Registre"
			" una corrección por separado mediante Attendance Request."
		),
		title=_("Marcaje inmutable"),
	)


# Roles con operación técnica legítima sobre el marcaje (no son el empleado operativo).
# A estos NO los restringe este `has_permission`; la evidencia igualmente la protegen los hooks.
_PRIVILEGED_ROLES = {"HR Manager", "HR User", "System Manager", "Administrator"}


def _employee_of(user):
	return frappe.db.get_value("Employee", {"user_id": user}, "name")


def has_permission(doc, ptype=None, user=None):
	"""Capa de permisos (hook ``has_permission``): el rol Employee operativo registra su
	propio marcaje (captura por PWA ``/hrms``) pero no modifica, borra ni crea marcajes ajenos.

	IMPORTANTE — semántica de Frappe (`frappe/permissions.py:has_controller_permissions`):
	los hooks de controlador **solo pueden DENEGAR**. Un retorno *falsy* —incluido ``None``—
	se interpreta como denegación (``if not controller_permission: return bool(...)``). Por eso
	este hook devuelve ``True`` para **no** denegar (el permiso real lo concede el DocPerm) y
	``False`` solo donde debe bloquear. **Nunca ``None``** (denegaría silenciosamente, p. ej. el
	alta del propio empleado por PWA). La evidencia sigue protegida por ``protect_evidence``
	(validate) y ``block_delete`` (on_trash) para todos los roles, con independencia de este hook.
	"""
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	if _PRIVILEGED_ROLES & set(frappe.get_roles(user)):
		# HR/System: el DocPerm nativo gobierna; la inmutabilidad la imponen los doc_events.
		return True

	# Usuario operativo (p. ej. solo rol Employee):
	if ptype in ("write", "delete"):
		# Evidencia inmutable: no modifica ni elimina marcajes.
		return False
	if ptype == "create":
		# Solo su propio marcaje (sin suplantación). Nativamente el DocPerm del rol Employee
		# concede `create` sin `if_owner`, por lo que esta comprobación cierra ese hueco.
		# El chequeo genérico (sin `doc`) no llega a este hook (ver get_doc_permissions),
		# pero se contempla por robustez.
		if doc is None:
			return True
		emp = _employee_of(user)
		return bool(emp and doc.get("employee") == emp)
	# `read` u otros: el DocPerm nativo del rol Employee gobierna (no se endurece aquí).
	return True
