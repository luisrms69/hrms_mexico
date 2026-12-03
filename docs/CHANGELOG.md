# Changelog — hrms_mexico

## [0.5.0] — 2026-12-02 — bloque 5

### Added
- **Documento individual de asistencia:** PDF definitivo del `MX Attendance Summary` confirmado
  (plantilla `documento_asistencia.html`), sin DocType nuevo.
- **Periodicidad por empresa** en `MX Attendance Settings` (semanal/quincenal/mensual) con propuesta de
  periodo al crear resúmenes (`periods.py`).
- **Firma electrónica simple reforzada** del acuse: evidencia PDF + hash SHA-256 + tipo de firma; núcleo
  OTP de un solo uso (`otp.py`) y orquestación (`firma.py`). Ver ADR-0010.
- **Aislamiento del documento individual** por empleado (lectura del `MX Attendance Summary`
  restringida a lo propio; RR. HH./admin ven todo).

### Changed
- ADR-0006: resuelta la contradicción con ADR-0009 — una inconformidad **no** reabre ni rectifica el
  periodo confirmado; el acuse solo registra la declaración.

### Pending
- Entrega del OTP a un **canal verificado** (proveedor/alta del dato): decisión pendiente; `solicitar_otp`
  falla de forma cerrada mientras tanto.

### Added (conservación — *seam* desacoplado)
- `hrms_mexico/conservacion.py`: punto de integración WORM **desacoplado** (sin cliente B2 todavía).
  Modo **QA local** (archivo privado de Frappe, `estado_conservacion="QA local (sin WORM)"`) y **producción
  bloqueada** mientras no exista backend WORM configurado/verificado.
- Campos: `MX Attendance Acknowledgement.estado_conservacion`,
  `MX Attendance Settings.conservacion_worm_activa`.
- ADR-0010 ampliado: arquitectura WORM aprobada para producción (Backblaze B2 Object Lock Compliance) y
  mecanismo recomendado de verificación de canal OTP (doble opt-in por correo, SMTP nativo).

## [0.0.1] — 2026-11-18

### Added
- Scaffold inicial del app
