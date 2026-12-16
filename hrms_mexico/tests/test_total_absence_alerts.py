# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Alertas de ausencia total (día laborable con turno y SIN ningún marcaje).

Reutilizan la detección NATIVA: consumen `Attendance` con `status="Absent"` y `docstatus=1` (que la
auto-asistencia nativa crea respetando turnos, festivos y permisos). Verifican: aviso a RR. HH.;
dedup por clave natural empleado+fecha+turno —incluso tras cancelar y regenerar la Attendance—;
destinatarios configurables (empleado opcional, supervisor, usuario adicional); escalamiento opcional;
activación independiente; respeto de regularizaciones; mensaje (default y plantilla de GUI); y que el
correo se **prepara** en Email Queue sin enviarse bajo bloqueo (mute). Las entregas (`_send_alert`) se
interceptan salvo en las pruebas del canal real.
"""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico import alerts

D = "2026-03-16"  # lunes (día laborable)
ASOF = f"{D} 10:00:00"
ESCALATE_ASOF = f"{D} 14:00:00"  # aviso + 4 h


def _ensure_company():
	existing = frappe.db.get_value("Company", {}, "name")
	if existing:
		return existing
	return (
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": "MX Test Co",
				"abbr": "MXTC",
				"default_currency": "MXN",
				"country": "Mexico",
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _ensure_gender(g="Male"):
	if not frappe.db.exists("Gender", g):
		frappe.get_doc({"doctype": "Gender", "gender": g}).insert(ignore_permissions=True)
	return g


def _ensure_employee(first_name, company):
	ex = frappe.db.get_value("Employee", {"employee_name": first_name, "company": company}, "name")
	if ex:
		return ex
	return (
		frappe.get_doc(
			{
				"doctype": "Employee",
				"first_name": first_name,
				"company": company,
				"status": "Active",
				"gender": _ensure_gender(),
				"date_of_birth": "1990-01-01",
				"date_of_joining": "2020-01-01",
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


class TestTotalAbsenceAlerts(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _ensure_company()
		cls.shift = cls._ensure_shift("MX ABS 08-17")
		frappe.db.commit()  # nosemgrep -- datos base del test

	@staticmethod
	def _ensure_shift(name):
		if not frappe.db.exists("Shift Type", name):
			frappe.get_doc(
				{
					"doctype": "Shift Type",
					"__newname": name,
					"start_time": "08:00:00",
					"end_time": "17:00:00",
					"enable_auto_attendance": 0,
				}
			).insert(ignore_permissions=True)
		return name

	def setUp(self):
		self.employee = _ensure_employee(f"MXAbs {frappe.generate_hash(length=8)}", self.company)
		# Intercepta la entrega (no crea Email Queue); acepta el ref_doctype opcional del canal de ausencia.
		# El `ref` capturado es el nombre de la Attendance; las aserciones se filtran por las Attendance de
		# ESTE test (`self._my_atts`) porque el banco comparte la empresa/config y los tests no aíslan por
		# rollback las Attendance enviadas de corridas anteriores (igual que F01 filtra por su checkin).
		self._calls = []
		self._my_atts: set = set()
		original = alerts._send_alert
		alerts._send_alert = lambda recipients, subject, message, ref, ref_doctype="Employee Checkin": (
			self._calls.append((ref, tuple(sorted(recipients)), subject, message))
		)
		self.addCleanup(lambda: setattr(alerts, "_send_alert", original))

	# ---------------------------------------------------------------- helpers
	def _set_settings(self, **kw):
		name = frappe.db.exists("MX Attendance Settings", {"company": self.company})
		s = (
			frappe.get_doc("MX Attendance Settings", name)
			if name
			else frappe.new_doc("MX Attendance Settings")
		)
		s.company = self.company
		base = dict(
			alerta_activa=0,  # las otras alertas apagadas: la de ausencia es independiente
			responsable_rrhh="Administrator",  # obligatorio por empresa; siempre recibe
			notificar_supervisor=0,
			notificar_usuario_adicional=0,
			usuario_adicional=None,
			horas_escalamiento=4,
			escalar_usuario_adicional=0,
			usuario_escalamiento=None,
			aviso_ausencia_activa=1,
			ausencia_notificar_empleado=0,
			ausencia_escalamiento_activo=0,
			plantilla_ausencia=None,
		)
		base.update(kw)
		for k, v in base.items():
			setattr(s, k, v)
		s.save(ignore_permissions=True)
		frappe.clear_document_cache("MX Attendance Settings", s.name)
		return s

	def _absence(self, employee=None, shift=None, date=D):
		"""Crea la Attendance NATIVA status=Absent (docstatus=1) que origina el aviso."""
		att = frappe.get_doc(
			{
				"doctype": "Attendance",
				"employee": employee or self.employee,
				"attendance_date": date,
				"status": "Absent",
				"company": self.company,
				"shift": shift or self.shift,
			}
		).insert(ignore_permissions=True)
		att.submit()
		self._my_atts.add(att.name)
		return att

	def _ensure_user(self, email=None):
		email = email or f"mxabs_{frappe.generate_hash(length=6)}@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "MX Abs",
					"send_welcome_email": 0,
					"roles": [{"role": "Employee"}],
				}
			).insert(ignore_permissions=True)
		return email

	def _my_calls(self):
		"""Entregas correspondientes a las Attendance creadas por ESTE test (aísla del banco compartido)."""
		return [c for c in self._calls if c[0] in self._my_atts]

	def _recipients(self):
		users = set()
		for c in self._my_calls():
			users.update(c[1])
		return users

	def _alert(self):
		name = frappe.db.exists(
			"MX Attendance Alert",
			{"employee": self.employee, "attendance_date": D, "shift": self.shift},
		)
		return frappe.get_doc("MX Attendance Alert", name) if name else None

	# ---------------------------------------------------------------- casos
	def test_absence_alerts_rrhh(self):
		self._set_settings()
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		self.assertEqual(len(self._my_calls()), 1)
		self.assertIn("Administrator", self._recipients())
		alert = self._alert()
		self.assertIsNotNone(alert)
		self.assertTrue(alert.ausencia_avisada_el)

	def test_dedup_no_duplicate(self):
		self._set_settings()
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		alerts.check_total_absences(as_of=ASOF)  # segunda corrida: no re-avisa
		self.assertEqual(len(self._my_calls()), 1)

	def test_dedup_survives_cancel_and_regeneration(self):
		# Clave natural empleado+fecha+turno: si se cancela y regenera la Attendance, NO se re-avisa.
		self._set_settings()
		att = self._absence()
		alerts.check_total_absences(as_of=ASOF)
		self.assertEqual(len(self._my_calls()), 1)
		# Cancelación manual (exige motivo) + regeneración de la Attendance (mismo empleado/fecha/turno).
		att.custom_mx_motivo_cancelacion = "Regeneración de asistencia (QA)"
		att.cancel()
		self._absence()  # nueva Attendance Absent para la misma clave natural
		alerts.check_total_absences(as_of=f"{D} 12:00:00")
		self.assertEqual(len(self._my_calls()), 1)  # sigue siendo un único aviso

	def test_off_no_alert(self):
		self._set_settings(aviso_ausencia_activa=0)
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		self.assertEqual(self._my_calls(), [])
		self.assertIsNone(self._alert())

	def test_independent_from_open_journey_alerts(self):
		# Ausencia activa aunque la alerta F01/llegada tarde esté apagada (independiente).
		self._set_settings(alerta_activa=0, aviso_ausencia_activa=1)
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		self.assertEqual(len(self._my_calls()), 1)

	def test_employee_not_notified_by_default(self):
		email = self._ensure_user()
		frappe.db.set_value("Employee", self.employee, "user_id", email)
		self._set_settings(ausencia_notificar_empleado=0)
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		self.assertNotIn(email, self._recipients())  # por defecto, el empleado no recibe
		self.assertIn("Administrator", self._recipients())

	def test_employee_notified_when_configured(self):
		email = self._ensure_user()
		frappe.db.set_value("Employee", self.employee, "user_id", email)
		self._set_settings(ausencia_notificar_empleado=1)
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		self.assertIn(email, self._recipients())

	def test_supervisor_notified_when_configured(self):
		sup_email = self._ensure_user()
		supervisor = _ensure_employee(f"MXsupA {frappe.generate_hash(length=6)}", self.company)
		frappe.db.set_value("Employee", supervisor, "user_id", sup_email)
		frappe.db.set_value("Employee", self.employee, "reports_to", supervisor)
		self._set_settings(notificar_supervisor=1)
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		self.assertIn(sup_email, self._recipients())

	def test_additional_user_notified(self):
		extra = self._ensure_user()
		self._set_settings(notificar_usuario_adicional=1, usuario_adicional=extra)
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		self.assertIn(extra, self._recipients())

	def test_escalation(self):
		self._set_settings(ausencia_escalamiento_activo=1, horas_escalamiento=4)
		self._absence()
		alerts.check_total_absences(as_of=ASOF)  # aviso
		self.assertEqual(len(self._my_calls()), 1)
		alerts.check_total_absences(as_of=ESCALATE_ASOF)  # escalamiento (aviso + 4 h)
		self.assertEqual(len(self._my_calls()), 2)
		self.assertTrue(self._alert().ausencia_escalamiento_el)
		self.assertIn("Administrator", self._recipients())
		alerts.check_total_absences(as_of=ESCALATE_ASOF)  # tercera corrida: no re-escala
		self.assertEqual(len(self._my_calls()), 2)

	def test_no_escalation_when_off(self):
		self._set_settings(ausencia_escalamiento_activo=0, horas_escalamiento=4)
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		alerts.check_total_absences(as_of=ESCALATE_ASOF)
		self.assertEqual(len(self._my_calls()), 1)  # solo el aviso inicial

	def test_regularized_no_alert(self):
		# Red de seguridad: aunque exista una Attendance Absent, si hay una regularización aprobada que
		# cubre la fecha, NO se avisa. (El AR nativo crea su propia Attendance al enviarse; se cancela para
		# dejar coexistir la Absent con la regularización, como ocurriría si el Absent se marcó antes del AR.)
		self._set_settings()
		frappe.get_doc(
			{
				"doctype": "Attendance Request",
				"employee": self.employee,
				"company": self.company,
				"from_date": D,
				"to_date": D,
				"reason": "On Duty",
				"include_holidays": 1,
				"custom_mx_categoria": "Salida olvidada",
				"custom_mx_minutos_reconocidos": 480,
			}
		).insert(ignore_permissions=True).submit()
		auto = frappe.db.get_value(
			"Attendance", {"employee": self.employee, "attendance_date": D, "docstatus": 1}, "name"
		)
		if auto:  # cancela la Attendance que creó el AR nativo para poder dejar una Absent en su lugar
			a = frappe.get_doc("Attendance", auto)
			a.custom_mx_motivo_cancelacion = "QA: reemplazo por Absent"
			a.cancel()
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		self.assertEqual(self._my_calls(), [])  # regularizada → no se avisa
		self.assertIsNone(self._alert())

	def test_no_rrhh_no_crash_no_alert(self):
		s = self._set_settings()
		frappe.db.set_value("MX Attendance Settings", s.name, "responsable_rrhh", None)
		frappe.clear_document_cache("MX Attendance Settings", s.name)
		self._absence()
		alerts.check_total_absences(as_of=ASOF)  # no debe lanzar
		self.assertEqual(self._my_calls(), [])

	def test_message_default(self):
		emp = frappe.db.get_value("Employee", self.employee, "employee_name")
		self._set_settings()
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		_ref, _recips, subject, body = self._my_calls()[0]
		blob = f"{subject} {body}"
		self.assertIn(emp, blob)
		self.assertIn("RR. HH.", body)  # mensaje dirigido a RR. HH.
		self.assertIn("ausencia", subject.lower())

	def test_uses_gui_template(self):
		tpl = f"MX Ausencia QA {frappe.generate_hash(length=5)}"
		frappe.get_doc(
			{
				"doctype": "Email Template",
				"name": tpl,
				"subject": "AUS {{ employee_name }}",
				"use_html": 1,
				"response_html": "<p>Ausencia total de {{ employee_name }} el {{ fecha }}.</p>",
			}
		).insert(ignore_permissions=True)
		self._set_settings(plantilla_ausencia=tpl)
		self._absence()
		alerts.check_total_absences(as_of=ASOF)
		_ref, _recips, subject, _body = self._my_calls()[0]
		self.assertTrue(subject.startswith("AUS "))  # usó la plantilla de GUI, no el default

	def test_prepared_not_sent_under_mute(self):
		# Canal NATIVO real bajo mute: una sola fila en Email Queue (ref=Attendance), 'Not Sent'.
		frappe.flags.mute_emails = 1
		self.addCleanup(lambda: frappe.flags.update({"mute_emails": 0}))
		real = alerts._deliver_email
		alerts._send_alert = lambda recipients, subject, message, ref, ref_doctype="Employee Checkin": real(
			recipients, subject, message, ref, ref_doctype
		)  # el cleanup de setUp restaura el capturador
		self._set_settings()
		att = self._absence()
		alerts.check_total_absences(as_of=ASOF)
		alerts.check_total_absences(as_of=f"{D} 12:00:00")  # reintento: no duplica
		q = frappe.get_all(
			"Email Queue",
			filters={"reference_doctype": "Attendance", "reference_name": att.name},
			fields=["name", "status"],
		)
		self.assertEqual(len(q), 1, "una sola preparación pese a dos corridas (dedup)")
		self.assertNotEqual(q[0].status, "Sent")
