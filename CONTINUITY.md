# CONTINUITY — hrms_mexico

> Estado volátil de la tarea en curso (para retomar si se pierde contexto). El baseline del proyecto
> (versiones, sitios, puertos, dependencias, identidad) vive en `CLAUDE.md`, no aquí.

## Tarea en curso
PR de **v0.8.0** (MINOR sobre base 0.7.1) hacia `version-16` con **tres desarrollos**: aviso de **ausencia
total**, aviso de **omisión de entrada** y **regularización simplificada** del `Attendance Request`.
**El PR no representa autorización de despliegue.**

## Estado
- Rama: `feat/mx-aviso-ausencia-total` (desde `version-16`). Commits: `ae51b03` (ausencia) · `cca638d`
  (omisión) · `cbdcc89` (regularización simplificada + docs) + bump 0.8.0.
- **Ausencia total** (`check_total_absences`, cron `*/5`): consume `Attendance` status=Absent; dedup por
  clave natural empleado+fecha+turno; apagado por defecto (`aviso_ausencia_activa`).
- **Omisión de entrada** (`check_missing_entries`, cron `*/5`): intra-día, inicio de turno + tolerancia sin
  IN; dedup con sellos propios; apagado por defecto (`aviso_omision_entrada_activa`).
- **Regularización simplificada:** Motivo = `reason` nativo ampliado por Property Setter; ocultar/autocompletar
  `to_date`/`shift`/`half_day`/`include_holidays`; explicación obligatoria; reconocimiento = jornada
  programada; `custom_mx_categoria`/`minutos`/`autorizador` deprecados (ocultos, histórico preservado);
  aprobador por trazabilidad nativa (Employee sin `submit`).
- **Pruebas: 186/186 OK**; lint/format limpios; `bench migrate` limpio en dev y tests.
- Prueba de permisos Employee: crea/envía a revisión, **no** puede aprobar/autoaprobarse (PermissionError).

## Pendientes
- Revisar CI del PR; tras autorización, `/ship merge` (detenerse antes del merge).
- Despliegue: `bench migrate` (campos/Property Setters nuevos). Config manual por empresa en el inventario
  privado (avisos apagados por defecto; `include_holidays=0` exige Holiday List).
- Tras merge: cerrar release (tag + GitHub Release) `v0.8.0`.

## Siguiente paso
Crear el PR hacia `version-16` y verificar CI.
