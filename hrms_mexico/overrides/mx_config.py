# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Inmutabilidad de borrado para configuración y alertas MX (política de permisos v0.5.0).

`MX Attendance Settings` y `MX Attendance Alert` **no se eliminan** — ni siquiera por Administrator.
Los permisos de DocType no bastan porque **Administrator saltea el sistema de permisos**
(`frappe/permissions.py`); por eso el bloqueo se hace a nivel de documento en `on_trash`, igual que
la evidencia (Employee Checkin / MX Attendance Summary / MX Attendance Acknowledgement).

- **Settings:** se permite **actualizar** (configuración viva), pero **no borrar** (perder periodicidad/
  responsable/alertas de una empresa sería destructivo).
- **Alert:** se preserva como **traza** de la incidencia F01; no se elimina.
"""

import frappe
from frappe import _


def block_settings_delete(doc, method=None):
	frappe.throw(
		_(
			"La configuración MX (MX Attendance Settings) no puede eliminarse: se actualiza, no se borra."
			" Si deja de aplicar, desactive sus opciones en lugar de eliminar el registro."
		),
		title=_("Eliminación no permitida"),
	)


def block_alert_delete(doc, method=None):
	frappe.throw(
		_(
			"Las alertas de asistencia (MX Attendance Alert) son traza de la incidencia y no pueden"
			" eliminarse."
		),
		title=_("Eliminación no permitida"),
	)
