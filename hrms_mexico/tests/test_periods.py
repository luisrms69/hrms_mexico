# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Bloque 5 — periodicidad del documento de asistencia (semanal / quincenal / mensual).

Verifica el corte PROPUESTO por `hrms_mexico.periods.propose_period` según la configuración de la
empresa. No modifica resúmenes: solo calcula fechas propuestas.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

from hrms_mexico import periods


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


def _set_settings(company, periodicidad, dia_inicio=None):
	name = frappe.db.get_value("MX Attendance Settings", {"company": company}, "name")
	doc = frappe.get_doc("MX Attendance Settings", name) if name else frappe.new_doc("MX Attendance Settings")
	doc.company = company
	doc.periodicidad = periodicidad
	if dia_inicio:
		doc.dia_inicio_semana = dia_inicio
	doc.responsable_rrhh = "Administrator"
	doc.save(ignore_permissions=True)
	frappe.clear_cache(doctype="MX Attendance Settings")
	return doc


class TestPeriods(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _ensure_company()
		frappe.db.commit()  # nosemgrep -- datos base del test

	def test_quincenal_default_sin_configuracion(self):
		# Sin MX Attendance Settings → Quincenal por defecto (1-15 / 16-fin).
		company_sin = "Compañía Inexistente XZ"
		s, e = periods.propose_period(company_sin, "2026-07-10")
		self.assertEqual((str(s), str(e)), ("2026-07-01", "2026-07-15"))
		s, e = periods.propose_period(company_sin, "2026-07-20")
		self.assertEqual((str(s), str(e)), ("2026-07-16", "2026-07-31"))

	def test_quincenal_configurada(self):
		_set_settings(self.company, "Quincenal")
		s, e = periods.propose_period(self.company, "2026-02-20")  # feb (fin = 28)
		self.assertEqual((str(s), str(e)), ("2026-02-16", "2026-02-28"))

	def test_mensual(self):
		_set_settings(self.company, "Mensual")
		s, e = periods.propose_period(self.company, "2026-07-10")
		self.assertEqual((str(s), str(e)), ("2026-07-01", "2026-07-31"))

	def test_semanal_inicio_lunes(self):
		_set_settings(self.company, "Semanal", dia_inicio="Lunes")
		# 2026-07-08 es miércoles → semana lun 06 … dom 12.
		s, e = periods.propose_period(self.company, "2026-07-08")
		self.assertEqual(getdate(s).weekday(), 0)
		self.assertEqual((str(s), str(e)), ("2026-07-06", "2026-07-12"))

	def test_semanal_inicio_domingo(self):
		_set_settings(self.company, "Semanal", dia_inicio="Domingo")
		# 2026-07-08 miércoles → semana dom 05 … sáb 11.
		s, e = periods.propose_period(self.company, "2026-07-08")
		self.assertEqual((str(s), str(e)), ("2026-07-05", "2026-07-11"))
