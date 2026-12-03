// Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
// For license information, please see license.txt

frappe.ui.form.on("MX Attendance Summary", {
	refresh(frm) {
		// Reconstruir el detalle diario bajo demanda (solo en borrador). El guardado ya reconstruye;
		// este botón permite recalcular tras cargar nuevos marcajes sin re-teclear el periodo.
		if (frm.doc.docstatus === 0 && !frm.is_new()) {
			frm.add_custom_button(__("Reconstruir jornada"), () => {
				frm.call("rebuild").then(() => frm.reload_doc());
			});
		}
		// ADR-0009: un periodo confirmado es definitivo y NO se rectifica. No se expone acción de
		// rectificación sobre un resumen ya confirmado.
	},

	// Bloque 5: al elegir empresa en un resumen NUEVO, propone el periodo según la periodicidad
	// configurada (sin tocar resúmenes existentes ni confirmados). Solo rellena campos vacíos.
	company(frm) {
		if (!frm.is_new() || !frm.doc.company) return;
		if (frm.doc.period_start || frm.doc.period_end) return;
		frappe.call({
			method: "hrms_mexico.periods.get_proposed_period",
			args: { company: frm.doc.company },
			callback: (r) => {
				if (!r.message) return;
				frm.set_value("period_start", r.message.period_start);
				frm.set_value("period_end", r.message.period_end);
			},
		});
	},
});
