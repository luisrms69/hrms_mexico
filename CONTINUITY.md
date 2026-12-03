# CONTINUITY — hrms_mexico

> Estado volátil de la tarea en curso (para retomar si se pierde contexto). El baseline del proyecto
> (versiones, sitios, puertos, dependencias, identidad) vive en `CLAUDE.md`, no aquí.

## Tarea en curso
**Hotfix v0.6.1** (PATCH sobre base 0.6.0) hacia `version-16`: desbloquear el alta de Check-in del propio
empleado desde la PWA `/hrms`. Prioridad máxima (recuperar Check-in/Check-out en staging). **El PR no
representa autorización de despliegue.**

## Estado
- Rama: `fix/employee-checkin-create-permission` (desde `version-16`).
- Causa: `overrides/employee_checkin.has_permission` devolvía `None` para `create`/`read`; Frappe trata un
  retorno *falsy* de un hook de controlador como **denegación** (`has_controller_permissions`) → el rol
  `Employee` no podía crear su marcaje («Not allowed via controller permission check»).
- Fix: el hook devuelve `True` donde no debe vetar y `False` solo donde bloquea; además el `Employee` solo
  crea marcajes de su propio empleado (sin suplantación). Inmutabilidad (`protect_evidence`/`block_delete`)
  intacta. Sin migración (cambio puro de Python).
- **Pruebas: 125/125 OK** en el site de pruebas dedicado. Lint/format limpios.

## Pendientes
- Revisar CI del PR y, tras autorización, `/ship merge` (detenerse antes del merge para revisar CI).
- Tras merge: cerrar release (tag + GitHub Release) `v0.6.1`.
- Staging: desplegar el hotfix para recuperar Check-in/Check-out (fuera del alcance de este PR).

## Siguiente paso
Crear el PR hacia `version-16` y verificar CI. Detenerse antes del merge.
