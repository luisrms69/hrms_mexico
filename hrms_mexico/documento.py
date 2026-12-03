# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Documento individual de asistencia del periodo (PDF) + integridad (SHA-256) — bloque 5.

El documento individual por trabajador y periodo **es** el `MX Attendance Summary` confirmado (ADR-0004);
no se crea un DocType nuevo. Aquí se materializa en un **PDF definitivo** (lo que se presenta al
trabajador para firmar) y se calcula su **hash SHA-256** para conservar la integridad de la evidencia.

El PDF y el hash se adjuntan al `MX Attendance Acknowledgement` como archivo **privado**, de modo que el
propio trabajador no pueda sustituir la evidencia tras firmar (el acuse es de una sola escritura e
inmutable; ver ADR-0006/0009).
"""

import hashlib

import frappe
from frappe.utils.pdf import get_pdf

_TEMPLATE = "hrms_mexico/templates/documento_asistencia.html"


def render_html(summary):
	"""HTML del documento individual del periodo a partir del resumen confirmado."""
	doc = summary if hasattr(summary, "doctype") else frappe.get_doc("MX Attendance Summary", summary)
	# nosemgrep -- frappe-ssti: _TEMPLATE es una constante fija del app (no entrada de usuario)
	return frappe.render_template(_TEMPLATE, {"doc": doc})


def build_pdf(summary):
	"""Bytes del PDF definitivo del periodo."""
	return get_pdf(render_html(summary))


def sha256_hex(data: bytes) -> str:
	return hashlib.sha256(data).hexdigest()


def attach_evidence(ack, summary):
	"""Genera el PDF del resumen, lo adjunta (privado) al acuse y fija `documento` + `hash_documento`.

	Devuelve el hash. Debe invocarse con el acuse ya insertado (necesita `ack.name`)."""
	pdf_bytes = build_pdf(summary)
	digest = sha256_hex(pdf_bytes)
	filename = f"acuse-{ack.name}.pdf"
	f = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": filename,
			"is_private": 1,
			"content": pdf_bytes,
			"attached_to_doctype": ack.doctype,
			"attached_to_name": ack.name,
			"attached_to_field": "documento",
		}
	).insert(ignore_permissions=True)
	ack.documento = f.file_url
	ack.hash_documento = digest
	return digest
