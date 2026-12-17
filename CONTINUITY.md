# CONTINUITY — hrms_mexico

> Estado volátil de la tarea en curso (para retomar si se pierde contexto). El baseline del proyecto
> (versiones, sitios, puertos, dependencias, identidad) vive en `CLAUDE.md`, no aquí.

## Tarea en curso
PR de **v0.8.1** (PATCH sobre base 0.8.0) hacia `version-16`: **fix** del bloqueo de configuración de
Workflow en `Attendance Request` (`to_date` oculto + obligatorio sin default). v0.8.0 (avisos de ausencia/
omisión + regularización simplificada) ya está mergeada y liberada. **El PR no representa autorización de
despliegue.**

## Estado
- Rama: `fix/mx-to-date-hidden-reqd` (desde `version-16` @ `f33c10d`). Commit `fea031d`.
- **Causa raíz:** PS v0.8.0 ocultó `to_date` (nativo `reqd=1` sin default) → `check_hidden_and_mandatory`
  (omitida en `migrate`, activa fuera de él) bloqueaba el meta al configurar el Workflow
  (`HiddenAndMandatoryWithoutDefaultError`).
- **Fix:** PS `Attendance Request-to_date-reqd = 0`; el hook `before_validate` sigue garantizando
  `to_date = from_date`. Sin default artificial; diseño de "una sola fecha" intacto.
- **Pruebas:** reproducido (pre-fix) y verificado (post-fix: `validate_fields_for_doctype` OK + guardado
  efectivo de Workflow en dev). **186/186 OK**; ruff limpio; `migrate` limpio en dev y tests.

## Pendientes
- Revisar CI del PR; tras autorización, `/ship merge` (detenerse antes del merge).
- Despliegue staging/prod: `bench migrate` sincroniza el PS `to_date-reqd`; tras ello se puede configurar
  el Workflow «Aprobación de asistencia RRHH».
- Tras merge: cerrar release (tag + GitHub Release) `v0.8.1`.

## Siguiente paso
Crear el PR hacia `version-16` y verificar CI.
