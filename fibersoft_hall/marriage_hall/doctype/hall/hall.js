frappe.ui.form.on("Hall", {
	setup(frm) {
		frm.set_query("hall", "components", () => ({ filters: { is_combined: 0, name: ["!=", frm.doc.name || ""] } }));
		frm.set_query("cost_center", () => ({ filters: { is_group: 0 } }));
	},
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Planner"), () => frappe.set_route("hall-planner"));
		frm.add_custom_button(__("Bookings"), () => frappe.set_route("List", "Hall Booking", { hall: frm.doc.name }));
		frm.add_custom_button(__("Occupancy"), () => frappe.set_route("query-report", "Hall Occupancy", { hall: frm.doc.name }));
	},
});
