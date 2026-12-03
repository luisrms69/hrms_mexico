# ADR-0006: Acuse del empleado — `MX Attendance Acknowledgement`

**Fecha:** 2026-11-19
**Status:** Aceptado · acuse **implementado** (Etapas 4–5) · contradicción con [[0009-cierre-definitivo-no-rectificable]] **RESUELTA** (ver nota)

> **Nota (2026-12-01) — contradicción con ADR-0009 RESUELTA:** la consecuencia original "un *Inconforme*
> genera un **nuevo resumen independiente** (rectificación con `rectifica_a`)" **contradecía ADR-0009**
> (un periodo confirmado es definitivo y **no** rectificable). **Resolución:** **prevalece el cierre
> definitivo** — una inconformidad **no modifica ni reabre** el periodo. El acuse **solo registra** la
> respuesta del trabajador (Conforme/Inconforme + observaciones) como evidencia; no dispara ninguna
> rectificación del resumen confirmado. El seguimiento operativo de una inconformidad (p. ej. atención
> administrativa fuera del periodo cerrado) es un proceso externo a este DocType y no altera la evidencia.

## Contexto

El empleado debe poder consultar su jornada y **reconocer/aceptar** sus registros de un periodo (participación del empleado), dejando evidencia del acuse.

## Decisión

Crear el DocType propio **`MX Attendance Acknowledgement`** para que el empleado emita un **acuse** sobre un `MX Attendance Summary` **ya *submitted*** (snapshot congelado).

**Semántica (R5):** el acuse es de **una sola escritura** (protegido contra segunda escritura), con estado **Conforme / Inconforme / Pendiente**, atribuido al **empleado autenticado** (sin suplantación), registrando **usuario, fecha, canal y versión mostrada** del resumen. **Silencio = Pendiente**, nunca aceptación tácita; la aceptación **no** supone renuncia a derechos.

## Consecuencias

- El empleado consulta su propio documento individual (`MX Attendance Summary`) y sus acuses (aislado vía `permission_query_conditions`/`has_permission` por `user_id`) y emite acuse.
- El acuse es evidencia adicional; **no** modifica el marcaje ni el summary.
- Un **desacuerdo** (Inconforme) se **registra** con observaciones y **no reabre ni rectifica** el periodo confirmado (prevalece [[0009-cierre-definitivo-no-rectificable]]). El resumen y el acuse se **conservan intactos** (`docstatus=1`). Cualquier atención administrativa posterior ocurre fuera del periodo cerrado y no altera la evidencia.
- **Sin `cancel`/`amend` del acuse:** igual que el resumen (ADR-0004), el `MX Attendance Acknowledgement` confirmado es evidencia; no se cancela, enmienda ni modifica tras el *submit*.
- **Evidencia conservada (bloque 5, [[0010-firma-electronica-simple-reforzada]]):** al confirmar, el servidor adjunta el **PDF exacto** del documento del periodo y su **hash SHA-256** (archivo privado), fija el **tipo de firma** (simple / simple reforzada por OTP) y, si aplica, el **resultado de la validación OTP** (fecha/hora, canal; nunca el código). El trabajador no puede sustituir la evidencia tras firmar.

## Notas

Separa el acuse del `MX Attendance Summary` (v0.3 lo resolvía con campos `allow_on_submit` dentro del resumen). Decisión posterior: **dos** DocTypes propios. Relacionada con [[0004-resumen-jornada-mx-attendance-summary]] y [[0005-correcciones-via-attendance-request]].

## Notas

Desarrollada en la Etapa 4. Es el segundo de los **dos** únicos DocTypes propios previstos.
