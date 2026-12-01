# ADR-0009: Cierre definitivo — un periodo confirmado es inmutable y no rectificable

**Fecha:** 2026-11-29
**Status:** Aceptado

## Contexto

El marcaje original (`Employee Checkin`) es inmutable (ADR-0002) y el `MX Attendance Summary`
confirmado congela una copia del periodo (ADR-0004). El diagnóstico mostró que, pese a ello, las
**fuentes** del reporte (`Attendance`, `Attendance Request`, `Leave Application`) podían seguir
cambiando por operaciones ordinarias, manuales o automáticas, incluidas rutas que no dejan historial
(`db_set`, `frappe.db.set_value`, `frappe.qb.update`, `delete_doc(force=1)`). Esto producía la
posibilidad de un reporte "definitivo" cuyas fuentes mutaban sin advertencia.

ADR-0004/0005 contemplaban una **rectificación posterior al cierre** (un nuevo resumen que referencia
al anterior, `rectifica_a`). La decisión de negocio posterior descarta esa vía: **un periodo
confirmado es definitivo**.

## Decisión

**Un `MX Attendance Summary` confirmado cierra el periodo (empleado + rango + turno) de forma
definitiva. Ninguna operación ordinaria de la aplicación puede alterar los registros del periodo
cerrado, y el reporte no se rectifica.**

1. **Función central** `periodo_cerrado(employee, date, shift)`: existe un Summary `docstatus=1` que
   cubre esa fecha (resumen sin turno = todos los turnos; con turno = solo ese). Todos los controles
   la reutilizan.
2. **Bloqueo efectivo (no solo advertencia ni conciliación posterior)** sobre `Attendance`:
   `validate` + `before_change` (cubre `db_set`) + `before_cancel` + `on_trash` rechazan crear,
   modificar, cancelar o eliminar en periodo cerrado **antes** de tocar los datos.
3. **Rutas crudas** que no pasan por el controlador se bloquean en su **punto funcional**:
   `Leave Application.before_cancel` (evita el `set_value docstatus=2`) y envoltura del método
   whitelisted `mark_employee_attendance` del `Employee Attendance Tool` (evita su `qb.update`).
4. **`Attendance Request`** (ordinaria o rectificación) no puede abarcar fechas cerradas.
5. **El reporte definitivo no se rectifica:** se deshabilita `create_rectification` y se rechaza
   `rectifica_a` en `MX Attendance Summary`. Se conserva su inmutabilidad (`before_cancel`,
   `_block_amend`, permisos sin cancel/amend/delete).
6. **Validación previa al cierre:** no se puede confirmar con solicitudes de regularización pendientes
   ni con jornadas abiertas en el periodo.

## Trazabilidad antes del cierre (R4)

Antes del cierre se permiten correcciones y cancelaciones (manuales y automáticas) con evidencia
suficiente, reutilizando mecanismos nativos:

- **`Version`** (quién/cuándo/antes-después) para los cambios por `save`/`cancel`/`update_after_submit`.
- **`Deleted Document`** (quién/cuándo + JSON) para eliminaciones.
- **`Comment`** generado por `on_change` para los cambios por `db_set` (que no dejan `Version`).
- La **cancelación manual exige motivo** (`custom_mx_motivo_cancelacion`); la **automática** identifica
  su documento de origen.
- **Rectificación de una regularización** antes del cierre: nueva `Attendance Request` ligada a la
  original (`custom_mx_rectifica_a`); la original queda intacta y aprobada; el `on_submit` nativo
  aplica el cambio al `Attendance`.

## Alcance y límites (declarados)

- **Garantizado** dentro de las operaciones de la aplicación: creación/edición/cancelación/eliminación
  manual de `Attendance`; regularizaciones; cancelación de permisos; alta y media jornada del
  `Employee Attendance Tool`; auto-asistencia (no re-crea en periodo cerrado); inmutabilidad y
  no-rectificabilidad del Summary.
- **No cubierto (aceptado):** modificación por **SQL directo** de un DBA. No se usa criptografía ni
  triggers (decisión de alcance). La conciliación/consulta de verificación es **adicional**, no
  sustituye al bloqueo.

## Consecuencias

- **Supera** la "rectificación posterior al cierre" de [[0004-resumen-jornada-mx-attendance-summary]] y
  el `cancel`/`amend` de `Attendance` para extras de [[0005-correcciones-via-attendance-request]] (R4):
  en un periodo cerrado no hay excepciones. Antes del cierre, los extras y correcciones se tramitan por
  `Attendance Request`/`Overtime Slip` sin cancelar/enmendar asistencias de periodos cerrados.
- No se crean DocTypes, tablas, triggers ni mecanismos criptográficos. Solo `hooks`, `fixtures`,
  `override_doctype_class` y `override_whitelisted_methods` (extensiones soportadas), sin modificar el
  núcleo de Frappe/HRMS.

## Notas

Relacionada con [[0002-inmutabilidad-marcaje-original]], [[0003-trazabilidad-y-auditoria]],
[[0004-resumen-jornada-mx-attendance-summary]] y [[0005-correcciones-via-attendance-request]].
