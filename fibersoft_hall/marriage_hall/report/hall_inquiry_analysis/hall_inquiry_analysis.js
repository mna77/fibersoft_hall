frappe.query_reports["Hall Inquiry Analysis"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", reqd: 1, default: frappe.datetime.add_months(frappe.datetime.get_today(), -3) },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
		{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", default: "Source",
			options: "Source\nEvent Type\nHandled By\nMonth\nLost Reason\nPreferred Hall" },
	],
};
