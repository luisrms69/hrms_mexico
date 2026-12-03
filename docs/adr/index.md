# Decisiones arquitectónicas (ADR) — hrms_mexico

Cada ADR documenta **una** decisión y tiene su propio `Status`
(`Propuesto` → `Aceptado`/`Activo` → `Cerrado`), aprobable y cerrable de forma independiente.

| ADR | Tema | Status |
|---|---|---|
| [0000](0000-estado-inicial-app.md) | Estado inicial del app | Activo |
| [0001](0001-estrategia-reutilizar-hrms-nativo.md) | Reutilizar HRMS nativo con mínima alteración | Propuesto |
| [0002](0002-inmutabilidad-marcaje-original.md) | Inmutabilidad absoluta del marcaje original | Propuesto |
| [0003](0003-trazabilidad-y-auditoria.md) | Trazabilidad y auditoría | Propuesto |
| [0004](0004-resumen-jornada-mx-attendance-summary.md) | Resumen de jornada — `MX Attendance Summary` | Propuesto · parcialmente superado por 0009 |
| [0005](0005-correcciones-via-attendance-request.md) | Correcciones vía `Attendance Request` (1 fecha) | Propuesto · matizado por 0009 |
| [0006](0006-acuse-empleado-mx-attendance-acknowledgement.md) | Acuse del empleado — `MX Attendance Acknowledgement` | Aceptado · contradicción con 0009 resuelta |
| [0007](0007-cumplimiento-normativo-mx.md) | Cumplimiento normativo MX — enfoque y supuestos | Propuesto |
| [0008](0008-criptografia-fuera-de-alcance-inicial.md) | Criptografía fuera de alcance inicial | Propuesto |
| [0009](0009-cierre-definitivo-no-rectificable.md) | Cierre definitivo — periodo inmutable y no rectificable | Aceptado |
| [0010](0010-firma-electronica-simple-reforzada.md) | Firma electrónica simple reforzada (OTP + PDF + hash) | Aceptado · entrega OTP pendiente de canal |
| [0011](0011-matriz-permisos.md) | Matriz de permisos (política aprobada) | Aceptado |
