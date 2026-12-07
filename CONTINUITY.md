# CONTINUITY — hrms_mexico

> Estado volátil de la tarea en curso (para retomar si se pierde contexto). El baseline del proyecto
> (versiones, sitios, puertos, dependencias, identidad) vive en `CLAUDE.md`, no aquí.

## Tarea en curso
PR de **v0.7.0** (MINOR sobre base 0.6.1) hacia `version-16`: alertas por **correo** (F01 + llegada
tarde), rediseño del **diagnóstico de configuración** y corrección **D2** del cálculo provisional de
horas. **El PR no representa autorización de despliegue.**

## Estado
- Rama: `feat/mx-alertas-correo-diagnostico-d2` (desde `version-16`).
- Alertas: canal **correo nativo** (`frappe.sendmail now=False` → Email Queue; respeta `mute_emails`,
  no envía bajo bloqueo); job cada **5 min**; F01 ventana **14 días**; **incidencias atrasadas** (>24 h)
  solo informan a RR. HH. sin aviso urgente al empleado ni escalamiento; **llegada tarde** con
  tolerancia/horarios nativos del Shift Type. Campos nuevos solo en DocTypes propios.
- D2: fallback del resumen usa las reglas reales del Shift Type (sin diferir de HRMS); Attendance
  existente sigue siendo la fuente; sin turno, defaults documentados. No toca resúmenes confirmados.
- Diagnóstico: reporte rediseñado (semáforo + tarjetas + temas), sin nuevos DocTypes.
- **No** cambia el comportamiento de no-envío de correos (verificado: el diff no toca `mute_emails`/
  `site_config`/`.send()`/`flush`/scheduler).
- **Pruebas: 142/142 OK** en el site de pruebas dedicado. Lint/format limpios.

## Pendientes
- Revisar CI del PR y, tras autorización, `/ship merge` (detenerse antes del merge para revisar CI).
- Despliegue: `bench migrate` (3 campos + reconciliar scheduler a cron `*/5`); no retirar `mute_emails`
  sin purgar la cola `Not Sent`.
- Tras merge: cerrar release (tag + GitHub Release) `v0.7.0`.

## Siguiente paso
Crear el PR hacia `version-16` y verificar CI.
