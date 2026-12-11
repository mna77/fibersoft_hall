frappe.views.calendar["Hall Booking"] = {
	field_map: {
		start: "start_datetime",
		end: "end_datetime",
		id: "name",
		title: "customer_name",
		allDay: "all_day",
		status: "booking_status",
		color: "color",
	},
	style_map: {
		Tentative: "warning", Confirmed: "info", "In Progress": "primary", Completed: "success",
		Billed: "success", Cancelled: "danger", Expired: "default",
	},
	order_by: "start_datetime",
	get_events_method: "fibersoft_hall.planner.get_calendar_events",
	filters: [
		{ fieldtype: "Link", fieldname: "hall", options: "Hall", label: __("Hall") },
		{ fieldtype: "Link", fieldname: "event_type", options: "Hall Event Type", label: __("Event Type") },
	],
};
