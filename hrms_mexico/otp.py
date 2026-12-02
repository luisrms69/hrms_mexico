# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""OTP de un solo uso para reforzar el acuse del empleado (bloque 5, firma electrónica simple reforzada).

Núcleo verificable e independiente del canal de entrega. Decisiones de seguridad:

- El código **no se persiste**: se guarda en caché (Redis) únicamente un **hash SHA-256 con sal** del
  código, con expiración corta. El dígito en claro solo existe el tiempo necesario para entregarlo por el
  canal y nunca se escribe en BD ni en el acuse.
- **Un solo uso:** al verificarse correctamente, el registro se borra de inmediato.
- **Limitado por intentos:** tras `_MAX_ATTEMPTS` fallos el registro se invalida.
- Lo único que se conserva como evidencia en el acuse es el **resultado** de la validación (fecha/hora y
  canal enmascarado), nunca el código.

La **entrega** del código a un canal previamente verificado NO se decide aquí (ver `firma.py`): este
módulo solo genera y verifica.
"""

import hashlib
import secrets

import frappe

_TTL_SEC = 300  # 5 minutos
_MAX_ATTEMPTS = 5


def _cache_key(scope):
	return f"hrms_mexico:otp:{scope}"


def _digest(salt, code):
	return hashlib.sha256(f"{salt}:{code}".encode()).hexdigest()


def generate(scope):
	"""Genera un código de 6 dígitos para `scope`, guarda solo su hash+sal en caché y lo devuelve.

	El valor devuelto es para **entregarlo por el canal verificado**; nunca debe persistirse."""
	code = f"{secrets.randbelow(10**6):06d}"
	salt = secrets.token_hex(8)
	frappe.cache().set_value(
		_cache_key(scope),
		{"salt": salt, "digest": _digest(salt, code), "attempts": 0},
		expires_in_sec=_TTL_SEC,
	)
	return code


def verify(scope, code):
	"""Verifica `code` para `scope`. True solo si coincide y no expiró; consume el código (un solo uso)."""
	key = _cache_key(scope)
	data = frappe.cache().get_value(key)
	if not data:
		return False
	if int(data.get("attempts", 0)) >= _MAX_ATTEMPTS:
		frappe.cache().delete_value(key)
		return False
	if _digest(data["salt"], str(code)) == data["digest"]:
		frappe.cache().delete_value(key)  # un solo uso
		return True
	data["attempts"] = int(data.get("attempts", 0)) + 1
	frappe.cache().set_value(key, data, expires_in_sec=_TTL_SEC)
	return False


def invalidate(scope):
	frappe.cache().delete_value(_cache_key(scope))
