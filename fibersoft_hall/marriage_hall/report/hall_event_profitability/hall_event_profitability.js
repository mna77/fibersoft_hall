frappe.query_reports["Hall Event Profitability"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Event Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start() },
		{ fieldname: "to_date", label: __("To Event Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
		{ fieldname: "hall", label: __("Hall"), fieldtype: "Link", options: "Hall" },
		{ fieldname: "event_type", label: __("Event Type"), fieldtype: "Link", options: "Hall Event Type" },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
		{ fieldname: "include_cancelled", label: __("Include Cancelled (cancellation income)"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (["profit", "margin"].includes(column.fieldname) && data) {
			return `<span style="color:${flt(data.profit) >= 0 ? "#059669" : "#dc2626"};font-weight:600">${value}</span>`;
		}
		return value;
	},
};
