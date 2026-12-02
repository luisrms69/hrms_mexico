# ADR-0010: Firma electrónica simple reforzada del acuse

**Fecha:** 2026-12-01 · *(actualizado 2026-12-02: conservación WORM)*
**Status:** Aceptado · firma simple + PDF + hash + OTP-core implementados (bloque 5) · **conservación WORM aprobada como arquitectura de producción, pendiente de configurar/verificar** · entrega del OTP **pendiente de canal verificado**

## Contexto

El bloque 5 define un **documento individual, periódico e inmutable de asistencia por trabajador**, con
una **declaración electrónica** (Conforme/Inconforme) del trabajador. Se evaluó el marco legal mexicano
(LFT art. 804/805; Código de Comercio arts. 89–114 y 97; Ley de Firma Electrónica Avanzada; NOM-151) y
alternativas de firma (acuse en HRMS, DocuSeal, PSC/e.firma). Conclusión jurídica del análisis previo:
lo **obligatorio** para la LFT es **conservar** el control de asistencia con valor probatorio; una
**firma electrónica simple** con trazabilidad e integridad es válida. La firma **avanzada** (e.firma/PSC)
y la **constancia NOM-151** **refuerzan** la fuerza probatoria pero **no** son requisito legal para este
acuse.

## Decisión

Implementar **firma electrónica simple reforzada**, **no avanzada**, sobre el `MX Attendance
Acknowledgement` (ADR-0006), reutilizando el `MX Attendance Summary` confirmado como documento individual
(ADR-0004). El refuerzo consiste en:

1. **Documento definitivo:** PDF del resumen del periodo presentado al trabajador.
2. **Identidad:** usuario autenticado + (opcional) **OTP de un solo uso** enviado a un **canal
   previamente verificado**. El núcleo OTP guarda solo un **hash con sal** del código (nunca el código),
   con expiración corta, un solo uso y límite de intentos; se conserva únicamente el **resultado** de la
   validación (fecha/hora, canal enmascarado).
3. **Integridad:** **hash SHA-256** del PDF, conservado junto al PDF (archivo privado) en el acuse.
4. **Inmutabilidad:** el acuse es de una sola escritura y no admite `cancel`/`amend`; el servidor fija la
   evidencia para que el trabajador no pueda sustituirla tras firmar.

**Explícitamente fuera de alcance ahora** (ver [[0008-criptografia-fuera-de-alcance-inicial]]): firma
autógrafa, DocuSeal, PSC/e.firma y constancia NOM-151. La arquitectura **permite incorporarlos después**
(campo `firma_tipo`, adjuntos de evidencia externa) **sin** rehacer el acuse.

## Consecuencias

- La declaración del trabajador queda como evidencia inmutable con documento + integridad + identidad
  reforzada. Una **inconformidad** se registra y **no** reabre el periodo (prevalece
  [[0009-cierre-definitivo-no-rectificable]]).
- El trabajador consulta y descarga **solo su** documento y evidencia; RR. HH. consulta todos (expediente).

## Decisión pendiente — entrega del OTP (canal verificado)

No existe hoy un **canal verificado** disponible: `SMS Settings` sin gateway, **0** empleados con celular
en archivo, y el correo **no** se usa como canal verificado sin comprobarlo. Por eso `solicitar_otp`
**falla de forma cerrada** hasta que se provisione un canal. El núcleo OTP y `registrar_acuse` quedan
implementados y probados; solo la **entrega** espera esta decisión.

**Mecanismo recomendado (sin servicios nuevos), a implementar al habilitar OTP:** verificación de correo
por **doble opt-in** con el SMTP nativo — el trabajador autenticado solicita verificar su correo, se le
envía un token (su recepción *prueba* el control del buzón; no *asume* que estaba verificado), lo
confirma y el canal queda marcado como verificado (flag + fecha; el token no se almacena); el OTP de
firma se entrega luego a ese canal verificado. SMS queda para cuando exista proveedor. **Para el QA
actual el OTP se mantiene deshabilitado y no se simula ninguna verificación**: la modalidad de prueba es
la **firma simple en Desk sin OTP** (`firma_tipo = "Simple (Desk)"`).

## Conservación WORM del expediente (arquitectura de producción aprobada)

El PDF privado + hash **dentro de Frappe no bastan** para garantizar conservación inmutable (un
administrador de ERPNext podría borrar el `File`). La conservación **definitiva** aprobada para
producción es **almacenamiento externo WORM (Write Once, Read Many) en Backblaze B2 con Object Lock en
Compliance Mode**, en una copia **independiente de Frappe**:

- **Bucket dedicado** a expedientes de asistencia (no compartido con otros usos), con **versionado
  habilitado** (requisito de Object Lock) y **Object Lock activado al crear el bucket** (no puede
  habilitarse después).
- Backblaze ya es infraestructura del ecosistema y el **cliente MinIO** (soporta Object
  Lock/Retention) ya es dependencia vía `dfp_external_storage`; **no** se enruta por `dfp` (que gobierna
  el ciclo de vida del `File`): la copia WORM es una **ruta de archivo propia**, con credenciales y
  permisos separados.

### Expediente conservado — objetos inmutables (punto 2 y 3)

El expediente de cada acuse se archiva como **dos objetos inmutables independientes**, ambos bajo
Object Lock Compliance:

1. **PDF definitivo** — el documento original presentado y firmado por el trabajador.
2. **Manifiesto de integridad (`manifest.json`)** — metadatos de la evidencia:
   - Declaración del trabajador (Conforme/Inconforme + observaciones).
   - Identidad del firmante, fecha y hora, versión del resumen.
   - Evidencia de autenticación y validación OTP (resultado, canal enmascarado) — **sin el código**.
   - **Hash SHA-256 del PDF** y hash del propio manifiesto (integridad).
   - Evidencia de auditoría y referencias de conservación (bucket, object key, `version_id`, modo y
     vencimiento de retención).

**La protección WORM aplica a AMBOS objetos** (PDF y manifiesto) y la verificación comprueba la
**retención efectiva de cada uno** (`get_object_retention` sobre cada `version_id`); si cualquiera no
quedó bajo Compliance con el vencimiento esperado, **no** se declara *Conservado*.

**NOM-151 / firma avanzada (futuro, punto 7):** se incorporan como **nuevos objetos inmutables
adicionales** en el mismo expediente (p. ej. constancia NOM-151 de un PSC, artefacto de firma avanzada),
**sin modificar** los objetos ya conservados — coherente con WORM. No se exige ahora (ver Advertencias).

### Ciclo de archivo (congelar → firmar → incorporar → archivar → verificar → fallar seguro)

Congelar el PDF **antes** de presentarlo → el trabajador firma **exactamente** ese artefacto (hash
verificado, no se regenera) → incorporar declaración + evidencias al manifiesto → archivar **PDF y
manifiesto** en B2 con `Object Lock=COMPLIANCE` y `retain-until = now + retención` → **verificar la
retención efectiva de ambos** antes de declarar *Conservado*.

### Retención y credenciales (puntos 4 y 5)

- **Retención configurable por empresa** en `MX Attendance Settings` (campo de días de retención, a
  añadir con el backend). **El plazo queda pendiente de validación jurídica** — no se fija un valor
  inventado.
- **Separación de credenciales (mínimo privilegio), tres roles distintos:**
  - **Escritura (app):** write-only; `PutObject` + fijar retención Compliance en el PUT. **No** borra,
    **no** acorta/quita retención, **no** cambia lock-config.
  - **Lectura/verificación:** read-only; la usa `get_object_retention` (verificación) y la
    **recuperación** de expedientes. Separada de la de escritura.
  - **Administración:** gestiona lock-config del bucket y retención por defecto; **principal distinto**,
    no usado por la app.
- Las **credenciales viven en `site_config.json`/`.env`**, nunca en DocTypes accesibles a usuarios
  (`MX Attendance Settings` solo guarda config **no sensible**: activación, bucket, endpoint, prefijo,
  días de retención).
- En Compliance Mode ni la cuenta raíz puede borrar o acortar la retención hasta su vencimiento →
  **protege el expediente incluso frente a administradores de ERPNext**.

### Reintentos, recuperación y fallas (punto 6)

- **Reintentos seguros e idempotentes:** key determinista por acuse + hash; re-archivar el mismo
  contenido no duplica (reusa la versión). Se guarda el `version_id` de cada objeto.
- **Recuperación:** con la credencial de **lectura/verificación** + el `version_id` se recupera el objeto
  exacto y se **re-verifica el hash SHA-256** contra el manifiesto.
- **Falla de archivo sin conservación en falso:** la evidencia local **nunca se pierde** (PDF + hash en
  el acuse persisten). El `estado_conservacion` permanece en **`Pendiente WORM`** (jamás
  `Conservado WORM`) y un reintento programado reintenta; solo tras verificar la retención de ambos
  objetos pasa a `Conservado WORM`. **No se declara conservación en falso.**

### Estado actual: integración desacoplada, backend WORM NO desarrollado

Por prioridad de QA, **no se configura Backblaze ahora** y **no se desarrolla el cliente B2 todavía**.
Se deja el punto de integración desacoplado (`hrms_mexico/conservacion.py`) con dos modos:

- **QA local (modo actual, `conservacion_worm_activa = 0`):** la evidencia es el **archivo privado de
  Frappe** adjunto al acuse, registrado **explícitamente** como `estado_conservacion = "QA local (sin
  WORM)"` — evidencia de **prueba, SIN protección WORM**. **No está autorizado para conservación
  definitiva en producción.**
- **Producción (`conservacion_worm_activa = 1`):** mientras no exista un backend WORM **configurado y
  verificado**, la conservación definitiva está **BLOQUEADA** (el acuse no se confirma en ese modo): no
  se declara *Conservado* en falso. El único punto a implementar luego es `_worm_backend_disponible()`
  + el archivo/verificación en B2.

Cambios de esquema **ya realizados** (sin DocTypes nuevos): `MX Attendance Acknowledgement.estado_conservacion`;
`MX Attendance Settings.conservacion_worm_activa`. Los campos de **referencias WORM** (bucket, object key,
`version_id` de PDF y de manifiesto, modo/vencimiento de retención, verificación) y el de **días de
retención por empresa** se añadirán al implementar el backend.

## Advertencias legales (no afirmar cumplimiento definitivo)

- Se implementa **firma electrónica simple** (reforzada), **no avanzada**.
- Su **uso definitivo** queda sujeto a **validación jurídica, contractual y reglamentaria**.
- El mecanismo **no garantiza por sí mismo** admisibilidad ni suficiencia probatoria en una controversia.
- La arquitectura permite **incorporar posteriormente** firma avanzada o conservación certificada
  (PSC/NOM-151) sin exigirlo ahora.

## Relaciones

[[0004-resumen-jornada-mx-attendance-summary]] · [[0006-acuse-empleado-mx-attendance-acknowledgement]] ·
[[0007-cumplimiento-normativo-mx]] · [[0008-criptografia-fuera-de-alcance-inicial]] ·
[[0009-cierre-definitivo-no-rectificable]]
