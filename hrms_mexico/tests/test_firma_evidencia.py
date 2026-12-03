# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Bloque 5 — documento individual (PDF), integridad (hash), firma reforzada por OTP y aislamiento.

Verifica: generación/conservación del PDF del resumen, integridad del hash SHA-256, que el acuse
conserva la evidencia de forma inmutable, que la firma reforzada marca `otp_validado`, que un OTP
inválido se rechaza, que una inconformidad exige observaciones y que el documento individual queda
aislado por empleado.
"""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico import documento, firma, otp
from hrms_mexico.overrides import summary as summary_perm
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


def _ensure_employee(first_name, company, user_id=None):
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
				"user_id": user_id,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


class TestFirmaEvidencia(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _ensure_company()
		frappe.db.commit()  # nosemgrep -- datos base del test

	def setUp(self):
		self.employee = _ensure_employee(f"MXF {frappe.generate_hash(length=8)}", self.company)

	def _confirmed_summary(self, employee=None):
		emp = employee or self.employee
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

	# --------------------------------------------------------------- documento/hash
	def test_pdf_y_hash(self):
		s = self._confirmed_summary()
		pdf = documento.build_pdf(s)
		self.assertTrue(pdf[:5] == b"%PDF-", "el documento debe ser un PDF")
		h1 = documento.sha256_hex(pdf)
		self.assertEqual(len(h1), 64)
		# Determinismo del hash sobre los mismos bytes; cambia si el contenido cambia.
		self.assertEqual(h1, documento.sha256_hex(pdf))
		self.assertNotEqual(h1, documento.sha256_hex(pdf + b"x"))

	def test_acuse_desk_conserva_evidencia(self):
		s = self._confirmed_summary()
		user = ensure_employee_user(s.employee)
		with as_user(user):
			a = frappe.get_doc(
				{
					"doctype": "MX Attendance Acknowledgement",
					"mx_attendance_summary": s.name,
					"resultado": "Conforme",
				}
			)
			a.insert(ignore_permissions=True)
			a.submit()
		self.assertEqual(a.firma_tipo, "Simple (Desk)")
		self.assertEqual(len(a.hash_documento), 64)
		self.assertTrue(a.documento)  # PDF adjunto
		self.assertFalse(a.otp_validado)
		# El PDF quedó como archivo PRIVADO adjunto al acuse (expediente/descarga con permisos).
		f = frappe.get_all(
			"File",
			filters={"attached_to_doctype": a.doctype, "attached_to_name": a.name},
			fields=["is_private"],
		)
		self.assertTrue(f and f[0].is_private == 1)

	# --------------------------------------------------------------- firma reforzada (OTP)
	def test_registrar_acuse_con_otp_valido(self):
		s = self._confirmed_summary()
		user = ensure_employee_user(s.employee)
		with as_user(user):
			scope = f"{user}:{s.name}"
			code = otp.generate(scope)
			name = firma.registrar_acuse(s.name, "Conforme", otp_code=code)
		a = frappe.get_doc("MX Attendance Acknowledgement", name)
		self.assertEqual(a.firma_tipo, "Simple reforzada (OTP)")
		self.assertTrue(a.otp_validado)
		self.assertEqual(len(a.hash_documento), 64)

	def test_registrar_acuse_con_otp_invalido_falla(self):
		s = self._confirmed_summary()
		user = ensure_employee_user(s.employee)
		with as_user(user):
			self.assertRaises(
				frappe.ValidationError, firma.registrar_acuse, s.name, "Conforme", otp_code="000000"
			)

	def test_registrar_acuse_ajeno_bloqueado(self):
		# D1: un tercero (no el dueño) no puede registrar el acuse (sin suplantación).
		s = self._confirmed_summary()
		otro = _ensure_employee(f"MXF-x {frappe.generate_hash(length=6)}", self.company)
		intruso = ensure_employee_user(otro)
		with as_user(intruso):
			self.assertRaises(frappe.PermissionError, firma.registrar_acuse, s.name, "Conforme")

	def test_inconforme_requiere_observaciones(self):
		s = self._confirmed_summary()
		user = ensure_employee_user(s.employee)
		with as_user(user):
			a = frappe.get_doc(
				{
					"doctype": "MX Attendance Acknowledgement",
					"mx_attendance_summary": s.name,
					"resultado": "Inconforme",
				}
			)
			self.assertRaises(frappe.ValidationError, a.insert, ignore_permissions=True)

	# --------------------------------------------------------------- aislamiento del documento
	def test_aislamiento_documento_por_empleado(self):
		email = f"mxf_{frappe.generate_hash(length=6)}@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "MX Doc",
					"send_welcome_email": 0,
					"roles": [{"role": "Employee"}],
				}
			).insert(ignore_permissions=True)
		frappe.db.set_value("Employee", self.employee, "user_id", email)

		cond = summary_perm.get_permission_query_conditions(email)
		self.assertIn(self.employee, cond)

		otro = _ensure_employee(f"MXF-otro {frappe.generate_hash(length=6)}", self.company)
		s_otro = self._confirmed_summary(employee=otro)
		self.assertFalse(summary_perm.has_permission(s_otro, "read", email))

	def test_privilegiado_ve_todos_los_documentos(self):
		self.assertEqual(summary_perm.get_permission_query_conditions("Administrator"), "")
