# ADR-0011: Matriz de permisos de `hrms_mexico`

**Fecha:** 2026-12-03
**Status:** Aceptado (política aprobada por el usuario; reemplaza la matriz no documentada previa)

## Contexto

Una auditoría (2026-12-03) encontró que la cuadrícula rol×permiso de los DocTypes propios se había
fijado durante la implementación de los bloques 4–5 **sin autorización documental**. Se evaluó y aprobó
una política explícita, respetando inmutabilidad, trazabilidad y **no suplantación**, sin tocar permisos
nativos de Frappe/ERPNext/HRMS ni el Workflow del cliente.

## Decisión — matriz aprobada (DocTypes propios, `permlevel=0`)

| DocType | Employee | HR User | HR Manager | System Manager |
|---|---|---|---|---|
| **MX Attendance Settings** | — | read | read/write/create | read/write/create |
| **MX Attendance Alert** | — | read | read | read/write/create |
| **MX Attendance Summary** | read (propio) + print/export | read/write/create (**prepara**) | read/write/create/**submit** (confirma cierre) | read/write/create/submit |
| **MX Attendance Acknowledgement** | read/write/create/**submit** (propio) | read | read | **read** (solo lectura) |
| **MX Attendance Summary Day** (child) | hereda del padre | | | |

Reglas firmes:
- **Ningún** rol tiene `delete`/`cancel`/`amend` en Settings, Alert, Summary, Acuse (evidencia/
  configuración no se elimina). El borrado de **Settings** y **Alert** se bloquea además con guards
  `on_trash` **a prueba de Administrator** (los DocPerm no atan a Administrator).
- **Separación preparar/confirmar:** HR User prepara resúmenes; **solo HR Manager/System Manager confirman
  el cierre definitivo** (`submit`).
- **No suplantación ABSOLUTA (D1):** el acuse solo lo registra el **propio empleado** (usuario vinculado por
  `user_id`); **sin excepción por rol**, ni System Manager ni Administrator. Se aplica en el controlador
  (`_validate_sin_suplantacion`, sin exención) y en `firma.py` (`_assert_owner`, sin bypass).
- **D2:** el Employee conserva `print`/`export` de **sus propios** resúmenes/acuses.
- `get_proposed_period` (whitelisted) restringido a roles de RR. HH. y con control por **Company**
  (`frappe.has_permission("Company", "read", …)`).
- Se conservan intactos R4/R7/R8, el Workflow del cliente y la inmutabilidad existente.

## Consecuencias
- Para **administrar** la app (configurar, aprobar por Workflow, confirmar cierres, consultar
  acuses/alertas/diagnóstico) basta **HR Manager**; para herramientas nativas de turnos (Shift Assignment
  Tool, HR-User-only) se requiere además **HR User** (no se modifica lo nativo).
- No existe vía para registrar un acuse en nombre de otro (ni soporte/alta asistida) — es el acto personal
  del trabajador.
- `System Manager`/`Administrator` conservan administración técnica, pero **sin** excepción a inmutabilidad
  ni a no suplantación, y **sin** poder eliminar alertas F01.

## Relaciones
[[0002-inmutabilidad-marcaje-original]] · [[0004-resumen-jornada-mx-attendance-summary]] ·
[[0006-acuse-empleado-mx-attendance-acknowledgement]] · [[0009-cierre-definitivo-no-rectificable]] ·
[[0010-firma-electronica-simple-reforzada]]
