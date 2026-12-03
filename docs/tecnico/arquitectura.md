# Arquitectura técnica — HRMS México

> Archivo: `docs/tecnico/arquitectura.md`
> Describe el estado implementado del sistema. Se actualiza cuando cambia la arquitectura real,
> no cuando cambia el plan. Para decisiones puntuales usar `docs/adr/`.

---

## Resumen

Cumplimiento laboral mexicano para Frappe HRMS. *(Sin funcionalidad implementada aún — scaffold inicial.)*

---

## Módulos principales

| Módulo | Responsabilidad | DocTypes / archivos clave | Estado |
|---|---|---|---|
| | | | |

---

## Flujos principales

| Flujo | Entrada | Proceso | Salida | Documentación relacionada |
|---|---|---|---|---|
| | | | | |

---

## DocTypes críticos

| DocType | Propósito | Relaciones | Riesgos / notas |
|---|---|---|---|
| | | | |

---

## Integraciones externas

| Integración | Uso | Punto de entrada | Riesgos |
|---|---|---|---|
| | | | |

---

## Permisos y workflows

| Área | Roles | Regla crítica | Dónde se implementa |
|---|---|---|---|
| | | | |

---

## Bloque 5 — Documento individual de asistencia y firma electrónica simple reforzada

**Documento individual = `MX Attendance Summary` confirmado** (ADR-0004). No se crea un DocType nuevo:
el resumen por trabajador y periodo, al *submit*, es el documento individual, periódico e inmutable
(snapshot congelado, no rectificable — ADR-0009). Su PDF definitivo se genera desde
`hrms_mexico/templates/documento_asistencia.html`.

**Periodicidad (`MX Attendance Settings`, por empresa):** campos `periodicidad`
(Semanal/Quincenal/Mensual) y `dia_inicio_semana`. `hrms_mexico/periods.py::propose_period` calcula el
periodo **propuesto** al crear un resumen nuevo (quincenal = 1–15 / 16–fin; mensual = 1–fin; semanal =
7 días desde el día configurado). Solo propone; no modifica periodos históricos ni confirmados.

**Declaración del trabajador (`MX Attendance Acknowledgement`, ADR-0006):** una sola escritura,
Conforme/Inconforme/Pendiente (silencio = Pendiente, nunca aceptación tácita), sin suplantación,
inmutable (sin cancel/amend). En `before_submit` el servidor conserva la **evidencia**: PDF exacto
(`hrms_mexico/documento.py`), **hash SHA-256**, `firma_tipo` y, si hubo OTP, `otp_validado` (fecha/hora;
nunca el código). El PDF se adjunta como **archivo privado** al acuse.

**Firma electrónica simple reforzada (ADR-0010):** `hrms_mexico/otp.py` (núcleo OTP de un solo uso,
solo hash+sal en caché) + `hrms_mexico/firma.py` (`solicitar_otp`, `registrar_acuse`). **No** avanzada;
sin DocuSeal/PSC/NOM-151 (arquitectura extensible para incorporarlos después). **Entrega del OTP
pendiente de decisión de canal verificado** (`solicitar_otp` falla de forma cerrada).

**Aislamiento (expediente):** `hrms_mexico/overrides/summary.py` y `.../acknowledgement.py`
(`permission_query_conditions` + `has_permission`) restringen al trabajador a **su** documento y acuses;
RR. HH./System Manager/Administrator ven todo. El rol Employee solo lee el resumen (no crea/escribe/
confirma/cancela).

**Conservación — *seam* desacoplado `hrms_mexico/conservacion.py`:** lo **implementado hoy** es el punto
de integración con dos modos. **QA local** (`conservacion_worm_activa=0`, actual) → evidencia en
**archivo privado de Frappe** registrada como `estado_conservacion="QA local (sin WORM)"`, **sin
protección WORM** y **no autorizada para conservación definitiva en producción**. **Producción**
(`=1`) → **bloqueada** mientras no exista backend WORM configurado y verificado (no declara conservación
en falso). Campos implementados: `MX Attendance Acknowledgement.estado_conservacion`,
`MX Attendance Settings.conservacion_worm_activa`. Único punto a implementar luego:
`_worm_backend_disponible()` + archivo/verificación en B2.

La **arquitectura WORM de producción aprobada** (Backblaze B2 Object Lock Compliance en bucket dedicado y
versionado; expediente = PDF + manifiesto de integridad como objetos inmutables; retención por empresa;
separación de credenciales; reintentos/recuperación; extensión futura NOM-151/firma avanzada como nuevos
objetos inmutables) es una **decisión permanente** y vive íntegra en **ADR-0010** — no se duplica aquí.

**Modalidad de QA de firma:** **firma simple en Desk sin OTP** (`firma_tipo="Simple (Desk)"`). La
modalidad **reforzada con OTP** queda pendiente de habilitar un canal verificado (no se simula).

---

## Decisiones relacionadas

| ADR | Tema |
|---|---|
| [0000](../adr/0000-estado-inicial-app.md) | Estado inicial del app |
| [0004](../adr/0004-resumen-jornada-mx-attendance-summary.md) | `MX Attendance Summary` (documento individual) |
| [0006](../adr/0006-acuse-empleado-mx-attendance-acknowledgement.md) | Acuse del empleado (declaración) |
| [0009](../adr/0009-cierre-definitivo-no-rectificable.md) | Cierre definitivo (no rectificable) |
| [0010](../adr/0010-firma-electronica-simple-reforzada.md) | Firma electrónica simple reforzada |
