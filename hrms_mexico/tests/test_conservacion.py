# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Bloque 5 — *seam* de conservación del expediente (ADR-0010), sin backend WORM todavía.

Verifica: en modo de prueba (WORM inactiva) el acuse se conserva como evidencia LOCAL sin WORM
(`QA local (sin WORM)`); si se activa la conservación WORM sin backend configurado/verificado, la
conservación definitiva queda BLOQUEADA (no se declara conservado en falso).
"""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico import conservacion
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


def _set_worm(company, activa):
	name = frappe.db.get_value("MX Attendance Settings", {"company": company}, "name")
	doc = frappe.get_doc("MX Attendance Settings", name) if name else frappe.new_doc("MX Attendance Settings")
	doc.company = company
	doc.responsable_rrhh = "Administrator"
	doc.conservacion_worm_activa = 1 if activa else 0
	doc.save(ignore_permissions=True)
	frappe.clear_cache(doctype="MX Attendance Settings")


class TestConservacion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _ensure_company()
		frappe.db.commit()  # nosemgrep -- datos base del test

	def setUp(self):
		self.employee = _ensure_employee(f"MXC {frappe.generate_hash(length=8)}", self.company)
		_set_worm(self.company, activa=False)

	def tearDown(self):
		_set_worm(self.company, activa=False)

	def _confirmed_summary(self):
		for t, lt in [("09:00:00", "IN"), ("17:00:00", "OUT")]:
			frappe.get_doc(
				{
					"doctype": "Employee Checkin",
					"employee": self.employee,
					"time": f"{DAY} {t}",
					"log_type": lt,
					"skip_auto_attendance": 1,
				}
			).insert()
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
		s.submit()
		return s

	def _acuse(self, summary):
		return frappe.get_doc(
			{
				"doctype": "MX Attendance Acknowledgement",
				"mx_attendance_summary": summary.name,
				"resultado": "Conforme",
			}
		)

	def test_qa_local_sin_worm(self):
		s = self._confirmed_summary()
		user = ensure_employee_user(s.employee)
		with as_user(user):
			a = self._acuse(s)
			a.insert(ignore_permissions=True)
			a.submit()
		self.assertEqual(a.estado_conservacion, conservacion.ESTADO_QA)
		self.assertTrue(a.documento)  # evidencia de prueba: archivo privado de Frappe
		self.assertEqual(len(a.hash_documento), 64)

	def test_worm_activa_sin_backend_bloquea(self):
		s = self._confirmed_summary()
		_set_worm(self.company, activa=True)
		user = ensure_employee_user(s.employee)
		with as_user(user):
			a = self._acuse(s)
			a.insert(ignore_permissions=True)
			# Producción WORM declarada pero sin backend verificado → conservación definitiva bloqueada.
			self.assertRaises(frappe.ValidationError, a.submit)
		self.assertFalse(conservacion._worm_backend_disponible())
