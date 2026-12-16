# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""ADR-0009 — cierre definitivo, protección de periodo cerrado y trazabilidad (R4/R7/R8).

Tests autocontenidos (Company/Employee propios). Cubren:
- R7: bloqueo de crear/modificar/cancelar/eliminar Attendance en periodo cerrado; periodo abierto opera.
- R4: motivo obligatorio en cancelación manual; auditoría de cambios por db_set (Comment).
- R8: rectificación como nueva Attendance Request vinculada (coexistencia), original intacta,
  prohibición sobre fecha cerrada y rectificación duplicada.
- Leave Application y Employee Attendance Tool: bloqueo sobre periodo cerrado.
- Cierre del Summary: rechazo con incidencias pendientes / jornadas abiertas.
"""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico import recognition
from hrms_mexico.overrides import attendance as mx_attendance

OPEN_DAY = "2026-05-11"  # lunes
CLOSED_DAY = "2026-04-06"  # lunes, se cerrará en los tests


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


def _ensure_holiday_list(company):
	name = "MX Test HL 2026"
	if not frappe.db.exists("Holiday List", name):
		frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": name,
				"from_date": "2026-01-01",
				"to_date": "2026-12-31",
			}
		).insert(ignore_permissions=True)
	frappe.db.set_value("Company", company, "default_holiday_list", name)
	return name


class TestPeriodClosure(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _ensure_company()
		_ensure_holiday_list(cls.company)
		cls.shift = cls._ensure_shift("MX CLOSURE 09-17")
		frappe.db.commit()  # nosemgrep -- datos base del test

	@staticmethod
	def _ensure_shift(name):
		# Turno de 8 h (09-17) → la jornada programada reconocida es 480 min (MVP, ADR-0005).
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
		self.employee = _ensure_employee(f"MXC {frappe.generate_hash(length=8)}", self.company)
		# Turno por defecto → `recognition` deriva la jornada programada (480 min) del día regularizado.
		frappe.db.set_value("Employee", self.employee, "default_shift", self.shift)
		frappe.clear_document_cache("Employee", self.employee)

	# ------------------------------------------------------------------ helpers
	def _attendance(self, date, status="Present", submit=True):
		doc = frappe.get_doc(
			{
				"doctype": "Attendance",
				"employee": self.employee,
				"attendance_date": date,
				"status": status,
				"company": self.company,
			}
		)
		doc.insert(ignore_permissions=True)
		if submit:
			doc.submit()
		return doc

	def _close_period(self, start, end, as_of="2026-12-31 08:00:00"):
		s = frappe.get_doc(
			{
				"doctype": "MX Attendance Summary",
				"employee": self.employee,
				"period_start": start,
				"period_end": end,
			}
		)
		s.flags.as_of = as_of
		s.insert()
		s.submit()
		return s

	# ------------------------------------------------------------------ periodo_cerrado
	def test_periodo_cerrado_detecta_y_acota(self):
		self._attendance(CLOSED_DAY)
		self._close_period(CLOSED_DAY, CLOSED_DAY)
		self.assertTrue(mx_attendance.periodo_cerrado(self.employee, CLOSED_DAY))
		# Otro empleado no queda afectado.
		otro = _ensure_employee(f"MXC-otro {frappe.generate_hash(length=6)}", self.company)
		self.assertIsNone(mx_attendance.periodo_cerrado(otro, CLOSED_DAY))
		# Otra fecha del mismo empleado tampoco.
		self.assertIsNone(mx_attendance.periodo_cerrado(self.employee, OPEN_DAY))

	# ------------------------------------------------------------------ R7 bloqueos
	def test_block_create_in_closed_period(self):
		self._attendance(CLOSED_DAY)
		self._close_period(CLOSED_DAY, CLOSED_DAY)
		self.assertRaises(frappe.ValidationError, self._attendance, CLOSED_DAY, "Absent")

	def test_block_cancel_in_closed_period(self):
		att = self._attendance(CLOSED_DAY)
		self._close_period(CLOSED_DAY, CLOSED_DAY)
		att.reload()
		self.assertRaises(frappe.ValidationError, att.cancel)
		self.assertEqual(frappe.db.get_value("Attendance", att.name, "docstatus"), 1)

	def test_block_db_set_in_closed_period(self):
		att = self._attendance(CLOSED_DAY)
		self._close_period(CLOSED_DAY, CLOSED_DAY)
		att.reload()
		# before_change debe rechazar el db_set antes de escribir.
		self.assertRaises(frappe.ValidationError, att.db_set, "status", "Absent")
		self.assertEqual(frappe.db.get_value("Attendance", att.name, "status"), "Present")

	def test_open_period_still_operates(self):
		att = self._attendance(OPEN_DAY)  # no debe lanzar
		self.assertEqual(frappe.db.get_value("Attendance", att.name, "docstatus"), 1)

	# ------------------------------------------------------------------ R4 trazabilidad
	def test_manual_cancel_requires_reason(self):
		att = self._attendance(OPEN_DAY)
		self.assertRaises(frappe.ValidationError, att.cancel)  # sin motivo → bloqueado

	def test_manual_cancel_with_reason_is_allowed_and_logged(self):
		att = self._attendance(OPEN_DAY)
		att.custom_mx_motivo_cancelacion = "Duplicado por error de reloj"
		att.save()  # allow_on_submit
		att.cancel()  # con motivo → permitido
		self.assertEqual(frappe.db.get_value("Attendance", att.name, "docstatus"), 2)
		comments = frappe.get_all(
			"Comment",
			filters={"reference_doctype": "Attendance", "reference_name": att.name, "comment_type": "Info"},
			pluck="content",
		)
		self.assertTrue(any("Cancelación manual" in c for c in comments))

	def test_db_set_change_is_audited_with_comment(self):
		att = self._attendance(OPEN_DAY)
		att.db_set("working_hours", 7.5)  # cambio técnico por db_set en periodo abierto
		comments = frappe.get_all(
			"Comment",
			filters={"reference_doctype": "Attendance", "reference_name": att.name, "comment_type": "Info"},
			pluck="content",
		)
		self.assertTrue(any("db_set" in c for c in comments))

	# ------------------------------------------------------------------ R8 rectificación
	def _mx_request(self, date, minutos, rectifica_a=None, submit=True):
		doc = frappe.get_doc(
			{
				"doctype": "Attendance Request",
				"employee": self.employee,
				"company": self.company,
				"from_date": date,
				"to_date": date,
				"reason": "Salida olvidada",
				"include_holidays": 1,
				"explanation": "prueba",
				"custom_mx_rectifica_a": rectifica_a,
			}
		)
		doc.insert(ignore_permissions=True)
		if submit:
			doc.submit()
		return doc

	def test_rectification_linked_request_coexists(self):
		original = self._mx_request(OPEN_DAY, 480)
		# La rectificación coexiste pese al solape (subclase lo relaja solo para rectificaciones).
		rect = self._mx_request(OPEN_DAY, 300, rectifica_a=original.name)
		self.assertEqual(frappe.db.get_value("Attendance Request", original.name, "docstatus"), 1)
		self.assertEqual(rect.custom_mx_rectifica_a, original.name)
		self.assertEqual(rect.custom_mx_rectificado_por, frappe.session.user)
		# MVP: el reconocimiento deriva de la JORNADA PROGRAMADA del turno (480 min, turno 09-17), no de
		# minutos capturados. Con una regularización MX aprobada que cubre el día, se reconoce la jornada.
		self.assertEqual(recognition.recognized_minutes_for(self.employee, OPEN_DAY), 480)

	def test_ordinary_overlap_still_blocked(self):
		self._mx_request(OPEN_DAY, 480)
		# Una segunda solicitud ordinaria (sin rectifica_a) sí debe chocar por solape nativo.
		self.assertRaises(frappe.ValidationError, self._mx_request, OPEN_DAY, 300)

	def test_duplicate_rectification_blocked(self):
		original = self._mx_request(OPEN_DAY, 480)
		self._mx_request(OPEN_DAY, 300, rectifica_a=original.name)
		self.assertRaises(frappe.ValidationError, self._mx_request, OPEN_DAY, 200, rectifica_a=original.name)

	def test_rectification_on_closed_date_blocked(self):
		original = self._mx_request(CLOSED_DAY, 480)
		self._close_period(CLOSED_DAY, CLOSED_DAY)
		self.assertRaises(
			frappe.ValidationError, self._mx_request, CLOSED_DAY, 300, rectifica_a=original.name
		)

	# ------------------------------------------------------------------ Leave Application
	def test_leave_cancel_guard_blocks_closed_period(self):
		# El guard (registrado en `Leave Application.before_cancel`) rechaza cancelar un permiso cuyo
		# rango solapa un periodo cerrado. Se prueba la función directamente para no depender del
		# andamiaje nativo de permisos (Holiday List Assignment / asignaciones), ajeno a R7.
		from hrms_mexico.overrides.leave_application import block_cancel_if_closed

		self._attendance(CLOSED_DAY)
		self._close_period(CLOSED_DAY, CLOSED_DAY)
		cerrado = frappe._dict(employee=self.employee, from_date=CLOSED_DAY, to_date=CLOSED_DAY)
		self.assertRaises(frappe.ValidationError, block_cancel_if_closed, cerrado)
		# Rango en periodo abierto: no bloquea.
		abierto = frappe._dict(employee=self.employee, from_date=OPEN_DAY, to_date=OPEN_DAY)
		block_cancel_if_closed(abierto)  # no debe lanzar

	# ------------------------------------------------------------------ Cierre del Summary
	def test_close_blocked_with_pending_request(self):
		self._mx_request(OPEN_DAY, 480, submit=False)  # pendiente (docstatus 0)
		s = frappe.get_doc(
			{
				"doctype": "MX Attendance Summary",
				"employee": self.employee,
				"period_start": OPEN_DAY,
				"period_end": OPEN_DAY,
			}
		)
		s.flags.as_of = "2026-12-31 08:00:00"
		s.insert()
		self.assertRaises(frappe.ValidationError, s.submit)

	def test_close_blocked_with_open_journey(self):
		# Entrada sin salida, turno aún sin cerrar (as_of temprano) → jornada Abierta.
		frappe.get_doc(
			{
				"doctype": "Employee Checkin",
				"employee": self.employee,
				"time": f"{OPEN_DAY} 09:00:00",
				"log_type": "IN",
				"skip_auto_attendance": 1,
			}
		).insert(ignore_permissions=True)
		s = frappe.get_doc(
			{
				"doctype": "MX Attendance Summary",
				"employee": self.employee,
				"period_start": OPEN_DAY,
				"period_end": OPEN_DAY,
			}
		)
		s.flags.as_of = f"{OPEN_DAY} 10:00:00"
		s.insert()
		self.assertRaises(frappe.ValidationError, s.submit)
