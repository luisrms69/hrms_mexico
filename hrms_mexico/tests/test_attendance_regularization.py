# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Etapa 3 / ADR-0005 — regularización vía `Attendance Request` MX.

Tests autocontenidos. Verifican: una fecha por solicitud, reconocimiento desde la solicitud aprobada,
sustitución (no suma) en el resumen, evidencia original intacta, autorizador registrado al aprobar,
y rectificación de un resumen confirmado mediante nueva versión (amend) conservando la anterior.
"""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico import recognition

DAY = "2026-03-09"  # lunes, pasado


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


class TestAttendanceRegularization(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _ensure_company()
		cls.shift = cls._ensure_shift("MX REG 09-17")
		frappe.db.commit()  # nosemgrep -- datos base del test

	@staticmethod
	def _ensure_shift(name):
		# Turno de 8 h (09-17) → jornada programada reconocida = 480 min (MVP, ADR-0005).
		if not frappe.db.exists("Shift Type", name):
			frappe.get_doc(
				{
					"doctype": "Shift Type",
					"__newname": name,
					"start_time": "09:00:00",
					"end_time": "17:00:00",
					"enable_auto_attendance": 0,
				}
			).insert(ignore_permissions=True)
		return name

	def setUp(self):
		self.employee = _ensure_employee(f"MXR {frappe.generate_hash(length=8)}", self.company)
		# Turno por defecto → `recognition` deriva la jornada programada del día regularizado.
		frappe.db.set_value("Employee", self.employee, "default_shift", self.shift)
		frappe.clear_document_cache("Employee", self.employee)

	# ---------------------------------------------------------------- helpers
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

	def _attendance_request(
		self, reason="Salida olvidada", from_date=DAY, to_date=DAY, submit=True, half_day=0
	):
		doc = frappe.get_doc(
			{
				"doctype": "Attendance Request",
				"employee": self.employee,
				"company": self.company,
				"from_date": from_date,
				"to_date": to_date,
				"reason": reason,  # motivo nativo; los motivos de incidencia MX disparan la regularización
				"include_holidays": 1,
				"explanation": "Prueba de regularización",
				"half_day": half_day,
				"half_day_date": from_date if half_day else None,
			}
		)
		doc.insert(ignore_permissions=True)
		if submit:
			doc.submit()
		return doc

	def _summary(self, start=DAY, end=DAY, as_of="2026-03-12 08:00:00"):
		doc = frappe.get_doc(
			{
				"doctype": "MX Attendance Summary",
				"employee": self.employee,
				"period_start": start,
				"period_end": end,
			}
		)
		doc.flags.as_of = as_of
		return doc.insert()

	# ---------------------------------------------------------------- casos
	def test_one_date_per_request(self):
		doc = frappe.get_doc(
			{
				"doctype": "Attendance Request",
				"employee": self.employee,
				"company": self.company,
				"from_date": DAY,
				"to_date": "2026-03-10",
				"reason": "Salida olvidada",
				"include_holidays": 1,
				"explanation": "Prueba de regularización",
			}
		)
		self.assertRaises(frappe.ValidationError, doc.insert)

	def test_non_mx_request_allows_range(self):
		# Un Attendance Request nativo (sin categoría MX) no queda limitado a una fecha por nuestra regla.
		doc = frappe.get_doc(
			{
				"doctype": "Attendance Request",
				"employee": self.employee,
				"company": self.company,
				"from_date": DAY,
				"to_date": "2026-03-10",
				"reason": "Work From Home",
				"include_holidays": 1,
			}
		)
		doc.insert(ignore_permissions=True)  # no debe lanzar por nuestra regla MX
		self.assertTrue(frappe.db.exists("Attendance Request", doc.name))

	def test_recognized_minutes_from_approved_request(self):
		# MVP: se reconoce la jornada PROGRAMADA del turno (09-17 = 480 min), no un valor capturado.
		self._attendance_request()
		self.assertEqual(recognition.recognized_minutes_for(self.employee, DAY), 480)

	def test_half_day_recognizes_half_scheduled(self):
		# Regularización MX de media jornada → la mitad de la jornada programada (240 min).
		self._attendance_request(half_day=1)
		self.assertEqual(recognition.recognized_minutes_for(self.employee, DAY), 240)

	def test_non_mx_request_is_not_recognized(self):
		self._attendance_request(reason="On Duty")  # motivo nativo, no MX
		self.assertIsNone(recognition.recognized_minutes_for(self.employee, DAY))

	def test_approver_in_native_traceability(self):
		# Ya no hay Custom Field de autorizador: el aprobador queda en la trazabilidad nativa (el submit
		# lo realiza el usuario autenticado → `modified_by`); la solicitud aprobada queda docstatus=1.
		doc = self._attendance_request()
		self.assertEqual(doc.docstatus, 1)
		self.assertEqual(
			frappe.db.get_value("Attendance Request", doc.name, "modified_by"), frappe.session.user
		)

	def test_simplified_form_autofills_to_date_and_shift(self):
		# Formulario simplificado: el empleado solo captura fecha, motivo y explicación. El hook
		# `before_validate` autocompleta `to_date` (oculto+obligatorio nativo) y `shift` (oculto) ANTES del
		# chequeo de obligatorios → no hay obligatorio-oculto que bloquee la interfaz. Se prueba el hook
		# directamente (sin insertar) para no acoplar a la maquinaria nativa de festivos.
		from frappe.utils import getdate

		from hrms_mexico.overrides import attendance_request as ar

		doc = frappe.get_doc(
			{
				"doctype": "Attendance Request",
				"employee": self.employee,
				"company": self.company,
				"from_date": DAY,
				"reason": "Salida olvidada",
				"explanation": "Olvidé marcar salida",
			}
		)
		self.assertFalse(doc.get("to_date"))
		self.assertFalse(doc.get("shift"))
		ar.before_validate(doc)
		self.assertEqual(getdate(doc.to_date), getdate(DAY))  # «Hasta la fecha» = misma fecha
		self.assertEqual(doc.shift, self.shift)  # turno del día autoobtenido

	def test_employee_can_send_to_review_but_not_approve(self):
		# Un usuario Employee SIN privilegios: crea y envía a revisión su solicitud (borrador, docstatus 0),
		# pero NO puede aprobarla/autoaprobarse (submit) — ni por GUI ni por API (submit() es la ruta común).
		from hrms_mexico.tests.utils import as_user, ensure_employee_user

		email = ensure_employee_user(self.employee)
		with as_user(email):
			doc = frappe.get_doc(
				{
					"doctype": "Attendance Request",
					"employee": self.employee,
					"company": self.company,
					"from_date": DAY,
					"to_date": DAY,
					"reason": "Salida olvidada",
					"explanation": "Olvidé marcar mi salida",
					"include_holidays": 1,
				}
			)
			doc.insert()  # como Employee (sin ignore_permissions): crear/enviar a revisión = permitido
			self.assertEqual(doc.docstatus, 0)  # queda en borrador (no aprobado)
			self.assertRaises(frappe.PermissionError, doc.submit)  # aprobar/autoaprobar = denegado
		self.assertEqual(frappe.db.get_value("Attendance Request", doc.name, "docstatus"), 0)

	def test_substitution_in_summary_replaces_not_adds(self):
		# Jornada de 4h (09-13) + regularización MX -> jornada programada 8h (sustituye, no 12).
		self._checkin(f"{DAY} 09:00:00", "IN")
		self._checkin(f"{DAY} 13:00:00", "OUT")
		self._attendance_request()
		s = self._summary()
		row = next(d for d in s.days if str(d.date) == DAY)
		self.assertEqual(row.recognized_minutes, 480)
		self.assertEqual(row.computed_hours, 8.0)
		self.assertEqual(s.total_computed_hours, 8.0)

	def test_original_checkin_preserved(self):
		c_in = self._checkin(f"{DAY} 09:00:00", "IN")
		before = frappe.db.get_value("Employee Checkin", c_in, ["time", "log_type"], as_dict=True)
		self._attendance_request()
		after = frappe.db.get_value("Employee Checkin", c_in, ["time", "log_type"], as_dict=True)
		self.assertEqual(before, after)

	# --- Prohibición de cancel/amend sobre el resumen confirmado (evidencia) ---

	def _confirmed_summary(self):
		self._checkin(f"{DAY} 09:00:00", "IN")
		self._checkin(f"{DAY} 13:00:00", "OUT")
		v1 = self._summary()
		v1.submit()
		return v1

	def test_confirmed_summary_cannot_be_cancelled(self):
		v1 = self._confirmed_summary()
		self.assertRaises(frappe.ValidationError, v1.cancel)
		self.assertEqual(frappe.db.get_value("MX Attendance Summary", v1.name, "docstatus"), 1)

	def test_confirmed_summary_cannot_be_modified(self):
		v1 = self._confirmed_summary()
		v1.period_end = "2026-03-31"
		self.assertRaises(frappe.exceptions.UpdateAfterSubmitError, v1.save)

	def test_confirmed_summary_cannot_be_deleted(self):
		v1 = self._confirmed_summary()
		self.assertRaises(frappe.exceptions.ValidationError, v1.delete)
		self.assertTrue(frappe.db.exists("MX Attendance Summary", v1.name))

	def test_amend_mechanism_disabled(self):
		# El DocType ya no tiene `amended_from` ni permiso de amend/cancel para ningún rol.
		meta = frappe.get_meta("MX Attendance Summary")
		self.assertIsNone(meta.get_field("amended_from"))
		for perm in meta.permissions:
			self.assertFalse(perm.amend, msg=f"amend debería estar deshabilitado para {perm.role}")
			self.assertFalse(perm.cancel, msg=f"cancel debería estar deshabilitado para {perm.role}")

	def test_rectification_reference_integrity(self):
		# rectifica_a debe apuntar a un resumen confirmado existente (referencia inequívoca).
		doc = frappe.get_doc(
			{
				"doctype": "MX Attendance Summary",
				"employee": self.employee,
				"period_start": DAY,
				"period_end": DAY,
				"rectifica_a": "MXAS-INEXISTENTE-000",
			}
		)
		self.assertRaises(frappe.ValidationError, doc.insert)

	def test_confirmed_summary_cannot_be_rectified(self):
		# ADR-0009: un periodo confirmado es definitivo; `create_rectification` queda deshabilitado.
		v1 = self._confirmed_summary()
		self.assertRaises(frappe.ValidationError, v1.create_rectification)
		self.assertEqual(frappe.db.get_value("MX Attendance Summary", v1.name, "docstatus"), 1)

	def test_no_regularization_on_closed_date(self):
		# ADR-0009: no se admite regularizar una fecha ya consolidada en un resumen definitivo.
		self._confirmed_summary()  # cierra DAY para el empleado
		self.assertRaises(frappe.ValidationError, self._attendance_request)
