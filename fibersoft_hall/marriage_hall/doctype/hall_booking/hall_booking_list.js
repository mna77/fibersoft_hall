frappe.listview_settings["Hall Booking"] = {
	add_fields: ["booking_status", "payment_status", "event_date", "hall", "shift", "outstanding_amount", "docstatus"],
	has_indicator_for_draft: 1,
	get_indicator(doc) {
		const c = (fibersoft_hall.STATUS_COLORS || {})[doc.booking_status] || { indicator: "gray" };
		return [__(doc.booking_status), c.indicator, "booking_status,=," + doc.booking_status];
	},
	formatters: {
		outstanding_amount(value) {
			return flt(value) > 0 ? `<span style="color:#dc2626;font-weight:600">${format_currency(value)}</span>` : format_currency(value);
		},
	},
	onload(listview) {
		listview.page.add_inner_button(__("Planner"), () => frappe.set_route("hall-planner"));
		listview.page.add_inner_button(__("Dashboard"), () => frappe.set_route("hall-dashboard"));
		listview.page.add_inner_button(__("Upcoming 7 Days"), () => {
			Promise.resolve(listview.filter_area.clear(false)).then(() => {
				listview.filter_area.add([
					["Hall Booking", "event_date", "between", [frappe.datetime.get_today(), frappe.datetime.add_days(frappe.datetime.get_today(), 7)]],
					["Hall Booking", "booking_status", "in", ["Tentative", "Confirmed"]],
				]);
			});
		}, __("Quick Filters"));
		listview.page.add_inner_button(__("Balance Due"), () => {
			Promise.resolve(listview.filter_area.clear(false)).then(() => listview.filter_area.add([["Hall Booking", "outstanding_amount", ">", 0],
				["Hall Booking", "booking_status", "not in", ["Cancelled", "Expired"]]]));
		}, __("Quick Filters"));
		listview.page.add_inner_button(__("Tentative Holds"), () => {
			Promise.resolve(listview.filter_area.clear(false)).then(() => listview.filter_area.add([["Hall Booking", "booking_status", "=", "Tentative"]]));
		}, __("Quick Filters"));
	},
};
