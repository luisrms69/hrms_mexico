# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Alertas de omisión de entrada (turno iniciado + tolerancia sin registro de entrada).

Intra-día; distinta de la llegada tarde (sí hubo marcaje) y de la ausencia total (fin de día). Reutiliza
la API nativa (Shift Assignment / get_employee_shift / should_mark_attendance). Verifican: detección tras
`shift_start + omision_tolerancia_minutos`; sin aviso dentro de tolerancia; exclusión si hay marcaje de
entrada, festivo, permiso aprobado o regularización; dedup por clave natural (independiente de la
ausencia); escalamiento configurable que se detiene si el empleado marca entrada; destinatarios; toggle
apagado por defecto; y coexistencia con la ausencia total el mismo día. Las entregas (`_send_alert`) se
interceptan.
"""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico import alerts

D = "2026-03-16"  # lunes
SHIFT_START = f"{D} 08:00:00"
ASOF = f"{D} 09:00:00"  # > 08:00 + 30 min tolerancia
ESCALATE_ASOF = f"{D} 13:00:00"  # aviso + 4 h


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


class TestMissingEntryAlerts(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _ensure_company()
		cls.shift = cls._ensure_shift("MX OMI 08-17")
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
		self.employee = _ensure_employee(f"MXOmi {frappe.generate_hash(length=8)}", self.company)
		# Asignación de UN solo día (D) para aislar el día objetivo de la ventana de búsqueda.
		frappe.get_doc(
			{
				"doctype": "Shift Assignment",
				"employee": self.employee,
				"company": self.company,
				"shift_type": self.shift,
				"start_date": D,
				"end_date": D,
				"status": "Active",
			}
		).insert(ignore_permissions=True).submit()
		# Intercepta la entrega; `ref` = empleado (la omisión no tiene Attendance). Filtra por empleado.
		self._calls = []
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
			alerta_activa=0,
			responsable_rrhh="Administrator",
			notificar_supervisor=0,
			notificar_usuario_adicional=0,
			usuario_adicional=None,
			horas_escalamiento=4,
			escalar_usuario_adicional=0,
			usuario_escalamiento=None,
			aviso_omision_entrada_activa=1,
			omision_tolerancia_minutos=30,
			omision_notificar_empleado=0,
			omision_escalamiento_activo=0,
			plantilla_omision=None,
		)
		base.update(kw)
		for k, v in base.items():
			setattr(s, k, v)
		s.save(ignore_permissions=True)
		frappe.clear_document_cache("MX Attendance Settings", s.name)
		return s

	def _checkin(self, dt, employee=None):
		return (
			frappe.get_doc(
				{
					"doctype": "Employee Checkin",
					"employee": employee or self.employee,
					"time": dt,
					"log_type": "IN",
					"skip_auto_attendance": 1,
				}
			)
			.insert()
			.name
		)

	def _ensure_user(self, email=None):
		email = email or f"mxomi_{frappe.generate_hash(length=6)}@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "MX Omi",
					"send_welcome_email": 0,
					"roles": [{"role": "Employee"}],
				}
			).insert(ignore_permissions=True)
		return email

	def _my_calls(self):
		return [c for c in self._calls if c[0] == self.employee]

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
	def test_missing_entry_alerts_rrhh(self):
		self._set_settings()
		alerts.check_missing_entries(as_of=ASOF)
		self.assertEqual(len(self._my_calls()), 1)
		self.assertIn("Administrator", self._recipients())
		self.assertTrue(self._alert().omision_entrada_avisada_el)

	def test_within_tolerance_no_alert(self):
		self._set_settings(omision_tolerancia_minutos=120)  # cutoff 10:00
		alerts.check_missing_entries(as_of=ASOF)  # 09:00 < 10:00
		self.assertEqual(self._my_calls(), [])
		self.assertIsNone(self._alert())

	def test_has_checkin_no_alert(self):
		self._set_settings()
		self._checkin(f"{D} 08:10:00")  # registró entrada → no es omisión
		alerts.check_missing_entries(as_of=ASOF)
		self.assertEqual(self._my_calls(), [])

	def test_dedup_no_duplicate(self):
		self._set_settings()
		alerts.check_missing_entries(as_of=ASOF)
		alerts.check_missing_entries(as_of=ASOF)
		self.assertEqual(len(self._my_calls()), 1)

	def test_off_no_alert(self):
		self._set_settings(aviso_omision_entrada_activa=0)
		alerts.check_missing_entries(as_of=ASOF)
		self.assertEqual(self._my_calls(), [])
		self.assertIsNone(self._alert())

	def test_regularized_no_alert(self):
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
		alerts.check_missing_entries(as_of=ASOF)
		self.assertEqual(self._my_calls(), [])

	def test_employee_notified_when_configured(self):
		email = self._ensure_user()
		frappe.db.set_value("Employee", self.employee, "user_id", email)
		self._set_settings(omision_notificar_empleado=1)
		alerts.check_missing_entries(as_of=ASOF)
		self.assertIn(email, self._recipients())

	def test_employee_not_notified_by_default(self):
		email = self._ensure_user()
		frappe.db.set_value("Employee", self.employee, "user_id", email)
		self._set_settings(omision_notificar_empleado=0)
		alerts.check_missing_entries(as_of=ASOF)
		self.assertNotIn(email, self._recipients())
		self.assertIn("Administrator", self._recipients())

	def test_supervisor_notified_when_configured(self):
		sup_email = self._ensure_user()
		supervisor = _ensure_employee(f"MXsupO {frappe.generate_hash(length=6)}", self.company)
		frappe.db.set_value("Employee", supervisor, "user_id", sup_email)
		frappe.db.set_value("Employee", self.employee, "reports_to", supervisor)
		self._set_settings(notificar_supervisor=1)
		alerts.check_missing_entries(as_of=ASOF)
		self.assertIn(sup_email, self._recipients())

	def test_escalation(self):
		self._set_settings(omision_escalamiento_activo=1, horas_escalamiento=4)
		alerts.check_missing_entries(as_of=ASOF)  # aviso
		self.assertEqual(len(self._my_calls()), 1)
		alerts.check_missing_entries(as_of=ESCALATE_ASOF)  # escalamiento (aviso + 4 h)
		self.assertEqual(len(self._my_calls()), 2)
		self.assertTrue(self._alert().omision_escalamiento_el)
		alerts.check_missing_entries(as_of=ESCALATE_ASOF)  # no re-escala
		self.assertEqual(len(self._my_calls()), 2)

	def test_escalation_stops_if_entry_registered(self):
		self._set_settings(omision_escalamiento_activo=1, horas_escalamiento=4)
		alerts.check_missing_entries(as_of=ASOF)  # aviso inicial
		self.assertEqual(len(self._my_calls()), 1)
		# El empleado registra su entrada tardíamente → deja de ser candidato → no escala.
		self._checkin(f"{D} 10:00:00")
		alerts.check_missing_entries(as_of=ESCALATE_ASOF)
		self.assertEqual(len(self._my_calls()), 1)
		self.assertIsNone(self._alert().omision_escalamiento_el)

	def test_no_escalation_when_off(self):
		self._set_settings(omision_escalamiento_activo=0, horas_escalamiento=4)
		alerts.check_missing_entries(as_of=ASOF)
		alerts.check_missing_entries(as_of=ESCALATE_ASOF)
		self.assertEqual(len(self._my_calls()), 1)

	def test_message_default(self):
		emp = frappe.db.get_value("Employee", self.employee, "employee_name")
		self._set_settings()
		alerts.check_missing_entries(as_of=ASOF)
		_ref, _recips, subject, body = self._my_calls()[0]
		self.assertIn(emp, f"{subject} {body}")
		self.assertIn("omisión", subject.lower())

	def test_coexists_with_absence_independent_seals(self):
		# Omisión y ausencia el mismo día = incidencias distintas con sellos independientes.
		self._set_settings(aviso_omision_entrada_activa=1, aviso_ausencia_activa=1)
		alerts.check_missing_entries(as_of=ASOF)
		att = frappe.get_doc(
			{
				"doctype": "Attendance",
				"employee": self.employee,
				"attendance_date": D,
				"status": "Absent",
				"company": self.company,
				"shift": self.shift,
			}
		).insert(ignore_permissions=True)
		att.submit()
		alerts.check_total_absences(as_of=f"{D} 18:00:00")
		a = self._alert()
		self.assertTrue(a.omision_entrada_avisada_el)  # sello de omisión
		self.assertTrue(a.ausencia_avisada_el)  # sello de ausencia (misma fila, clave natural)
