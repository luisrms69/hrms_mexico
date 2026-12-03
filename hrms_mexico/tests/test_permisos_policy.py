# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Política de permisos hrms_mexico v0.5.0 (ADR-0011).

Verifica (positivo/negativo, multi-rol):
- No suplantación ABSOLUTA del acuse (ni tercero, ni Administrator).
- `get_proposed_period` restringido a RR. HH. + control por Company.
- Inmutabilidad de borrado (a prueba de Administrator) de Settings y Alert.
- La matriz declarativa (DocPerm JSON) coincide con la política aprobada.
"""

import json
import os

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico import periods
from hrms_mexico.tests.utils import as_user, ensure_employee_user

DAY = "2026-07-06"
NEXT = "2026-07-07"
APP = frappe.get_app_path("hrms_mexico")


def _ensure_gender(g="Male"):
	if not frappe.db.exists("Gender", g):
		frappe.get_doc({"doctype": "Gender", "gender": g}).insert(ignore_permissions=True)
	return g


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


def _perm_rows(doctype_folder):
	f = os.path.join(APP, "hrms_mexico", "doctype", doctype_folder, doctype_folder + ".json")
	d = json.load(open(f))
	return {p["role"]: p for p in d.get("permissions", [])}


class TestPermisosPolicy(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _ensure_company()
		frappe.db.commit()  # nosemgrep -- datos base del test

	def setUp(self):
		self.employee = _ensure_employee(f"MXP {frappe.generate_hash(length=8)}", self.company)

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
			{"doctype": "MX Attendance Summary", "employee": emp, "period_start": DAY, "period_end": DAY}
		)
		s.flags.as_of = f"{NEXT} 08:00:00"
		s.insert()
		s.submit()
		return s

	# ---------------------------------------------------- no suplantación (D1)
	def test_suplantacion_por_tercero_bloqueada(self):
		s = self._confirmed_summary()
		otro = _ensure_employee(f"MXP-x {frappe.generate_hash(length=6)}", self.company)
		intruso = ensure_employee_user(otro)
		with as_user(intruso):
			a = frappe.get_doc(
				{
					"doctype": "MX Attendance Acknowledgement",
					"mx_attendance_summary": s.name,
					"resultado": "Conforme",
				}
			)
			self.assertRaises(frappe.ValidationError, a.insert, ignore_permissions=True)

	def test_create_sin_rol_employee_bloqueado(self):
		# El hook devuelve True en `create` (no veta), PERO el DocPerm base sigue mandando: un usuario
		# SIN rol Employee no puede crear el acuse, aun siendo el dueño vinculado (no debilita permisos).
		s = self._confirmed_summary()
		email = f"mxp_norole_{frappe.generate_hash(length=6)}@example.com"
		if not frappe.db.exists("User", email):
			u = frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "SinRol",
					"user_type": "System User",
					"send_welcome_email": 0,
					"enabled": 1,
				}
			)
			u.flags.ignore_validate = True
			u.insert(ignore_permissions=True)  # SIN rol Employee
		frappe.db.set_value("Employee", s.employee, "user_id", email)  # dueño → suplantación NO es el motivo
		frappe.clear_cache(user=email)
		with as_user(email):
			self.assertNotIn("Employee", frappe.get_roles(email))
			a = frappe.get_doc(
				{
					"doctype": "MX Attendance Acknowledgement",
					"mx_attendance_summary": s.name,
					"resultado": "Conforme",
				}
			)
			# insert NORMAL (sin ignore_permissions) → DocPerm 'create' denegado (no tiene rol Employee).
			self.assertRaises(frappe.PermissionError, a.insert)

	def test_suplantacion_por_administrator_bloqueada(self):
		# D1 absoluta: ni Administrator puede crear el acuse de otro empleado.
		s = self._confirmed_summary()  # employee sin user propio salvo que se vincule
		a = frappe.get_doc(
			{
				"doctype": "MX Attendance Acknowledgement",
				"mx_attendance_summary": s.name,
				"resultado": "Conforme",
			}
		)
		# session.user == Administrator != employee.user_id
		self.assertRaises(frappe.ValidationError, a.insert, ignore_permissions=True)

	# ---------------------------------------------------- get_proposed_period
	def test_get_proposed_period_rrhh_ok(self):
		res = periods.get_proposed_period(self.company)  # como Administrator (RR. HH. + Company)
		self.assertIn("period_start", res)

	def test_get_proposed_period_employee_bloqueado(self):
		email = f"mxp_emp_{frappe.generate_hash(length=6)}@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "Emp",
					"send_welcome_email": 0,
					"roles": [{"role": "Employee"}],
				}
			).insert(ignore_permissions=True)
		with as_user(email):
			self.assertRaises(frappe.PermissionError, periods.get_proposed_period, self.company)

	# ---------------------------------------------------- inmutabilidad de borrado (guards)
	def test_settings_no_se_borra_ni_admin(self):
		name = frappe.db.get_value("MX Attendance Settings", {"company": self.company}, "name")
		if not name:
			doc = frappe.get_doc(
				{
					"doctype": "MX Attendance Settings",
					"company": self.company,
					"responsable_rrhh": "Administrator",
				}
			)
			doc.insert(ignore_permissions=True)
			name = doc.name
		# como Administrator (bypassa DocPerm) → el guard on_trash igual bloquea
		self.assertEqual(frappe.session.user, "Administrator")
		self.assertRaises(frappe.ValidationError, frappe.delete_doc, "MX Attendance Settings", name)

	def test_alert_no_se_borra_ni_admin(self):
		chk = frappe.get_doc(
			{
				"doctype": "Employee Checkin",
				"employee": self.employee,
				"time": f"{DAY} 09:00:00",
				"log_type": "IN",
				"skip_auto_attendance": 1,
			}
		).insert()
		alert = frappe.get_doc({"doctype": "MX Attendance Alert", "employee_checkin": chk.name}).insert(
			ignore_permissions=True
		)
		self.assertRaises(frappe.ValidationError, frappe.delete_doc, "MX Attendance Alert", alert.name)

	# ---------------------------------------------------- matriz declarativa (JSON)
	def test_matriz_settings(self):
		r = _perm_rows("mx_attendance_settings")
		for role in ("System Manager", "HR Manager"):
			self.assertEqual(r[role].get("delete", 0), 0, f"{role} no debe borrar Settings")
			self.assertTrue(r[role].get("write"))
		self.assertIn("HR User", r)
		self.assertTrue(r["HR User"].get("read"))
		self.assertFalse(r["HR User"].get("write", 0))
		self.assertFalse(r["HR User"].get("create", 0))

	def test_matriz_alert(self):
		r = _perm_rows("mx_attendance_alert")
		self.assertEqual(r["System Manager"].get("delete", 0), 0)
		self.assertIn("HR User", r)
		self.assertTrue(r["HR User"].get("read"))
		self.assertFalse(r["HR User"].get("write", 0))

	def test_matriz_summary_hruser_no_submit(self):
		r = _perm_rows("mx_attendance_summary")
		self.assertTrue(r["HR User"].get("create"))
		self.assertFalse(r["HR User"].get("submit", 0), "HR User NO confirma cierres")
		self.assertTrue(r["HR Manager"].get("submit"), "HR Manager SÍ confirma cierres")
		self.assertFalse(r["Employee"].get("write", 0))

	def test_matriz_acuse_systemmanager_readonly(self):
		r = _perm_rows("mx_attendance_acknowledgement")
		for k in ("write", "create", "submit", "delete"):
			self.assertFalse(r["System Manager"].get(k, 0), f"System Manager NO debe {k} el acuse (D1)")
		self.assertTrue(r["Employee"].get("create") and r["Employee"].get("submit"))
		self.assertFalse(r["HR Manager"].get("write", 0))
		self.assertFalse(r["HR User"].get("write", 0))
