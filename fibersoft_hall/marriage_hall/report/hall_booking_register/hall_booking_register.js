frappe.query_reports["Hall Booking Register"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Event Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start() },
		{ fieldname: "to_date", label: __("To Event Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
		{ fieldname: "hall", label: __("Hall"), fieldtype: "Link", options: "Hall" },
		{ fieldname: "shift", label: __("Shift"), fieldtype: "Link", options: "Hall Shift" },
		{ fieldname: "event_type", label: __("Event Type"), fieldtype: "Link", options: "Hall Event Type" },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
		{ fieldname: "booking_status", label: __("Status"), fieldtype: "Select", options: "\nTentative\nConfirmed\nIn Progress\nCompleted\nBilled\nCancelled\nExpired" },
		{ fieldname: "payment_status", label: __("Payment"), fieldtype: "Select", options: "\nUnpaid\nPartly Paid\nAdvance Received\nFully Paid\nRefunded" },
		{ fieldname: "include_cancelled", label: __("Include Cancelled / Expired"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "booking_status" && data && fibersoft_hall.STATUS_COLORS[data.booking_status]) return fibersoft_hall.pill(data.booking_status);
		if (column.fieldname === "outstanding_amount" && data && flt(data.outstanding_amount) > 0) return `<span style="color:#dc2626;font-weight:600">${value}</span>`;
		return value;
	},
};
