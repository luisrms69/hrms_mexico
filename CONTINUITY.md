# CONTINUITY — hrms_mexico

> Estado volátil de la tarea en curso (para retomar si se pierde contexto). El baseline del proyecto
> (versiones, sitios, puertos, dependencias, identidad) vive en `CLAUDE.md`, no aquí.

## Tarea en curso
PR de **v0.7.1** (PATCH sobre base 0.7.0) hacia `version-16`: corrección del informe de **incidencia
histórica** (dirigido a RR. HH., no al empleado) y **retiro del patch** de creación automática de
plantillas. **El PR no representa autorización de despliegue.**

## Estado
- Rama: `fix/mx-historica-template-y-retiro-patch` (desde `version-16`).
- Fix: `_process_backlog` usa `plantilla_historica` o mensaje por defecto RR. HH. embebido (no la
  plantilla ordinaria del empleado). Solo RR. HH., sin escalamiento; dedup/trazabilidad intactos.
- Campo opcional nuevo `MX Attendance Settings.plantilla_historica` (administrable desde GUI).
- Retirado el patch `create_default_alert_templates` + su referencia en `patches.txt` (sin tocar
  `Patch Log`, sin patch sustituto, sin `export-fixtures`; plantillas existentes intactas).
- **Pruebas: 146/146 OK** en el site de pruebas dedicado. Lint/format limpios. `bench migrate` limpio.

## Pendientes
- Revisar CI del PR y, tras autorización, `/ship merge` (detenerse antes del merge para revisar CI).
- Despliegue: `bench migrate` por el campo nuevo `plantilla_historica`. El retiro del patch no añade
  dependencia de migración.
- Correo histórico ya encolado en staging (texto de empleado, `Not Sent`): decisión operativa aparte
  (no se modifica por código; no se envía bajo `mute_emails`).
- Tras merge: cerrar release (tag + GitHub Release) `v0.7.1`.

## Siguiente paso
Crear el PR hacia `version-16` y verificar CI.
