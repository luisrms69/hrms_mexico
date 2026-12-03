# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""`MX Attendance Acknowledgement` — acuse del empleado (ADR-0006).

El empleado emite un acuse sobre un `MX Attendance Summary` **confirmado** (snapshot congelado). Es de
**una sola escritura** por (resumen, empleado), atribuido al **empleado autenticado** (sin suplantación),
y registra usuario, fecha, canal y la versión mostrada del resumen. Estados: **Conforme / Inconforme /
Pendiente** (silencio = Pendiente; nunca aceptación tácita; la aceptación no supone renuncia a derechos).

Es evidencia: **no** se cancela, enmienda ni modifica tras el *submit* (igual que el resumen, ADR-0004).
El acuse **no** modifica el marcaje ni el resumen. El seguimiento operativo de un *Inconforme* NO se
implementa aquí (ver nota de contradicción con ADR-0009 en el informe): este DocType solo **registra** la
respuesta del empleado.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class MXAttendanceAcknowledgement(Document):
	def validate(self):
		self._block_amend()
		self._validate_summary_confirmado()
		self._set_identidad()
		self._validate_sin_suplantacion()
		self._validate_una_sola_escritura()
		self._validate_inconforme_con_observaciones()

	def before_submit(self):
		"""Al confirmar el acuse se fija el **tipo de firma** y se conserva la **evidencia**: el PDF
		exacto del documento del periodo y su **hash SHA-256**. Lo hace el servidor (no el trabajador)
		para que la evidencia no pueda sustituirse tras firmar. Finalmente se registra el **estado de
		conservación** (QA local sin WORM / bloqueo de producción sin backend WORM; ver ADR-0010)."""
		self._set_firma_tipo()
		self._build_evidence()
		self._set_conservacion()

	def _set_conservacion(self):
		from hrms_mexico import conservacion

		self.estado_conservacion = conservacion.conservar(self)

	def _validate_inconforme_con_observaciones(self):
		if self.resultado == "Inconforme" and not (self.observaciones or "").strip():
			frappe.throw(
				_("Una inconformidad debe indicar el motivo en 'Observaciones'."),
				title=_("Observaciones requeridas"),
			)

	def _set_firma_tipo(self):
		"""`otp_validado` (flag puesto por el flujo de firma reforzada) marca el tipo; nunca lo fija el
		cliente. En ausencia de OTP, el acuse es firma simple registrada en el escritorio/portal."""
		if self.flags.get("otp_validado"):
			self.firma_tipo = "Simple reforzada (OTP)"
			if not self.otp_validado:
				self.otp_validado = now_datetime()
		elif not self.firma_tipo:
			self.firma_tipo = "Simple (Desk)"

	def _build_evidence(self):
		"""Genera y adjunta el PDF del resumen + su hash. Idempotente: si ya hay hash, no regenera."""
		if self.hash_documento:
			return
		from hrms_mexico import documento

		documento.attach_evidence(self, self.mx_attendance_summary)

	def _validate_summary_confirmado(self):
		if not self.mx_attendance_summary:
			frappe.throw(_("Debe referenciar un MX Attendance Summary."), title=_("Acuse"))
		s = frappe.db.get_value(
			"MX Attendance Summary",
			self.mx_attendance_summary,
			["docstatus", "employee", "modified"],
			as_dict=True,
		)
		if not s:
			frappe.throw(_("El resumen referido no existe."), title=_("Acuse"))
		if s.docstatus != 1:
			frappe.throw(_("Solo se puede acusar un resumen CONFIRMADO (docstatus=1)."), title=_("Acuse"))
		if not self.employee:
			self.employee = s.employee
		elif self.employee != s.employee:
			frappe.throw(_("El acuse debe corresponder al empleado del resumen."), title=_("Acuse"))
		if not self.resumen_version:
			self.resumen_version = str(s.modified)

	def _set_identidad(self):
		if not self.usuario:
			self.usuario = frappe.session.user
		if not self.fecha_acuse:
			self.fecha_acuse = now_datetime()
		if not self.canal:
			self.canal = "Desk"

	def _validate_sin_suplantacion(self):
		"""El acuse se atribuye al empleado autenticado; nadie acusa en nombre de otro.

		Prohibición ABSOLUTA de suplantación (D1): no hay excepción por rol — aplica incluso a
		System Manager y Administrator. Solo el usuario vinculado al empleado del acuse puede
		registrarlo. (La visibilidad de lectura para RR. HH. se gobierna aparte en
		`overrides/acknowledgement.py`; eso NO habilita crear acuses ajenos.)"""
		emp_user = frappe.db.get_value("Employee", self.employee, "user_id")
		if not emp_user or emp_user != frappe.session.user:
			frappe.throw(
				_(
					"El acuse solo puede registrarlo el propio empleado vinculado a su usuario"
					" (sin suplantación, sin excepción por rol)."
				),
				title=_("Acuse"),
			)

	def _validate_una_sola_escritura(self):
		existing = frappe.db.exists(
			"MX Attendance Acknowledgement",
			{
				"mx_attendance_summary": self.mx_attendance_summary,
				"employee": self.employee,
				"docstatus": ("<", 2),
				"name": ("!=", self.name or "new"),
			},
		)
		if existing:
			frappe.throw(
				_("Ya existe un acuse para este resumen y empleado: {0}.").format(existing),
				title=_("Acuse único"),
			)

	def _block_amend(self):
		if self.get("amended_from"):
			frappe.throw(
				_("El acuse es evidencia: no admite enmienda (amend). Registre uno nuevo si procede."),
				title=_("Enmienda no permitida"),
			)

	def before_cancel(self):
		"""Evidencia: no se cancela (aplica a todos los roles, incluido Administrator)."""
		frappe.throw(
			_("El acuse confirmado no puede cancelarse: es evidencia."),
			title=_("Cancelación no permitida"),
		)
