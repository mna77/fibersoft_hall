frappe.listview_settings["Hall Inquiry"] = {
	add_fields: ["status", "next_follow_up"],
	get_indicator(doc) {
		const map = { Open: "orange", "Follow Up": "yellow", Quoted: "blue", Converted: "green", Lost: "red" };
		if (["Open", "Follow Up", "Quoted"].includes(doc.status) && doc.next_follow_up && doc.next_follow_up < frappe.datetime.get_today()) {
			return [__("Follow-up Overdue"), "red", "next_follow_up,<," + frappe.datetime.get_today()];
		}
		return [__(doc.status), map[doc.status] || "gray", "status,=," + doc.status];
	},
};
