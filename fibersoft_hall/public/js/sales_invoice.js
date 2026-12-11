frappe.ui.form.on("Sales Invoice", {
	refresh(frm) {
		if (frm.doc.hall_booking) {
			frm.add_custom_button(__("Hall Booking"), () => frappe.set_route("Form", "Hall Booking", frm.doc.hall_booking), __("View"));
			frm.add_custom_button(__("Hall Final Bill"), () => fibersoft_hall.print("Sales Invoice", frm.doc.name, "Hall Final Bill"), __("View"));
		}
	},
});
