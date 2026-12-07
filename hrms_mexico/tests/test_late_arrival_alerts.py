# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Alertas de llegada tarde (marcaje real) y canal de correo (preparación sin envío).

Verifica: detección de entrada tardía usando `start_time` + `late_entry_grace_period` NATIVOS del
Shift Type; sin alerta dentro de tolerancia, sin turno, o si el turno no marca llegada tarde; aviso
único (dedup) sin escalamiento; destinatarios (empleado + RR. HH. + supervisor opcional); respeto de
regularizaciones; y que `_deliver_email` **prepara** el correo en Email Queue sin enviarlo (mute).
"""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico import alerts

D = "2026-05-18"  # lunes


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


class TestLateArrivalAlerts(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _ensure_company()
		cls.shift_late = cls._ensure_shift("MX LATE 08-17", late_marking=1, grace=15)
		cls.shift_nolate = cls._ensure_shift("MX NOLATE 08-17", late_marking=0, grace=0)
		frappe.db.commit()  # nosemgrep -- datos base del test

	@staticmethod
	def _ensure_shift(name, late_marking, grace):
		if not frappe.db.exists("Shift Type", name):
			frappe.get_doc(
				{
					"doctype": "Shift Type",
					"__newname": name,
					"start_time": "08:00:00",
					"end_time": "17:00:00",
					"enable_auto_attendance": 0,
					"enable_late_entry_marking": late_marking,
					"late_entry_grace_period": grace,
				}
			).insert(ignore_permissions=True)
		return name

	def setUp(self):
		self.employee = _ensure_employee(f"MXL {frappe.generate_hash(length=8)}", self.company)
		self._calls = []
		original = alerts._send_alert
		alerts._send_alert = lambda recipients, subject, message, checkin: self._calls.append(
			(checkin, tuple(sorted(recipients)), subject, message)
		)
		self.addCleanup(lambda: setattr(alerts, "_send_alert", original))

	def _set_settings(self, **kw):
		name = frappe.db.exists("MX Attendance Settings", {"company": self.company})
		s = (
			frappe.get_doc("MX Attendance Settings", name)
			if name
			else frappe.new_doc("MX Attendance Settings")
		)
		s.company = self.company
		base = dict(
			alerta_activa=1,
			tolerancia_minutos=15,
			responsable_rrhh="Administrator",
			notificar_supervisor=0,
			notificar_usuario_adicional=0,
		)
		base.update(kw)
		for k, v in base.items():
			setattr(s, k, v)
		s.save(ignore_permissions=True)
		return s

	def _checkin(self, dt, log_type, shift):
		# Asignar el turno por defecto para que el hook nativo `fetch_shift` resuelva shift/shift_start
		# de forma realista (igual que en staging). Sin esto, el Checkin quedaría `offshift`.
		frappe.db.set_value("Employee", self.employee, "default_shift", shift)
		frappe.clear_document_cache("Employee", self.employee)
		return (
			frappe.get_doc(
				{
					"doctype": "Employee Checkin",
					"employee": self.employee,
					"time": dt,
					"log_type": log_type,
					"skip_auto_attendance": 1,
				}
			)
			.insert()
			.name
		)

	def _calls_for(self, checkin):
		return [c for c in self._calls if c[0] == checkin]

	def _recipients_for(self, checkin):
		users = set()
		for c in self._calls:
			if c[0] == checkin:
				users.update(c[1])
		return users

	def _alert(self, checkin):
		name = frappe.db.exists("MX Attendance Alert", {"employee_checkin": checkin})
		return frappe.get_doc("MX Attendance Alert", name) if name else None

	# -------------------------------------------------------------- casos
	def test_late_arrival_detected(self):
		self._set_settings()
		c = self._checkin(f"{D} 08:30:00", "IN", self.shift_late)  # 30 min > grace 15
		alerts.check_late_arrivals(as_of=f"{D} 09:00:00")
		self.assertEqual(len(self._calls_for(c)), 1)
		self.assertTrue(self._alert(c).llegada_tarde_aviso_el)

	def test_within_grace_no_alert(self):
		self._set_settings()
		c = self._checkin(f"{D} 08:10:00", "IN", self.shift_late)  # 10 min <= grace 15
		alerts.check_late_arrivals(as_of=f"{D} 09:00:00")
		self.assertEqual(len(self._calls_for(c)), 0)
		self.assertIsNone(self._alert(c))

	def test_shift_without_late_marking_no_alert(self):
		self._set_settings()
		c = self._checkin(f"{D} 09:30:00", "IN", self.shift_nolate)  # muy tarde pero el turno no marca
		alerts.check_late_arrivals(as_of=f"{D} 10:00:00")
		self.assertEqual(len(self._calls_for(c)), 0)

	def test_no_shift_no_alert(self):
		self._set_settings()
		c = (
			frappe.get_doc(
				{
					"doctype": "Employee Checkin",
					"employee": self.employee,
					"time": f"{D} 10:00:00",
					"log_type": "IN",
					"skip_auto_attendance": 1,
				}
			)
			.insert()
			.name
		)
		alerts.check_late_arrivals(as_of=f"{D} 11:00:00")
		self.assertEqual(len(self._calls_for(c)), 0)

	def test_dedup_single_alert(self):
		self._set_settings()
		c = self._checkin(f"{D} 08:40:00", "IN", self.shift_late)
		alerts.check_late_arrivals(as_of=f"{D} 09:00:00")
		alerts.check_late_arrivals(as_of=f"{D} 10:00:00")  # segunda corrida: no re-avisa
		self.assertEqual(len(self._calls_for(c)), 1)

	def test_no_escalation(self):
		# La llegada tarde NO escala: aun muy tarde, un solo aviso.
		self._set_settings(escalamiento_activo=1, horas_escalamiento=1)
		c = self._checkin(f"{D} 08:40:00", "IN", self.shift_late)
		alerts.check_late_arrivals(as_of=f"{D} 09:00:00")
		alerts.check_late_arrivals(as_of=f"{D} 23:00:00")
		self.assertEqual(len(self._calls_for(c)), 1)

	def test_recipients_employee_and_rrhh(self):
		email = f"mxl_{frappe.generate_hash(length=6)}@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "L",
					"send_welcome_email": 0,
					"roles": [{"role": "Employee"}],
				}
			).insert(ignore_permissions=True)
		frappe.db.set_value("Employee", self.employee, "user_id", email)
		self._set_settings(responsable_rrhh="Administrator")
		c = self._checkin(f"{D} 08:40:00", "IN", self.shift_late)
		alerts.check_late_arrivals(as_of=f"{D} 09:00:00")
		recips = self._recipients_for(c)
		self.assertIn(email, recips)
		self.assertIn("Administrator", recips)

	def test_regularized_no_alert(self):
		self._set_settings()
		c = self._checkin(f"{D} 08:40:00", "IN", self.shift_late)
		frappe.get_doc(
			{
				"doctype": "Attendance Request",
				"employee": self.employee,
				"company": self.company,
				"from_date": D,
				"to_date": D,
				"reason": "On Duty",
				"include_holidays": 1,
				"custom_mx_categoria": "Error de marcaje",
				"custom_mx_minutos_reconocidos": 0,
			}
		).insert(ignore_permissions=True).submit()
		alerts.check_late_arrivals(as_of=f"{D} 09:00:00")
		self.assertEqual(len(self._calls_for(c)), 0)

	# -------------------------------------------------------------- canal de correo (preparación sin envío)
	def test_deliver_email_prepares_queue_without_sending(self):
		frappe.flags.mute_emails = 1  # simula el bloqueo de staging
		self.addCleanup(lambda: frappe.flags.update({"mute_emails": 0}))
		c = self._checkin(f"{D} 08:40:00", "IN", self.shift_late)
		alerts._deliver_email(["alguien@example.com"], "Asunto QA", "Cuerpo QA", c)
		q = frappe.get_all(
			"Email Queue",
			filters={"reference_doctype": "Employee Checkin", "reference_name": c},
			fields=["name", "status"],
		)
		self.assertTrue(q, "debe prepararse una fila en Email Queue")
		# Preparado, NO enviado (bajo mute el envío queda en 'Not Sent').
		self.assertNotEqual(q[0].status, "Sent")

	def test_flow_native_prepare_single_queue_no_send_no_dup(self):
		# Mecanismo NATIVO completo (sin simular): el flujo usa el `frappe.sendmail` real bajo mute.
		# Dos corridas → una sola fila en Email Queue (dedup), estado 'Not Sent' (no enviado).
		frappe.flags.mute_emails = 1
		self.addCleanup(lambda: frappe.flags.update({"mute_emails": 0}))
		real = alerts._deliver_email
		alerts._send_alert = lambda recipients, subject, message, checkin: real(
			recipients, subject, message, checkin
		)  # sustituye el capturador de setUp por el envío REAL (cleanup de setUp lo restaura)
		c = self._checkin(f"{D} 08:40:00", "IN", self.shift_late)
		alerts.check_late_arrivals(as_of=f"{D} 09:00:00")
		alerts.check_late_arrivals(as_of=f"{D} 10:00:00")  # reintento: no debe duplicar
		q = frappe.get_all(
			"Email Queue",
			filters={"reference_doctype": "Employee Checkin", "reference_name": c},
			fields=["name", "status"],
		)
		self.assertEqual(len(q), 1, "una sola preparación pese a dos corridas (dedup)")
		self.assertNotEqual(q[0].status, "Sent")
