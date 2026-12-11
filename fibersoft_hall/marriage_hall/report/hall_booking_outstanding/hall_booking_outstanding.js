frappe.query_reports["Hall Booking Outstanding"] = {
	filters: [
		{ fieldname: "hall", label: __("Hall"), fieldtype: "Link", options: "Hall" },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
		{ fieldname: "event_from", label: __("Event From"), fieldtype: "Date" },
		{ fieldname: "event_to", label: __("Event To"), fieldtype: "Date" },
		{ fieldname: "only_overdue", label: __("Only Overdue"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "overdue" && data && flt(data.overdue) > 0) return `<span style="color:#dc2626;font-weight:700">${value}</span>`;
		return value;
	},
	onload(report) {
		report.page.add_inner_button(__("WhatsApp Reminder (selected row)"), () => {
			const idx = report.datatable && report.datatable.rowmanager.getCheckedRows();
			const rows = (idx || []).map((i) => report.data[i]);
			if (!rows.length) return frappe.msgprint(__("Tick rows using the checkbox column first"));
			rows.forEach((r) => fibersoft_hall.open_whatsapp(r.name));
		});
	},
	get_datatable_options(options) {
		return Object.assign(options, { checkboxColumn: true });
	},
};
