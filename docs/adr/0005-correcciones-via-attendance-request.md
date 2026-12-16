# ADR-0005: Correcciones vía `Attendance Request` (una fecha por solicitud)

**Fecha:** 2026-11-19
**Status:** Propuesto · **matizado por [[0009-cierre-definitivo-no-rectificable]]** · **simplificado (2026-12-15, MVP 21-dic)**

> **Actualización (2026-12-15, MVP arranque 21-dic) — simplificación del formulario:**
> - **Motivo = campo nativo `reason`** (no un Custom Field de categoría). Se **amplían sus opciones** por
>   Customize Form (Property Setter `Attendance Request-reason-options`) conservando las nativas y
>   añadiendo los motivos de incidencia MX: *Salida olvidada, Entrada olvidada, Error de marcaje, Omisión
>   de marcaje, Otro*. Una solicitud con uno de esos motivos es una **regularización MX**
>   (`recognition.MX_REGULARIZATION_REASONS`). Verificado compatible: `get_attendance_status` trata
>   cualquier motivo no-WFH como *Present* (o *Half Day*); el controlador nativo **no** toca `Employee
>   Checkin`.
> - **`custom_mx_categoria` se retira** (deprecado oculto/`read_only`, conservado para no perder histórico);
>   todas sus dependencias se re-clavan a `reason` (recognition, `_is_regularized`, `_is_mx_regularization`,
>   rectificación).
> - **Minutos reconocidos (`custom_mx_minutos_reconocidos`) se elimina del diseño** (deprecado oculto, sin
>   pérdida de histórico). El MVP reconoce la **jornada PROGRAMADA del turno** (completa, o **media** con el
>   `half_day` nativo), derivada vía `get_employee_shift`. Mantiene la **regla de sustitución (R3)** sin
>   falsear marcajes. *Pendiente post-MVP:* reconocimiento parcial minuto-a-minuto si se requiere.
> - **Autorizador (`custom_mx_autorizador`) se elimina**; el aprobador queda en la **trazabilidad nativa**
>   del Workflow / `Version` (ver [[0003-trazabilidad-y-auditoria]]).
> - **Explicación (`explanation` nativo) obligatoria** en regularizaciones MX (validación en servidor, sin
>   Property Setter). **Evidencia** = Custom Field `Attach` opcional (en PWA, adjunto nativo).
> - **Rectificación** (`custom_mx_rectifica_a`/`custom_mx_rectificado_por`) se conserva **interna** (oculta),
>   fuera de la interfaz operativa del empleado.

> **Actualización (2026-11-29, ADR-0009):** el `cancel`/`amend` de `Attendance` contemplado en **R4**
> (extras por salida omitida) **no aplica a periodos cerrados**: un periodo confirmado es inmutable.
> Antes del cierre, las correcciones se tramitan por `Attendance Request` (incluida la **rectificación**
> como nueva solicitud ligada a la original, `custom_mx_rectifica_a`), sin cancelar ni enmendar
> asistencias de periodos ya cerrados.

## Contexto

Las omisiones, errores y regularizaciones deben documentarse **sin alterar** el marcaje original (ver ADR-0002). HRMS ya provee `Attendance Request` con flujo de aprobación.

## Decisión

Las correcciones se registran con el **`Attendance Request` nativo + Custom Fields** (motivo/categoría MX, `hora_salida_declarada` cuando aplique, `minutos_reconocidos_mx`, referencia a jornada/turno, resolución del aprobador), **limitado a una fecha por solicitud**. **No** se crea un DocType `MX Attendance Correction`. Las ausencias usan `Leave Application` y las horas extra `Overtime Slip`, ambos nativos.

**Sin OUT no se inserta un OUT ficticio (R2):** el empleado declara hora y motivo; el supervisor/RR. HH. valida y **reconoce minutos**. Sin resolución, la jornada queda **pendiente**; no se presume una hora de salida.

## Consecuencias

- La corrección aprobada se **refleja** en el `MX Attendance Summary` pero el `Employee Checkin` original queda intacto.
- **Regla de sustitución (R3):** los minutos reconocidos **sustituyen** a `Attendance.working_hours` en el resumen, **no se suman**.
- Una solicitud = una fecha (se valida). *Motivo:* v0.3 §5.1 exige asignar minutos inequívocamente a cada jornada; si la estructura no soporta multifecha con seguridad, se limita a **una fecha por solicitud** sin crear otro DocType.
- Una modificación tardía no debe alterar una resolución ya formalizada (definir tratamiento de rechazadas/canceladas/reemplazadas).
- **Horas extra — brecha funcional pendiente (R4):** `Overtime Slip` usa campos de `Attendance` (`actual_overtime_duration`); los minutos reconocidos **no** alimentan automáticamente el proceso de extras. El pago de extras derivadas de una **salida omitida** requiere un `cancel`/`amend` documentado de `Attendance` (sin tocar el Checkin), **probado** antes de declararlo integrado.
- Los únicos DocTypes propios del dominio siguen siendo `MX Attendance Summary` y `MX Attendance Acknowledgement`.

## Nota técnica (2026-12-03) — `override_doctype_class` (R8) y riesgo de colisión

La relajación del solape **solo para rectificaciones** (R8) y el salto de `validate_no_attendance_to_create`
en rectificaciones se implementan con una **subclase del controlador nativo** de `Attendance Request`
(`hrms_mexico.overrides.attendance_request.MXAttendanceRequest`), registrada vía
**`override_doctype_class`** en `hooks.py`. Es **necesario** a nivel de clase: esos métodos son internos
del controlador (los invoca `validate`/`before_submit`), **no** son `doc_events` interceptables por hook
de documento.

**Decisión (autorizada 2026-12-03):** se **mantiene** `override_doctype_class` por ser la intervención
mínima que habilita R8, junto con la supresión `# nosemgrep -- override-doctype-class` en `hooks.py`
(Semgrep `frappe-semgrep-rules.rules.override-doctype-class`). **Riesgo documentado:** `override_doctype_class`
**reemplaza** el controlador, de modo que (a) **solo una app** puede override `Attendance Request` —si otra
app instalada también lo override, hay **colisión** (gana una)— y (b) si HRMS cambia el contrato de los
métodos redefinidos, la redefinición podría **desalinearse en silencio**. `MXAttendanceRequest` **hereda**
del controlador nativo, por lo que el resto del comportamiento nativo se propaga por herencia.

**Migración futura (no ejecutada):** cuando proceda, evaluar sustituir `override_doctype_class` por
**`extend_doctype_class`** (mixin; soportado por Frappe, `frappe/model/document.py`), que **compone** por
MRO y permite que **varias apps coexistan**, eliminando el motivo de la advertencia de Semgrep. Es un
**refactor con pruebas propias** (reescribir `MXAttendanceRequest` como mixin que delega en el nativo por
`super()`) y **requiere autorización específica**; **no** se realiza en esta etapa.

## Notas

Desarrollada en la Etapa 3. Relacionada con [[0002-inmutabilidad-marcaje-original]] y [[0004-resumen-jornada-mx-attendance-summary]].
