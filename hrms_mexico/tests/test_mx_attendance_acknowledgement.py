# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Etapa 4 / ADR-0006 — acuse del empleado sobre un MX Attendance Summary confirmado.

Tests autocontenidos. Verifican: acuse ligado a resumen CONFIRMADO, identidad/fecha/versión, una sola
escritura, inmutabilidad (sin cancel/amend), estados Conforme/Inconforme/Pendiente, aislamiento entre
empleados (permisos), y que el acuse NO toca el resumen ni genera Attendance (compat R4/R7/R8).
"""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico.overrides import acknowledgement as ack_perm
from hrms_mexico.tests.utils import as_user, ensure_employee_user

DAY = "2026-07-06"  # lunes
NEXT = "2026-07-07"


def _ensure_gender(gender="Male"):
	if not frappe.db.exists("Gender", gender):
		frappe.get_doc({"doctype": "Gender", "gender": gender}).insert(ignore_permissions=True)
	return gender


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


class TestMXAttendanceAcknowledgement(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _ensure_company()
		frappe.db.commit()  # nosemgrep -- datos base del test

	def setUp(self):
		self.employee = _ensure_employee(f"MXK {frappe.generate_hash(length=8)}", self.company)

	def _checkin(self, dt, log_type):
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

	def _confirmed_summary(self, employee=None):
		emp = employee or self.employee
		# jornada completa para poder confirmar (sin jornadas abiertas ni solicitudes pendientes)
		for t, lt in [("09:00:00", "IN"), ("17:00:00", "OUT")]:
			frappe.get_doc(
				{
					"doctype": "Employee Checkin",
					"employee": emp,
					"time": f"{DAY} {t}",
					"log_type": lt,
					"skip_auto_attendance": 1,
				}
			).insert()
		s = frappe.get_doc(
			{
				"doctype": "MX Attendance Summary",
				"employee": emp,
				"period_start": DAY,
				"period_end": DAY,
			}
		)
		s.flags.as_of = f"{NEXT} 08:00:00"
		s.insert()
		s.submit()
		return s

	def _acuse(self, summary, resultado="Conforme", submit=True, **kw):
		# D1: el acuse lo crea el PROPIO trabajador (sin suplantación). Se ejecuta como su usuario.
		user = ensure_employee_user(summary.employee)
		with as_user(user):
			doc = frappe.get_doc(
				{
					"doctype": "MX Attendance Acknowledgement",
					"mx_attendance_summary": summary.name,
					"resultado": resultado,
					**kw,
				}
			)
			doc.insert(ignore_permissions=True)
			if submit:
				doc.submit()
		return doc

	# ----------------------------------------------------------------- casos
	def test_acuse_conforme_sobre_resumen_confirmado(self):
		s = self._confirmed_summary()
		a = self._acuse(s, "Conforme")
		self.assertEqual(a.docstatus, 1)
		self.assertEqual(a.employee, self.employee)
		# D1: el acuse lo registra el PROPIO trabajador → `usuario` = usuario vinculado al empleado.
		self.assertEqual(a.usuario, frappe.db.get_value("Employee", self.employee, "user_id"))
		self.assertTrue(a.fecha_acuse)
		self.assertTrue(a.resumen_version)  # versión mostrada del resumen

	def test_acuse_sobre_resumen_borrador_bloqueado(self):
		# Resumen en borrador (no confirmado) → no se puede acusar.
		s = frappe.get_doc(
			{
				"doctype": "MX Attendance Summary",
				"employee": self.employee,
				"period_start": DAY,
				"period_end": DAY,
			}
		)
		s.flags.as_of = f"{NEXT} 08:00:00"
		s.insert()
		self.assertEqual(s.docstatus, 0)
		self.assertRaises(frappe.ValidationError, self._acuse, s, "Conforme")

	def test_una_sola_escritura(self):
		s = self._confirmed_summary()
		self._acuse(s, "Conforme")
		self.assertRaises(frappe.ValidationError, self._acuse, s, "Conforme")

	def test_acuse_no_se_cancela(self):
		s = self._confirmed_summary()
		a = self._acuse(s, "Conforme")
		self.assertRaises(frappe.ValidationError, a.cancel)
		self.assertEqual(frappe.db.get_value("MX Attendance Acknowledgement", a.name, "docstatus"), 1)

	def test_amend_deshabilitado(self):
		meta = frappe.get_meta("MX Attendance Acknowledgement")
		self.assertIsNone(meta.get_field("amended_from"))
		for p in meta.permissions:
			self.assertFalse(p.amend, msg=f"amend debería estar deshabilitado para {p.role}")
			self.assertFalse(p.cancel, msg=f"cancel debería estar deshabilitado para {p.role}")

	def test_inconforme_no_modifica_resumen(self):
		s = self._confirmed_summary()
		dias_antes = len(s.days)
		a = self._acuse(s, "Inconforme", observaciones="No estoy de acuerdo con el día 06.")
		self.assertEqual(a.resultado, "Inconforme")
		# El resumen permanece confirmado e intacto (el acuse no lo modifica ni lo rectifica).
		self.assertEqual(frappe.db.get_value("MX Attendance Summary", s.name, "docstatus"), 1)
		self.assertEqual(len(frappe.get_doc("MX Attendance Summary", s.name).days), dias_antes)

	def test_no_genera_attendance_ni_toca_marcajes(self):
		s = self._confirmed_summary()
		att_antes = frappe.db.count("Attendance", {"employee": self.employee})
		self._acuse(s, "Conforme")
		self.assertEqual(frappe.db.count("Attendance", {"employee": self.employee}), att_antes)

	def test_aislamiento_entre_empleados(self):
		# Usuario ligado al empleado A ve solo lo suyo; no accede al acuse de B.
		email = f"mxk_{frappe.generate_hash(length=6)}@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "MX Emp",
					"send_welcome_email": 0,
					"roles": [{"role": "Employee"}],
				}
			).insert(ignore_permissions=True)
		frappe.db.set_value("Employee", self.employee, "user_id", email)

		cond = ack_perm.get_permission_query_conditions(email)
		self.assertIn(self.employee, cond)  # restringido a SU empleado

		# Acuse de OTRO empleado → has_permission False para este usuario.
		otro = _ensure_employee(f"MXK-otro {frappe.generate_hash(length=6)}", self.company)
		s_otro = self._confirmed_summary(employee=otro)
		a_otro = self._acuse(s_otro, "Conforme")
		self.assertFalse(ack_perm.has_permission(a_otro, "read", email))

	def test_privilegiado_ve_todo(self):
		# Administrator/HR no se restringen (consulta/expediente).
		self.assertEqual(ack_perm.get_permission_query_conditions("Administrator"), "")
