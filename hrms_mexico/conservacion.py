# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Conservación del expediente de asistencia — *seam* desacoplado (bloque 5, ADR-0010).

La conservación **definitiva** aprobada para producción es **Backblaze B2 Object Lock en Compliance
Mode** (WORM). Ese backend **todavía no se desarrolla ni se configura** (sin buckets, credenciales ni
retenciones). Este módulo deja el punto de integración listo y desacoplado:

- **QA local (modo actual):** la evidencia es el **archivo privado de Frappe** ya adjunto al acuse,
  identificado **explícitamente** como evidencia de prueba **SIN protección WORM**.
- **Producción:** mientras no exista un backend WORM **configurado y verificado**, la conservación
  definitiva queda **bloqueada** (no se declara conservado en falso).

No hay cliente B2 aquí: `_worm_backend_disponible()` es el único punto a cambiar cuando se implemente.
"""

import frappe
from frappe import _

# Estados de conservación del expediente (se reflejan en MX Attendance Acknowledgement).
ESTADO_QA = "QA local (sin WORM)"
ESTADO_PENDIENTE = "Pendiente WORM"
ESTADO_CONSERVADO = "Conservado WORM"


def _worm_backend_disponible():
	"""Backend WORM (B2 Object Lock Compliance) verificado y disponible. Hoy NO (sin cliente/config)."""
	return False


def _worm_activa(company):
	"""¿La empresa declara activa la conservación WORM de producción?"""
	if not company:
		return False
	name = frappe.db.get_value("MX Attendance Settings", {"company": company}, "name")
	if not name:
		return False
	return bool(frappe.db.get_value("MX Attendance Settings", name, "conservacion_worm_activa"))


def conservar(acuse):
	"""Determina el estado de conservación del expediente del acuse. Devuelve el estado a registrar.

	- WORM inactiva → **QA local**: archivo privado de Frappe como evidencia de prueba, sin WORM.
	- WORM activa pero sin backend verificado → **bloquea** (producción no conserva en falso).
	- WORM activa y backend disponible → (futuro) archiva + verifica y devuelve *Conservado*."""
	if not _worm_activa(acuse.company):
		return ESTADO_QA

	if not _worm_backend_disponible():
		frappe.throw(
			_(
				"La conservación WORM está activada para esta empresa, pero el backend "
				"(Backblaze B2 Object Lock) aún no está configurado ni verificado. La conservación "
				"definitiva está bloqueada: no se registra el expediente como conservado. "
				"Desactive la conservación WORM para operar en modo de prueba local, o configure y "
				"verifique el backend WORM antes de usar el modo de producción (ADR-0010)."
			),
			title=_("Conservación WORM no disponible"),
		)

	# Punto de integración futuro: archivar el bundle en B2 (Compliance) y VERIFICAR la retención
	# antes de devolver ESTADO_CONSERVADO. No implementado todavía.
	return ESTADO_PENDIENTE
