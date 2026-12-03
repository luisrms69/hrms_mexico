# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Firma electrónica simple reforzada del acuse (bloque 5) — orquestación.

Flujo para trabajadores remotos:

1. El trabajador autenticado consulta su documento individual (PDF del `MX Attendance Summary`).
2. Solicita un OTP (`solicitar_otp`) que se entrega a un **canal previamente verificado**.
3. Registra su declaración (`registrar_acuse`) indicando Conforme/Inconforme + observaciones y el OTP.

El OTP (núcleo en `hrms_mexico.otp`) refuerza la identidad: no se persiste el código, solo el resultado
de la validación (fecha/hora, canal enmascarado). La evidencia (PDF exacto + hash SHA-256) la fija el
servidor en `before_submit` del acuse, de modo que el trabajador no pueda sustituirla tras firmar.

DECISIÓN PENDIENTE (seguridad/arquitectura) — ENTREGA DEL OTP:
No existe hoy un **canal verificado** disponible (SMS sin gateway; 0 empleados con celular en archivo;
el correo no se usa como canal verificado sin comprobarlo). Por eso `solicitar_otp` **falla de forma
cerrada** mientras no se provisione un canal. El núcleo OTP y `registrar_acuse` quedan implementados y
probados; solo la entrega espera la decisión del canal/proveedor y el alta/verificación del dato.
"""

import frappe
from frappe import _

from hrms_mexico import otp


def _employee_of(user):
	return frappe.db.get_value("Employee", {"user_id": user}, "name")


def _assert_owner(summary_doc, user):
	"""Solo el PROPIO trabajador opera sobre su resumen para firmar/solicitar OTP.

	Prohibición ABSOLUTA de suplantación (D1): NO hay excepción por rol — ni RR. HH. ni System
	Manager ni Administrator pueden firmar ni pedir OTP en nombre de otro. El acuse/firma es un acto
	personal del empleado vinculado por `user_id`."""
	if not user or _employee_of(user) != summary_doc.employee:
		frappe.throw(
			_("Solo el propio trabajador puede firmar/solicitar su documento (sin suplantación)."),
			frappe.PermissionError,
		)


def _otp_scope(user, summary):
	return f"{user}:{summary}"


def _verified_channel(employee):
	"""Resuelve el canal verificado del trabajador para entregar el OTP.

	Hoy devuelve None: no hay canal verificado disponible (ver nota de decisión pendiente en el módulo).
	NO se usa el correo del empleado como canal verificado sin comprobarlo."""
	return None


@frappe.whitelist()
def solicitar_otp(summary: str):
	"""Genera y entrega un OTP al canal verificado del trabajador. Falla de forma cerrada si no hay canal."""
	user = frappe.session.user
	s = frappe.get_doc("MX Attendance Summary", summary)
	_assert_owner(s, user)
	if s.docstatus != 1:
		frappe.throw(_("Solo se firma un documento de un periodo confirmado."))

	channel = _verified_channel(s.employee)
	if not channel:
		frappe.throw(
			_(
				"No hay un canal verificado configurado para enviar el código de confirmación. "
				"Configure y verifique un canal (p. ej. SMS con proveedor, o correo verificado) "
				"antes de usar la firma reforzada por OTP."
			),
			title=_("Canal de verificación no disponible"),
		)

	code = otp.generate(_otp_scope(user, summary))  # noqa: F841 — se entrega por canal, no se retorna
	# _deliver(channel, code)  # pendiente de la decisión del canal/proveedor
	return {"enviado": True, "canal": channel}


@frappe.whitelist()
def registrar_acuse(
	summary: str,
	resultado: str,
	observaciones: str | None = None,
	otp_code: str | None = None,
	canal: str = "Portal",
):
	"""Crea y confirma el acuse del trabajador con evidencia (PDF + hash). Si se entrega un OTP válido,
	la firma se marca como *Simple reforzada (OTP)*; si no, *Simple (Desk)*."""
	user = frappe.session.user
	s = frappe.get_doc("MX Attendance Summary", summary)
	_assert_owner(s, user)

	ack = frappe.get_doc(
		{
			"doctype": "MX Attendance Acknowledgement",
			"mx_attendance_summary": summary,
			"resultado": resultado,
			"observaciones": observaciones,
			"canal": canal,
		}
	)

	if otp_code is not None:
		if not otp.verify(_otp_scope(user, summary), otp_code):
			frappe.throw(_("Código de confirmación inválido o expirado."), title=_("OTP"))
		ack.flags.otp_validado = True

	ack.insert()
	ack.submit()
	return ack.name
