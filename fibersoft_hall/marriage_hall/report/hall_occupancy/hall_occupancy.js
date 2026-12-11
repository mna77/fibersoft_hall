frappe.query_reports["Hall Occupancy"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", reqd: 1, default: frappe.datetime.year_start() },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", reqd: 1, default: frappe.datetime.year_end() },
		{ fieldname: "hall", label: __("Hall"), fieldtype: "Link", options: "Hall" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldtype === "Percent" && data) {
			const v = flt(data[column.fieldname]);
			const bg = v >= 70 ? "#D1FAE5" : v >= 40 ? "#FEF3C7" : v > 0 ? "#FCE7F3" : "transparent";
			return `<div style="background:${bg};border-radius:4px;padding:0 4px">${value}</div>`;
		}
		return value;
	},
};
