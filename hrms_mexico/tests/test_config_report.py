# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Script Report `MX Diagnóstico de Configuración` — solo lectura (rediseño orientado a RR. HH.).

Verifica el nuevo contrato: devuelve (columns, data, message, chart, report_summary); agrupa por tema
con lenguaje común (Problema/Consecuencia/Qué hacer/Dónde); clasifica severidades reales —error (bloquea),
incompleto, deshabilitado (válido), advertencia, correcto, sin verificar—; y distingue un turno con
asistencia automática ACTIVADA pero SIN sincronización inicial (incompleto) de uno simplemente apagado
(deshabilitado). No modifica nada.
"""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico.hrms_mexico.report.mx_diagnostico_de_configuracion.mx_diagnostico_de_configuracion import (
	execute,
)


class TestConfigReport(IntegrationTestCase):
	def _ensure_shift(self, name, enable_auto=0, last_sync=None):
		if frappe.db.exists("Shift Type", name):
			return name
		doc = frappe.get_doc(
			{
				"doctype": "Shift Type",
				"__newname": name,
				"start_time": "09:00:00",
				"end_time": "17:00:00",
				"enable_auto_attendance": enable_auto,
				"process_attendance_after": "2026-12-01",
				"determine_check_in_and_check_out": "Alternating entries as IN and OUT during the same shift",
				"working_hours_calculation_based_on": "First Check-in and Last Check-out",
			}
		)
		if last_sync:
			doc.last_sync_of_checkin = last_sync
		return doc.insert(ignore_permissions=True).name

	def _run(self):
		out = execute()
		self.assertEqual(len(out), 5, "execute debe devolver (columns, data, message, chart, report_summary)")
		columns, data, message, _chart, summary = out
		return columns, data, message, summary

	def test_shape_and_summary(self):
		columns, data, message, summary = self._run()
		# Seis columnas amigables (no una tabla técnica con más columnas).
		self.assertEqual(
			[c["fieldname"] for c in columns],
			["tema", "estado", "problema", "consecuencia", "accion", "donde"],
		)
		self.assertTrue(isinstance(data, list) and data)
		# Resumen con "Estado general" y cabecera HTML (semáforo).
		labels = [s["label"] for s in summary]
		self.assertIn("Estado general", labels)
		self.assertIsInstance(message, str)
		self.assertTrue(message.strip().startswith("<"))
		# Cada fila lleva los campos operativos para RR. HH.
		for r in data:
			for k in ("tema", "estado", "problema"):
				self.assertIn(k, r)

	def test_distingue_incompleto_de_deshabilitado(self):
		# Turno ACTIVADO pero SIN sincronización → "Incompleto" (bloquea el procesamiento del turno).
		s_on = self._ensure_shift("MX QA AutoON NoSync", enable_auto=1, last_sync=None)
		# Turno APAGADO → "Deshabilitado" (puede ser válido, no bloquea).
		s_off = self._ensure_shift("MX QA AutoOFF", enable_auto=0)
		_c, data, _m, _s = self._run()
		inc = [r for r in data if s_on in r["problema"]]
		off = [r for r in data if s_off in r["problema"]]
		self.assertTrue(inc and any("Incompleto" in r["estado"] for r in inc))
		self.assertTrue(off and any("Deshabilitado" in r["estado"] for r in off))

	def test_temas_presentes(self):
		_c, data, _m, _s = self._run()
		temas = {r["tema"] for r in data}
		# Deben existir los temas clave para RR. HH.
		self.assertTrue(any("Procesamiento automático" in t for t in temas))
		self.assertTrue(any("Turnos y marcajes" in t for t in temas))

	def test_estado_general_refleja_severidad(self):
		# El estado general debe ser uno de los tres veredictos legibles.
		_c, _d, _m, summary = self._run()
		general = next(s for s in summary if s["label"] == "Estado general")
		self.assertIn(general["value"], ("No puede operar", "Opera con observaciones", "Listo para operar"))

	# ---------------------------------------------------------------- aviso de ausencia total
	def _company(self):
		return frappe.db.get_value("Company", {}, "name")

	def _set_settings(self, **kw):
		company = self._company()
		name = frappe.db.exists("MX Attendance Settings", {"company": company})
		s = (
			frappe.get_doc("MX Attendance Settings", name)
			if name
			else frappe.new_doc("MX Attendance Settings")
		)
		s.company = company
		# Reset de plantillas (Link) para no arrastrar referencias colgantes entre tests (sin aislamiento
		# por rollback en este banco): otro test deja una plantilla inexistente y rompería el save aquí.
		base = dict(
			alerta_activa=0,
			responsable_rrhh="Administrator",
			aviso_ausencia_activa=0,
			aviso_omision_entrada_activa=0,
			plantilla_ausencia=None,
			plantilla_omision=None,
		)
		base.update(kw)
		for k, v in base.items():
			setattr(s, k, v)
		s.save(ignore_permissions=True)
		frappe.clear_document_cache("MX Attendance Settings", s.name)
		return s

	def test_ausencia_desactivada_por_defecto_es_deshabilitado(self):
		self._set_settings(aviso_ausencia_activa=0)
		_c, data, _m, _s = self._run()
		filas = [r for r in data if "ausencia total desactivado" in r["problema"]]
		self.assertTrue(filas and all("Deshabilitado" in r["estado"] for r in filas))

	def test_ausencia_activa_sin_responsable_es_error(self):
		# `responsable_rrhh` es obligatorio: se guarda con responsable y luego se vacía por db (como F01).
		s = self._set_settings(aviso_ausencia_activa=1)
		frappe.db.set_value("MX Attendance Settings", s.name, "responsable_rrhh", None)
		frappe.clear_document_cache("MX Attendance Settings", s.name)
		_c, data, _m, _s = self._run()
		filas = [r for r in data if "ausencia total activo SIN responsable" in r["problema"]]
		self.assertTrue(filas and any("Error" in r["estado"] for r in filas))

	def test_ausencia_escalamiento_incompleto(self):
		self._set_settings(aviso_ausencia_activa=1, ausencia_escalamiento_activo=1, horas_escalamiento=0)
		_c, data, _m, _s = self._run()
		filas = [r for r in data if "escalamiento de ausencia activo sin" in r["problema"]]
		self.assertTrue(filas and any("Incompleto" in r["estado"] for r in filas))

	def test_ausencia_plantilla_inexistente_es_advertencia(self):
		# Referencia colgante (plantilla borrada tras asignarse): se simula por db para evitar la
		# validación del Link al guardar.
		s = self._set_settings(aviso_ausencia_activa=1)
		frappe.db.set_value(
			"MX Attendance Settings", s.name, "plantilla_ausencia", "MX Plantilla Inexistente QA"
		)
		frappe.clear_document_cache("MX Attendance Settings", s.name)
		_c, data, _m, _s = self._run()
		filas = [r for r in data if "plantilla de ausencia total" in r["problema"]]
		self.assertTrue(filas and any("Advertencia" in r["estado"] for r in filas))

	# ---------------------------------------------------------------- aviso de omisión de entrada
	def test_omision_desactivada_por_defecto_es_deshabilitado(self):
		self._set_settings(aviso_omision_entrada_activa=0)
		_c, data, _m, _s = self._run()
		filas = [r for r in data if "omisión de entrada desactivado" in r["problema"]]
		self.assertTrue(filas and all("Deshabilitado" in r["estado"] for r in filas))

	def test_omision_activa_sin_responsable_es_error(self):
		s = self._set_settings(aviso_omision_entrada_activa=1)
		frappe.db.set_value("MX Attendance Settings", s.name, "responsable_rrhh", None)
		frappe.clear_document_cache("MX Attendance Settings", s.name)
		_c, data, _m, _s = self._run()
		filas = [r for r in data if "omisión de entrada activo SIN responsable" in r["problema"]]
		self.assertTrue(filas and any("Error" in r["estado"] for r in filas))

	def test_omision_escalamiento_incompleto(self):
		self._set_settings(
			aviso_omision_entrada_activa=1, omision_escalamiento_activo=1, horas_escalamiento=0
		)
		_c, data, _m, _s = self._run()
		filas = [r for r in data if "escalamiento de omisión activo sin" in r["problema"]]
		self.assertTrue(filas and any("Incompleto" in r["estado"] for r in filas))
