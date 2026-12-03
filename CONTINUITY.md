# CONTINUITY — hrms_mexico

> Estado volátil de la tarea en curso (para retomar si se pierde contexto). El baseline del proyecto
> (versiones, sitios, puertos, dependencias, identidad) vive en `CLAUDE.md`, no aquí.

## Tarea en curso
PR de la **política de permisos aprobada (ADR-0011)** hacia `version-16`. Versión objetivo **0.6.0**
(MINOR sobre base 0.5.0). **El PR no representa aprobación funcional ni autorización de despliegue.**

## Estado
- Rama: `feat/mx-permissions-policy` (desde `version-16`).
- Cambios: DocPerm de los DocTypes propios (Settings/Alert sin delete + HR User lectura; Summary sin
  submit para HR User; Acuse System Manager solo lectura); guards `on_trash` de Settings/Alert; no
  suplantación absoluta del acuse (controlador + firma); `get_proposed_period` por rol + Company; ADR-0011.
- **No** se tocan permisos nativos de Frappe/ERPNext/HRMS ni el Workflow del cliente; R4/R7/R8 e
  inmutabilidad intactos.
- **Pruebas: 122/122 OK** en el site de pruebas dedicado. Lint/format limpios.

## Pendientes
- **`bench migrate`** (al desplegar) para que la matriz DocPerm quede viva en cada site; las pruebas la
  validan de forma declarativa, el runtime la toma al migrar.
- Asignación de roles en staging (Ingrid = HR Manager + HR User) cuando esté disponible.
- QA GUI del piloto (marcajes + Attendance Request) sigue pendiente.

## Siguiente paso
Revisar CI del PR y, tras tu autorización, `/ship merge` (detenerse antes del merge para revisar CI).
