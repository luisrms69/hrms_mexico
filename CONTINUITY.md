# CONTINUITY — hrms_mexico

> Estado volátil de la tarea en curso (para retomar si se pierde contexto). El baseline del proyecto
> (versiones, sitios, puertos, dependencias, identidad) vive en `CLAUDE.md`, no aquí.

## Tarea en curso
Publicar los avances de los **bloques 1–5** vía PR **Draft** hacia `version-16` para ejecutar CI y dar
continuidad. **El PR NO representa aprobación funcional ni autorización de despliegue.**

## Estado
- Rama: `feat/mx-attendance-cierre-definitivo`. Versión objetivo del PR: **0.5.0** (MINOR sobre base 0.4.0).
- Commits del PR: `64ea396` (cierre definitivo R4/R7/R8 + aviso de turno siguiente + reporte diagnóstico)
  y `606abb4` (bloque 5: documento individual, firma simple PDF/hash/OTP, periodicidad, seam de
  conservación WORM en modo QA local) + commit de preparación del PR (bump/CONTINUITY/CHANGELOG).
- **Pruebas automatizadas: 110/110 OK** en el site de pruebas dedicado. Linters limpios.
- Modo de conservación actual: **QA local (archivo privado de Frappe, SIN WORM)**; producción WORM bloqueada.
- Firma para QA: **Simple (Desk), sin OTP**; OTP reforzado deshabilitado (falla de forma cerrada).

## Pendientes prioritarios (QA humano — NO sustituible por pruebas automáticas)
1. **QA GUI con un usuario rol Employee común** (`manual.qa@example.com` ligado a `HR-EMP-00002`):
   acceso a `/hrms`, **Check-in/Check-out**, crear **Attendance Request**, **envío por Workflow**
   (acción *Review*) y **aislamiento de permisos** (ve solo lo suyo). **Prioritario.**
2. QA administrativo y de los bloques restantes (cierre, firma) pendiente.

## Limitaciones / pendientes conocidos (documentados en el PR)
- **PWA no captura `custom_mx_evidencia` (Attach)**: el tipo `Attach` no está en `SUPPORTED_FIELD_TYPES`
  de la PWA; sí captura categoría (Select) y minutos (Int). Desk los captura todos.
- **Alertas/notificaciones (F01)**: validar **sin enviar correos al cliente** (mitigación de canal).
- **Integración WORM (Backblaze B2 Object Lock Compliance)** pendiente; seam desacoplado, sin cliente B2.
- **Verificación de canal + OTP reforzado** pendientes de implementar.
- **Validación jurídica** del mecanismo de firma simple pendiente (no afirmar cumplimiento legal).
- El **Workflow de aprobación del cliente** es configuración de sitio; **no** se distribuye desde `hrms_mexico`.

## Siguiente paso
Verificar la experiencia real de un empleado con rol Employee en `/hrms` (no sustituir por automatizadas).
