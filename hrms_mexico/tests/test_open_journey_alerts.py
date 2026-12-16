# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Etapa 3 / F01 — alertas por jornada abierta (salida olvidada).

Tests autocontenidos. Verifican detección tras fin de turno + tolerancia, aviso único (dedupe por el
control `MX Attendance Alert`, no por ToDo), respeto de tolerancia/turno completo/sin turno,
escalamiento configurable, resolución (OUT o regularización), destinatarios por empresa, unicidad por
marcaje, reintento ante interrupción y contenido del mensaje (plantilla). Las entregas de notificación
(`_send_alert`) se interceptan.
"""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico import alerts

D = "2026-03-16"
SHIFT_START = f"{D} 08:00:00"
SHIFT_END = f"{D} 17:00:00"
AFTER = f"{D} 17:30:00"  # tras fin de turno
ESCALATE_AFTER = f"{D} 21:30:00"  # fin de turno + 4 h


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


def _ensure_named_company(name, abbr):
	existing = frappe.db.get_value("Company", {"company_name": name}, "name")
	if existing:
		return existing
	return (
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": name,
				"abbr": abbr,
				"default_currency": "MXN",
				"country": "Mexico",
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _ensure_gender(gender="Male"):
	if not frappe.db.exists("Gender", gender):
		frappe.get_doc({"doctype": "Gender", "gender": gender}).insert(ignore_permissions=True)
	return gender


def _ensure_employee(first_name, company):
	existing = frappe.db.get_value("Employee", {"employee_name": first_name, "company": company}, "name")
	if existing:
		return existing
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


class TestOpenJourneyAlerts(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _ensure_company()
		frappe.db.commit()  # nosemgrep -- datos base del test

	def setUp(self):
		self.employee = _ensure_employee(f"MXA {frappe.generate_hash(length=8)}", self.company)
		# Interceptar la entrega de notificaciones (no crear Notification Log en tests).
		# Registra (checkin, destinatarios) por cada aviso, sin crear Notification Log.
		self._alert_calls = []
		original = alerts._send_alert
		alerts._send_alert = lambda recipients, subject, message, checkin: self._alert_calls.append(
			(checkin, tuple(sorted(recipients)), subject, message)
		)
		self.addCleanup(lambda: setattr(alerts, "_send_alert", original))

	def _set_settings(self, company=None, **kw):
		"""Upsert de la configuración de alertas de UNA empresa (por defecto, la del test)."""
		company = company or self.company
		name = frappe.db.exists("MX Attendance Settings", {"company": company})
		s = (
			frappe.get_doc("MX Attendance Settings", name)
			if name
			else frappe.new_doc("MX Attendance Settings")
		)
		s.company = company
		base = dict(
			alerta_activa=1,
			tolerancia_minutos=0,
			responsable_rrhh="Administrator",  # obligatorio por empresa; siempre recibe
			notificar_supervisor=0,
			notificar_usuario_adicional=0,
			usuario_adicional=None,
			escalamiento_activo=0,
			horas_escalamiento=4,
			escalar_usuario_adicional=0,
			usuario_escalamiento=None,
		)
		base.update(kw)
		for k, v in base.items():
			setattr(s, k, v)
		s.save(ignore_permissions=True)
		return s

	def _ensure_user(self, email=None):
		email = email or f"mxu_{frappe.generate_hash(length=6)}@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "MX Test",
					"send_welcome_email": 0,
					"roles": [{"role": "Employee"}],
				}
			).insert(ignore_permissions=True)
		return email

	def _recipients_for(self, checkin):
		users = set()
		for call in self._alert_calls:
			if call[0] == checkin:
				users.update(call[1])
		return users

	def _messages_for(self, checkin):
		return [(call[2], call[3]) for call in self._alert_calls if call[0] == checkin]

	def _checkin(self, dt, log_type, with_shift=True, employee=None):
		doc = frappe.get_doc(
			{
				"doctype": "Employee Checkin",
				"employee": employee or self.employee,
				"time": dt,
				"log_type": log_type,
				"skip_auto_attendance": 1,
			}
		)
		if with_shift:
			doc.shift_start = SHIFT_START
			doc.shift_end = SHIFT_END
		return doc.insert().name

	def _checkin_window(self, dt, log_type, shift_start, shift_end, employee=None):
		"""Checkin con una ventana de turno explícita (para simular un turno posterior)."""
		doc = frappe.get_doc(
			{
				"doctype": "Employee Checkin",
				"employee": employee or self.employee,
				"time": dt,
				"log_type": log_type,
				"skip_auto_attendance": 1,
				"shift_start": shift_start,
				"shift_end": shift_end,
			}
		)
		return doc.insert().name

	def _ensure_shift_type(self, name, start="08:00:00", end="17:00:00"):
		if not frappe.db.exists("Shift Type", name):
			frappe.get_doc(
				{
					"doctype": "Shift Type",
					"__newname": name,
					"start_time": start,
					"end_time": end,
					"enable_auto_attendance": 0,
				}
			).insert(ignore_permissions=True)
		return name

	def _assign_shift(self, shift, start_date, employee=None):
		frappe.get_doc(
			{
				"doctype": "Shift Assignment",
				"employee": employee or self.employee,
				"company": self.company,
				"shift_type": shift,
				"start_date": start_date,
				"status": "Active",
			}
		).insert(ignore_permissions=True).submit()

	def _alerts_for(self, checkin):
		return [c for c in self._alert_calls if c[0] == checkin]

	def _alert(self, checkin):
		"""Control MX Attendance Alert de la incidencia (o None)."""
		name = frappe.db.exists("MX Attendance Alert", {"employee_checkin": checkin})
		return frappe.get_doc("MX Attendance Alert", name) if name else None

	# ---------------------------------------------------------------- casos
	def test_alert_after_shift_end(self):
		self._set_settings()
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		self.assertEqual(len(self._alerts_for(c)), 1)
		alert = self._alert(c)
		self.assertIsNotNone(alert)
		self.assertTrue(alert.aviso_enviado_el)

	def test_dedup_no_duplicate(self):
		self._set_settings()
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		alerts.check_open_journeys(as_of=AFTER)  # segunda corrida: no re-avisa
		self.assertEqual(len(self._alerts_for(c)), 1)

	def test_within_tolerance_no_alert(self):
		self._set_settings(tolerancia_minutos=120)  # cutoff 19:00
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)  # 17:30 < 19:00
		self.assertEqual(len(self._alerts_for(c)), 0)
		self.assertIsNone(self._alert(c))

	def test_complete_journey_no_alert(self):
		self._set_settings()
		c_in = self._checkin(f"{D} 09:00:00", "IN")
		c_out = self._checkin(f"{D} 17:05:00", "OUT")
		alerts.check_open_journeys(as_of=AFTER)
		self.assertEqual(len(self._alerts_for(c_in)), 0)
		self.assertEqual(len(self._alerts_for(c_out)), 0)
		self.assertIsNone(self._alert(c_in))

	def test_no_shift_no_alert(self):
		self._set_settings()
		c = self._checkin(f"{D} 09:00:00", "IN", with_shift=False)
		alerts.check_open_journeys(as_of=AFTER)
		self.assertEqual(len(self._alerts_for(c)), 0)

	def test_alerts_off(self):
		self._set_settings(alerta_activa=0)
		self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		self.assertEqual(self._alert_calls, [])

	def test_escalation(self):
		self._set_settings(escalamiento_activo=1, horas_escalamiento=4)
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)  # N0
		self.assertEqual(len(self._alerts_for(c)), 1)
		alerts.check_open_journeys(as_of=ESCALATE_AFTER)  # N2
		self.assertEqual(len(self._alerts_for(c)), 2)
		self.assertTrue(self._alert(c).escalamiento_enviado_el)
		# Tercera corrida: no re-escala.
		alerts.check_open_journeys(as_of=ESCALATE_AFTER)
		self.assertEqual(len(self._alerts_for(c)), 2)

	def test_resolution_on_out(self):
		self._set_settings()
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		self.assertEqual(len(self._alerts_for(c)), 1)
		# Aparece la salida -> jornada completa -> resuelta: no se envían más avisos.
		self._checkin(f"{D} 18:00:00", "OUT")
		alerts.check_open_journeys(as_of=f"{D} 19:00:00")
		self.assertEqual(len(self._alerts_for(c)), 1)

	def test_resolution_on_regularization(self):
		self._set_settings()
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		before = len(self._alerts_for(c))
		# Regularización aprobada -> resuelta: sin nuevo aviso.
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
		alerts.check_open_journeys(as_of=f"{D} 20:00:00")
		self.assertEqual(len(self._alerts_for(c)), before)  # no nuevo aviso

	# ---------------------------------------------------------------- F07-F13: destinatarios y defaults
	def test_defaults_meta(self):
		meta = frappe.get_meta("MX Attendance Settings")
		self.assertFalse(meta.issingle)  # ya no es Single: una configuración por empresa
		self.assertTrue(meta.get_field("company").reqd)
		self.assertTrue(meta.get_field("company").unique)  # sin duplicados por empresa
		self.assertEqual(meta.get_field("alerta_activa").default, "1")  # F07
		self.assertEqual(meta.get_field("tolerancia_minutos").default, "15")  # F08
		self.assertTrue(meta.get_field("responsable_rrhh").reqd)  # RR. HH. obligatorio por empresa
		# Sin selectores excluyentes (F11):
		self.assertIsNone(meta.get_field("destinatario_adicional"))
		self.assertIsNone(meta.get_field("escalar_a"))

	def test_rrhh_always_notified(self):
		self._set_settings(responsable_rrhh="Administrator")
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		self.assertIn("Administrator", self._recipients_for(c))

	def test_employee_always_notified(self):
		email = self._ensure_user()
		frappe.db.set_value("Employee", self.employee, "user_id", email)
		self._set_settings(responsable_rrhh="Administrator")
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		recips = self._recipients_for(c)
		self.assertIn(email, recips)  # empleado
		self.assertIn("Administrator", recips)  # RR. HH.

	def test_supervisor_notified_when_configured(self):
		sup_email = self._ensure_user()
		supervisor = _ensure_employee(f"MXsup {frappe.generate_hash(length=6)}", self.company)
		frappe.db.set_value("Employee", supervisor, "user_id", sup_email)
		frappe.db.set_value("Employee", self.employee, "reports_to", supervisor)
		self._set_settings(notificar_supervisor=1)
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		self.assertIn(sup_email, self._recipients_for(c))

	def test_no_reports_to_does_not_block(self):
		# Supervisor activado pero el empleado no tiene Reports To: no bloquea; RR. HH. sí recibe.
		self._set_settings(notificar_supervisor=1, responsable_rrhh="Administrator")
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		self.assertIn("Administrator", self._recipients_for(c))

	def test_additional_user_notified(self):
		extra = self._ensure_user()
		self._set_settings(notificar_usuario_adicional=1, usuario_adicional=extra)
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		self.assertIn(extra, self._recipients_for(c))

	def test_dedup_same_user_multiple_roles(self):
		# Mismo User como empleado, RR. HH. y usuario adicional -> una sola notificación.
		email = self._ensure_user()
		frappe.db.set_value("Employee", self.employee, "user_id", email)
		self._set_settings(responsable_rrhh=email, notificar_usuario_adicional=1, usuario_adicional=email)
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		self.assertEqual(self._recipients_for(c), {email})  # sin duplicados

	def test_no_rrhh_no_crash_no_alert(self):
		# Alertas activas pero sin responsable de RR. HH. de la empresa: no falla y no envía.
		s = self._set_settings(responsable_rrhh="Administrator")
		frappe.db.set_value("MX Attendance Settings", s.name, "responsable_rrhh", None)
		frappe.clear_document_cache("MX Attendance Settings", s.name)
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)  # no debe lanzar
		self.assertEqual(len(self._alerts_for(c)), 0)

	# ---------------------------------------------------------------- multiempresa
	def test_two_companies_separate_recipients(self):
		# Empresa A (self.company) con responsable A; Empresa B con responsable B.
		rrhh_a = self._ensure_user()
		self._set_settings(company=self.company, responsable_rrhh=rrhh_a)
		company_b = _ensure_named_company("MX Test Co B", "MXB")
		rrhh_b = self._ensure_user()
		self._set_settings(company=company_b, responsable_rrhh=rrhh_b)
		# El empleado del test está en la empresa A: solo debe notificarse al responsable de A.
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		recips = self._recipients_for(c)
		self.assertIn(rrhh_a, recips)
		self.assertNotIn(rrhh_b, recips)  # nunca el responsable de otra empresa

	def test_missing_company_settings_skips(self):
		# Empleado de una empresa SIN configuración: no alerta, no falla, no usa destinatarios de otra.
		self._set_settings(company=self.company, responsable_rrhh="Administrator")  # otra empresa SÍ tiene
		company_c = _ensure_named_company("MX Test Co C", "MXC")
		emp_c = _ensure_employee(f"MXc {frappe.generate_hash(length=6)}", company_c)
		c = self._checkin(f"{D} 09:00:00", "IN", employee=emp_c)
		alerts.check_open_journeys(as_of=AFTER)  # no debe lanzar
		self.assertEqual(len(self._alerts_for(c)), 0)

	def test_escalation_goes_to_rrhh(self):
		self._set_settings(escalamiento_activo=1, horas_escalamiento=4, responsable_rrhh="Administrator")
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)  # N0
		alerts.check_open_journeys(as_of=ESCALATE_AFTER)  # N2
		# El escalamiento (segunda llamada) incluye a RR. HH.
		self.assertIn("Administrator", self._recipients_for(c))
		self.assertEqual(len(self._alerts_for(c)), 2)

	# ---------------------------------------------------------------- control de incidencia (dedup/concurrencia)
	def test_unique_incidence_per_checkin(self):
		# El índice único por marcaje garantiza una sola incidencia (base de la seguridad concurrente).
		# Con `autoname=hash` (para soportar filas de ausencia sin `employee_checkin`), el duplicado lo
		# rechaza el índice único de columna → `UniqueValidationError` (no un choque de nombre).
		c = self._checkin(f"{D} 09:00:00", "IN")
		frappe.get_doc({"doctype": "MX Attendance Alert", "employee_checkin": c}).insert(
			ignore_permissions=True
		)
		dup = frappe.get_doc({"doctype": "MX Attendance Alert", "employee_checkin": c})
		self.assertRaises(frappe.exceptions.UniqueValidationError, dup.insert)

	def test_interrupted_send_is_retriable(self):
		# Si el envío se interrumpe, el control NO queda sellado -> el siguiente ciclo reintenta sin duplicar.
		self._set_settings()
		c = self._checkin(f"{D} 09:00:00", "IN")

		def _boom(*a, **k):
			raise RuntimeError("interrupción simulada durante el envío")

		original = alerts._send_alert
		alerts._send_alert = _boom
		try:
			self.assertRaises(RuntimeError, alerts.check_open_journeys, as_of=AFTER)
		finally:
			alerts._send_alert = original
		# El control existe pero SIN sello (el sello va después del envío) -> reintetable.
		alert = self._alert(c)
		self.assertIsNotNone(alert)
		self.assertIsNone(alert.aviso_enviado_el)
		# Reintento normal (con el envío restaurado + el monkeypatch de captura de setUp): avisa una vez.
		original2 = alerts._send_alert
		alerts._send_alert = lambda recipients, subject, message, checkin: self._alert_calls.append(
			(checkin, tuple(sorted(recipients)), subject, message)
		)
		try:
			alerts.check_open_journeys(as_of=AFTER)
		finally:
			alerts._send_alert = original2
		self.assertEqual(len(self._alerts_for(c)), 1)
		self.assertTrue(self._alert(c).aviso_enviado_el)

	def test_message_includes_employee_and_journey_data(self):
		# El mensaje (plantilla por defecto) debe identificar empleado, empresa y jornada.
		email = self._ensure_user()
		frappe.db.set_value("Employee", self.employee, "user_id", email)
		emp = frappe.db.get_value(
			"Employee", self.employee, ["employee_name", "employee_number"], as_dict=True
		)
		self._set_settings()
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)
		msgs = self._messages_for(c)
		self.assertTrue(msgs)
		subject, body = msgs[0]
		blob = f"{subject} {body}"
		self.assertIn(emp.employee_name, blob)
		self.assertIn("17:00", blob)  # hora esperada de salida (shift_end)

	# ---------------------------------------------------------------- incidencia ATRASADA (recuperada tras interrupción)
	BACKLOG_ASOF = "2026-03-18 10:00:00"  # > fin de turno (D 17:00) + 24 h

	def test_backlog_rrhh_only_no_employee_no_escalation(self):
		# Recuperada > 24 h después: informe SOLO a RR. HH., sin aviso urgente al empleado ni escalamiento.
		email = self._ensure_user()
		frappe.db.set_value("Employee", self.employee, "user_id", email)
		self._set_settings(escalamiento_activo=1, horas_escalamiento=4, responsable_rrhh="Administrator")
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=self.BACKLOG_ASOF)
		# Un único envío, solo a RR. HH. (NO al empleado).
		self.assertEqual(len(self._alerts_for(c)), 1)
		recips = self._recipients_for(c)
		self.assertIn("Administrator", recips)
		self.assertNotIn(email, recips)  # el empleado NO recibe aviso urgente atrasado
		alert = self._alert(c)
		self.assertTrue(alert.atrasada_informada_el)
		# Sellada para que el flujo ordinario no dispare aviso al empleado ni escalamiento.
		self.assertTrue(alert.aviso_enviado_el)
		self.assertTrue(alert.escalamiento_enviado_el)
		# Contenido dirigido a RR. HH. (histórico), NO el aviso ordinario al empleado.
		subject, body = self._messages_for(c)[0]
		self.assertIn("recuperada", subject.lower())
		self.assertIn("RR. HH.", body)
		self.assertNotIn("Estimado", body)  # no simula aviso urgente al empleado

	def test_backlog_usa_plantilla_historica_de_gui(self):
		# Si RR. HH. configura `plantilla_historica` (Email Template desde GUI), se usa ESA.
		tpl = f"MX Historica QA {frappe.generate_hash(length=5)}"
		frappe.get_doc(
			{
				"doctype": "Email Template",
				"name": tpl,
				"subject": "HIST {{ employee_name }}",
				"use_html": 1,
				"response_html": "<p>Informe RR. HH. histórico de {{ employee_name }}.</p>",
			}
		).insert(ignore_permissions=True)
		self._set_settings(plantilla_historica=tpl)
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=self.BACKLOG_ASOF)
		subject, _body = self._messages_for(c)[0]
		self.assertTrue(subject.startswith("HIST "))  # usó la plantilla de GUI, no el default

	def test_backlog_mensaje_por_defecto_sin_plantilla(self):
		# Sin `plantilla_historica` configurada → mensaje por defecto embebido para RR. HH.
		# (NO usa la plantilla ordinaria del empleado 'MX Aviso Jornada Abierta').
		self._set_settings()  # sin plantilla_historica
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=self.BACKLOG_ASOF)
		subject, body = self._messages_for(c)[0]
		self.assertIn("recuperada", subject.lower())
		self.assertNotIn("Estimado", body)

	def test_backlog_dedup_and_no_later_escalation(self):
		self._set_settings(escalamiento_activo=1, horas_escalamiento=4)
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=self.BACKLOG_ASOF)
		alerts.check_open_journeys(as_of="2026-03-18 20:00:00")  # corrida posterior: no re-informa ni escala
		self.assertEqual(len(self._alerts_for(c)), 1)

	def test_recent_within_24h_still_alerts_employee(self):
		# Frontera: recuperada el MISMO día (< 24 h) → flujo normal: el empleado SÍ recibe el aviso.
		email = self._ensure_user()
		frappe.db.set_value("Employee", self.employee, "user_id", email)
		self._set_settings(responsable_rrhh="Administrator")
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)  # 17:30 del mismo día
		self.assertIn(email, self._recipients_for(c))  # empleado notificado (vigente)
		self.assertIsNone(self._alert(c).atrasada_informada_el)  # no es atrasada

	# ---------------------------------------------------------------- aviso inmediato: inició el siguiente turno
	# (tolerancia enorme para aislar el aviso de "turno siguiente" del aviso ordinario por fin de turno)
	NEXT_IN = "2026-03-17 09:00:00"
	NEXT_SS = "2026-03-17 08:00:00"
	NEXT_SE = "2026-03-17 17:00:00"
	NEXT_ASOF = "2026-03-17 09:05:00"

	def test_next_shift_immediate_alert(self):
		self._set_settings(tolerancia_minutos=100000, responsable_rrhh="Administrator")
		c = self._checkin(f"{D} 09:00:00", "IN")  # jornada abierta del día D
		self._checkin_window(self.NEXT_IN, "IN", self.NEXT_SS, self.NEXT_SE)  # inicia turno del día siguiente
		alerts.check_open_journeys(as_of=self.NEXT_ASOF)
		# Avisa de inmediato (pese a la tolerancia enorme, que impide el aviso ordinario).
		self.assertEqual(len(self._alerts_for(c)), 1)
		alert = self._alert(c)
		self.assertTrue(alert.aviso_turno_siguiente_el)
		self.assertIsNone(alert.aviso_enviado_el)  # el ordinario NO se disparó (dentro de tolerancia)
		self.assertIn("Administrator", self._recipients_for(c))

	def test_next_shift_dedup(self):
		self._set_settings(tolerancia_minutos=100000)
		c = self._checkin(f"{D} 09:00:00", "IN")
		self._checkin_window(self.NEXT_IN, "IN", self.NEXT_SS, self.NEXT_SE)
		alerts.check_open_journeys(as_of=self.NEXT_ASOF)
		alerts.check_open_journeys(as_of=self.NEXT_ASOF)  # segunda corrida: no re-avisa
		self.assertEqual(len(self._alerts_for(c)), 1)

	def test_next_shift_regularized_no_alert(self):
		self._set_settings(tolerancia_minutos=100000)
		c = self._checkin(f"{D} 09:00:00", "IN")
		self._checkin_window(self.NEXT_IN, "IN", self.NEXT_SS, self.NEXT_SE)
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
		alerts.check_open_journeys(as_of=self.NEXT_ASOF)
		self.assertEqual(len(self._alerts_for(c)), 0)  # regularizada → no se alerta
		self.assertIsNone(self._alert(c))

	def test_next_shift_rest_day_no_immediate(self):
		# Sin turno siguiente (descanso): no hay aviso inmediato; solo el ordinario tras el fin de turno.
		self._set_settings(tolerancia_minutos=0)
		c = self._checkin(f"{D} 09:00:00", "IN")
		alerts.check_open_journeys(as_of=AFTER)  # 17:30, sin turno siguiente
		alert = self._alert(c)
		self.assertIsNotNone(alert)
		self.assertTrue(alert.aviso_enviado_el)  # ordinario sí
		self.assertIsNone(alert.aviso_turno_siguiente_el)  # inmediato NO

	def test_next_shift_nocturnal(self):
		# Turno nocturno: jornada abierta D 22:00→D+1 06:00; el siguiente turno nocturno inicia D+1 22:00.
		self._set_settings(tolerancia_minutos=100000)
		c = self._checkin_window(f"{D} 22:00:00", "IN", f"{D} 22:00:00", "2026-03-17 06:00:00")
		self._checkin_window("2026-03-17 22:00:00", "IN", "2026-03-17 22:00:00", "2026-03-18 06:00:00")
		alerts.check_open_journeys(as_of="2026-03-17 22:05:00")
		self.assertEqual(len(self._alerts_for(c)), 1)
		self.assertTrue(self._alert(c).aviso_turno_siguiente_el)

	def test_next_shift_scheduled_without_checkin(self):
		# El aviso inmediato se dispara al iniciar el SIGUIENTE TURNO PROGRAMADO, SIN un nuevo Check-in.
		shift = self._ensure_shift_type("MX QA 08-17")
		self._assign_shift(shift, "2026-03-15")  # cubre D (16) y el día siguiente (17)
		self._set_settings(tolerancia_minutos=100000)  # aísla del aviso ordinario
		# Jornada abierta del día D (IN, turno 08-17); NO se crea marcaje del día siguiente.
		c = self._checkin_window(f"{D} 08:30:00", "IN", f"{D} 08:00:00", f"{D} 17:00:00")
		alerts.check_open_journeys(as_of="2026-03-17 09:00:00")  # dentro del turno programado del día 17
		self.assertEqual(len(self._alerts_for(c)), 1)
		self.assertTrue(self._alert(c).aviso_turno_siguiente_el)

	def test_next_shift_marcajes_intact(self):
		self._set_settings(tolerancia_minutos=100000)
		c = self._checkin(f"{D} 09:00:00", "IN")
		n = self._checkin_window(self.NEXT_IN, "IN", self.NEXT_SS, self.NEXT_SE)
		before = {
			x: frappe.db.get_value("Employee Checkin", x, ["employee", "time", "log_type"], as_dict=True)
			for x in (c, n)
		}
		alerts.check_open_journeys(as_of=self.NEXT_ASOF)
		for x in (c, n):
			after = frappe.db.get_value("Employee Checkin", x, ["employee", "time", "log_type"], as_dict=True)
			self.assertEqual(before[x], after)

	# ---------------------------------------------------------------- retiro del patch de plantillas
	def test_patch_de_plantillas_retirado(self):
		import os

		patches = open(os.path.join(frappe.get_app_path("hrms_mexico"), "patches.txt")).read()
		self.assertNotIn("create_default_alert_templates", patches)
		self.assertFalse(
			os.path.exists(
				os.path.join(
					frappe.get_app_path("hrms_mexico"), "patches", "create_default_alert_templates.py"
				)
			)
		)

	def test_render_no_depende_de_plantillas_del_patch(self):
		# Instalación nueva sin el patch: si la Email Template no existe, se usa el mensaje embebido.
		journey = {
			"employee": self.employee,
			"company": self.company,
			"date": D,
			"in_time": f"{D} 09:00:00",
			"shift": None,
			"shift_end": SHIFT_END,
		}
		subject, body = alerts._render_message("Plantilla Inexistente QA", journey, kind="aviso")
		self.assertTrue(subject and body)  # fallback embebido, sin depender del patch
