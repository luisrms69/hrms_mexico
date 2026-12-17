# Changelog — hrms_mexico

## [0.8.1] — 2026-12-16 — fix: `to_date` oculto no puede ser obligatorio sin default

### Fixed
- **`Attendance Request` bloqueaba la configuración de Workflow** (y cualquier validación de meta fuera de
  `migrate`) con *"Field To Date ... cannot be hidden and mandatory without default"*
  (`HiddenAndMandatoryWithoutDefaultError`). La simplificación v0.8.0 ocultó `to_date` (Property Setter)
  siendo un campo nativo **obligatorio sin default**; la validación nativa `check_hidden_and_mandatory`
  (omitida en `migrate`, activa fuera de él) lo rechazaba. Se añade el Property Setter
  `Attendance Request-to_date-reqd = 0`: `to_date` deja de ser obligatorio **a nivel de meta** (queda
  oculto y no-obligatorio). La integridad se conserva: el hook `before_validate` sigue autocompletando
  `to_date = from_date` (y `from_date` sigue obligatorio y visible). Sin default artificial; diseño de
  "una sola fecha de incidencia" intacto. Aplica a instalaciones nuevas y a actualizaciones desde v0.8.0
  vía `bench migrate` (el fixture del Property Setter se sincroniza).

## [0.8.0] — 2026-12-16 — avisos de ausencia/omisión + regularización simplificada

### Added
- **Aviso de ausencia total:** detecta días laborables con turno y **sin ningún marcaje** consumiendo la
  `Attendance` nativa `status=Absent` (respeta festivos/descansos/permisos). Avisa por correo a RR. HH.
  (opcional empleado/supervisor/usuario adicional) con escalamiento. Dedup por clave natural
  empleado+fecha+turno. Job scheduler `check_total_absences` (cron `*/5`). Apagado por defecto.
- **Aviso de omisión de entrada:** aviso **intra-día** cuando el inicio de turno + tolerancia ya pasó y el
  empleado no registró entrada (API nativa de turnos; excluye festivos/descansos/permisos). Escalamiento
  que se detiene si el empleado marca entrada. Job `check_missing_entries` (cron `*/5`). Apagado por defecto.
- **MX Attendance Settings:** secciones «Avisos de ausencia total» y «Avisos de omisión de entrada» (9
  campos nuevos). **MX Diagnóstico de Configuración** ahora detecta ambos avisos.

### Changed
- **Solicitud de Asistencia (`Attendance Request`) simplificada** para el empleado: solo **Fecha de la
  incidencia**, **Motivo**, **Explicación** (obligatoria) y **Evidencia** (opcional, solo Desk). El
  **Motivo** es el campo **nativo** `reason` ampliado por Customize Form (motivos de incidencia MX); se
  ocultan y autocompletan en servidor `Hasta la fecha` (= misma fecha) y `Turno` (del día); `Medio día` e
  `Incluir festivos` quedan fuera de captura. El **reconocimiento** de jornada usa la **jornada programada**
  del turno (completa/media). Aprobación/aprobador por la **trazabilidad nativa** (Workflow/submit; el
  rol Employee no puede aprobar). Sin modificar código nativo ni el mecanismo de marcajes.

### Deprecated
- Custom Fields `custom_mx_categoria`, `custom_mx_minutos_reconocidos`, `custom_mx_autorizador` sobre
  `Attendance Request` (ocultos, conservados para no perder histórico; sin consumo en código).

## [0.7.1] — 2026-12-07 — informe histórico a RR. HH. + retiro del patch de plantillas

### Fixed
- **Incidencia histórica (atrasada) con el texto equivocado.** `_process_backlog` renderizaba con la
  plantilla ordinaria del empleado (`MX Aviso Jornada Abierta`, "Estimado/a …, regularice su jornada"),
  pese a ser un informe a RR. HH. Ahora usa `MX Attendance Settings.plantilla_historica` o, si no está
  configurada, un **mensaje por defecto embebido dirigido a RR. HH.** (no urgente, sin dirigirse al
  empleado). Se mantiene: solo RR. HH., sin escalamiento, dedup y trazabilidad (`atrasada_informada_el`).

### Added
- Campo opcional `MX Attendance Settings.plantilla_historica` (Email Template) para administrar el texto
  del informe histórico **desde la GUI**; vacío = mensaje por defecto. (`_DEFAULT_TEMPLATES["atrasada"]`.)

### Removed
- **Patch `create_default_alert_templates`** y su referencia en `patches.txt`. Las Email Templates se
  administran desde la GUI, no se crean por migración. No se modifican plantillas existentes ni
  `Patch Log`; `_render_message` usa mensaje embebido si la plantilla no existe (sin dependencia del patch
  en instalaciones nuevas).

## [0.7.0] — 2026-12-06 — alertas por correo, llegada tarde, diagnóstico y D2

### Added
- **Alerta de llegada tarde** (marcaje real): primera entrada posterior a `start_time` +
  `late_entry_grace_period` **nativos** del `Shift Type`, solo en turnos con `enable_late_entry_marking`;
  un aviso por marcaje, sin escalamiento; destinatarios empleado + RR. HH. + supervisor opcional. Distingue
  de la *falta de entrada* (no implementada). No introduce parámetros duplicados.
- **Incidencias F01 atrasadas:** jornadas abiertas recuperadas > 24 h tras su vencimiento (p. ej. tras una
  interrupción del scheduler) se **informan una sola vez a RR. HH.**, sin aviso urgente al empleado ni
  escalamiento (campo de trazabilidad `MX Attendance Alert.atrasada_informada_el`).
- Campos propios: `MX Attendance Alert.llegada_tarde_aviso_el`/`.atrasada_informada_el`;
  `MX Attendance Settings.plantilla_llegada_tarde` (Email Template opcional; si falta, mensaje por defecto).

### Changed
- **Canal de alertas: correo electrónico nativo** (`frappe.sendmail(now=False)`) en lugar de
  `Notification Log`. **Prepara** la fila en `Email Queue` y **respeta `mute_emails`** (bajo bloqueo queda
  en *Not Sent*, no se envía). **Cadencia del job: 5 min** (cron `*/5`) para F01 + llegada tarde.
- **F01:** ventana de búsqueda 3 → **14 días** para tolerar interrupciones del scheduler (dedup y
  regularizaciones evitan re-avisos).
- **Diagnóstico de configuración:** reporte rediseñado para RR. HH. (semáforo + tarjetas + agrupación por
  tema con Problema/Consecuencia/Qué hacer/Dónde; severidades error/incompleto/deshabilitado/advertencia/
  correcto/sin verificar). Sin nuevos DocTypes.

### Fixed
- **D2 — cálculo provisional de `MX Attendance Summary`:** cuando no existe Attendance nativa, usa las
  reglas **efectivas** del `Shift Type` (`determine_check_in_and_check_out`,
  `working_hours_calculation_based_on`) en lugar de parámetros fijos, para no diferir de HRMS. La
  Attendance existente sigue siendo la fuente principal; sin turno se conservan los defaults documentados.

### Pending / despliegue
- Requiere `bench migrate` (3 campos nuevos + reconciliación de `scheduler_events`). No cambia el bloqueo
  de envío: el no-envío lo gobierna `mute_emails` del sitio (no modificado). Retirar `mute_emails` sin
  purgar la cola `Not Sent` acumulada provocaría una ráfaga (comportamiento nativo de Frappe).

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
