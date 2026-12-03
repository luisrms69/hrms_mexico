# Changelog — hrms_mexico

## [0.6.1] — 2026-12-03 — hotfix: alta de Check-in del propio empleado

### Fixed
- **Employee Checkin — alta bloqueada por el hook de permisos.** `overrides/employee_checkin.has_permission`
  devolvía `None` para `create`/`read`; Frappe interpreta un retorno *falsy* de un hook de controlador
  como **denegación** (`has_controller_permissions`), por lo que el rol `Employee` no podía registrar su
  marcaje desde la PWA `/hrms` («Not allowed via controller permission check»). Ahora el hook devuelve
  `True` donde no debe vetar (el permiso lo concede el DocPerm nativo) y `False` solo donde bloquea.

### Changed
- **No suplantación en el alta del marcaje:** el rol `Employee` solo puede crear marcajes de su **propio**
  empleado (el DocPerm nativo concede `create` sin `if_owner`; el hook cierra ese hueco). `write`/`delete`
  del empleado siguen bloqueados y la inmutabilidad de evidencia (`protect_evidence`/`block_delete`) intacta.

### Added
- Pruebas de regresión end-to-end (alta propia IN/OUT, bloqueo de alta ajena, bloqueo de modificación/
  borrado) y corrección del test que validaba el contrato equivocado del hook (`None`).

## [0.6.0] — 2026-12-03 — política de permisos (ADR-0011)

### Changed
- **Matriz de permisos aprobada (ADR-0011)** de los DocTypes propios: Settings/Alert sin `delete` +
  HR User lectura; `MX Attendance Summary` sin `submit` para HR User (prepara, no confirma el cierre);
  `MX Attendance Acknowledgement` con System Manager en solo lectura.
- **No suplantación ABSOLUTA del acuse (D1):** sin excepción por rol (ni System Manager ni Administrator).
- `acknowledgement.has_permission` no veta `create` (lo gobierna el DocPerm del rol Employee; la propiedad
  la impone la validación) — corrige el bloqueo del alta del propio empleado.
- `periods.get_proposed_period` restringido a roles RR. HH. + control por Company.

### Added
- Guards `on_trash` (a prueba de Administrator) de `MX Attendance Settings` y `MX Attendance Alert`.
- Pruebas de autorización (positivas/negativas, multi-rol) y aserción de la matriz.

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
