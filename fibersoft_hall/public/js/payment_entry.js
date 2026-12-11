frappe.ui.form.on("Payment Entry", {
	refresh(frm) {
		if (frm.doc.hall_booking) {
			frm.add_custom_button(__("Hall Booking"), () => frappe.set_route("Form", "Hall Booking", frm.doc.hall_booking), __("View"));
			if (frm.doc.docstatus === 1) {
				frm.add_custom_button(__("Hall Payment Receipt"), () => fibersoft_hall.print("Payment Entry", frm.doc.name, "Hall Payment Receipt"), __("View"));
			}
		}
	},
});
