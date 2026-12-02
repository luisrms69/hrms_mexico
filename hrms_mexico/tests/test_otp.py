# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Bloque 5 — núcleo OTP de un solo uso (firma electrónica simple reforzada).

Verifica: generación + verificación correcta, un solo uso, código incorrecto, invalidación por intentos
y que el código no se expone/persiste (solo se guarda un hash en caché)."""

import frappe
from frappe.tests import IntegrationTestCase

from hrms_mexico import otp


class TestOTP(IntegrationTestCase):
	def setUp(self):
		self.scope = f"test:{frappe.generate_hash(length=10)}"

	def tearDown(self):
		otp.invalidate(self.scope)

	def test_generar_y_verificar(self):
		code = otp.generate(self.scope)
		self.assertRegex(code, r"^\d{6}$")
		self.assertTrue(otp.verify(self.scope, code))

	def test_un_solo_uso(self):
		code = otp.generate(self.scope)
		self.assertTrue(otp.verify(self.scope, code))
		# Segundo intento con el mismo código ya consumido → inválido.
		self.assertFalse(otp.verify(self.scope, code))

	def test_codigo_incorrecto(self):
		otp.generate(self.scope)
		self.assertFalse(otp.verify(self.scope, "000000"))

	def test_invalidacion_por_intentos(self):
		code = otp.generate(self.scope)
		for _ in range(otp._MAX_ATTEMPTS):
			self.assertFalse(otp.verify(self.scope, "999999"))
		# Agotados los intentos, ni siquiera el código correcto vale.
		self.assertFalse(otp.verify(self.scope, code))

	def test_codigo_no_persiste_en_cache(self):
		code = otp.generate(self.scope)
		cached = frappe.cache().get_value(otp._cache_key(self.scope))
		self.assertIsInstance(cached, dict)
		self.assertNotIn(code, str(cached))  # solo hash + sal, nunca el código
		self.assertNotIn("code", cached)

	def test_sin_generar_falla(self):
		self.assertFalse(otp.verify(self.scope, "123456"))
