# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Script Report `MX Diagnostico de Configuracion` — solo lectura.

Verifica que detecta configuraciones a revisar (turno en First/Last, Auto Attendance desactivada) y que
clasifica como **Advertencia** (no Error) lo que es válido para otra modalidad. No modifica nada.
"""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico.hrms_mexico.report.mx_diagnostico_de_configuracion.mx_diagnostico_de_configuracion import (
	execute,
)


class TestConfigReport(IntegrationTestCase):
	def _ensure_shift(self, name):
		if frappe.db.exists("Shift Type", name):
			return name
		return (
			frappe.get_doc(
				{
					"doctype": "Shift Type",
					"__newname": name,
					"start_time": "09:00:00",
					"end_time": "17:00:00",
					"enable_auto_attendance": 0,
					"working_hours_calculation_based_on": "First Check-in and Last Check-out",
					"determine_check_in_and_check_out": "Alternating entries as IN and OUT during the same shift",
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def test_report_runs_and_flags_shift_config(self):
		shift = self._ensure_shift("MX QA First Last")
		columns, rows = execute()
		# Estructura read-only correcta.
		self.assertEqual(len(columns), 6)
		self.assertTrue(isinstance(rows, list) and rows)
		# Detecta el método First/Last de ese turno como Advertencia (no Error).
		calc = [r for r in rows if r["registro"] == shift and "Cálculo de horas" in r["area"]]
		self.assertTrue(calc, "debe advertir sobre el método First/Last del turno")
		self.assertEqual(calc[0]["tipo"], "Advertencia")
		# Detecta Auto Attendance desactivada como Advertencia.
		auto = [r for r in rows if r["registro"] == shift and "Auto Attendance" in r["area"]]
		self.assertTrue(auto)
		self.assertEqual(auto[0]["tipo"], "Advertencia")

	def test_report_timezone_rows_present(self):
		# Siempre reporta el estado de la zona horaria global (OK o Error).
		_, rows = execute()
		tz = [r for r in rows if "Zona horaria global" in r["area"]]
		self.assertTrue(tz)
		self.assertIn(tz[0]["tipo"], ("OK", "Error"))
