frappe.query_reports["Hall Kitchen Requirement"] = {
	filters: [
		{ fieldname: "from_date", label: __("Events From"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
		{ fieldname: "to_date", label: __("Events To"), fieldtype: "Date", reqd: 1, default: frappe.datetime.add_days(frappe.datetime.get_today(), 7) },
		{ fieldname: "hall", label: __("Hall"), fieldtype: "Link", options: "Hall" },
		{ fieldname: "warehouse", label: __("Kitchen Warehouse"), fieldtype: "Link", options: "Warehouse" },
		{ fieldname: "include_tentative", label: __("Include Tentative"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "shortage" && data && flt(data.shortage) > 0) return `<span style="color:#dc2626;font-weight:700">${value}</span>`;
		return value;
	},
	onload(report) {
		report.page.add_inner_button(__("Create Purchase Request for Shortages"), () => {
			frappe.call({
				method: "fibersoft_hall.marriage_hall.report.hall_kitchen_requirement.hall_kitchen_requirement.make_material_request",
				args: { filters: report.get_values() }, freeze: true,
			}).then((r) => frappe.set_route("Form", "Material Request", r.message));
		});
	},
};
