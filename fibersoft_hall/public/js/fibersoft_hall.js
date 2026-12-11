// Fibersoft Hall Manager — shared front-end helpers
frappe.provide("fibersoft_hall");

fibersoft_hall.STATUS_COLORS = {
	Tentative: { bg: "#FEF3C7", fg: "#92400E", dot: "#F59E0B", indicator: "orange" },
	Confirmed: { bg: "#DBEAFE", fg: "#1E40AF", dot: "#3B82F6", indicator: "blue" },
	"In Progress": { bg: "#EDE9FE", fg: "#5B21B6", dot: "#8B5CF6", indicator: "purple" },
	Completed: { bg: "#D1FAE5", fg: "#065F46", dot: "#10B981", indicator: "green" },
	Billed: { bg: "#CCFBF1", fg: "#115E59", dot: "#14B8A6", indicator: "cyan" },
	Cancelled: { bg: "#FEE2E2", fg: "#991B1B", dot: "#EF4444", indicator: "red" },
	Expired: { bg: "#F3F4F6", fg: "#4B5563", dot: "#9CA3AF", indicator: "gray" },
};

fibersoft_hall.currency = function () {
	return (
		frappe.boot.sysdefaults.currency ||
		frappe.defaults.get_default("currency") ||
		"PKR"
	);
};

fibersoft_hall.fmt = function (v, opts) {
	return format_currency(flt(v), fibersoft_hall.currency(), (opts && opts.precision) ?? 0);
};

fibersoft_hall.short = function (v) {
	v = flt(v);
	const a = Math.abs(v);
	if (a >= 1e7) return (v / 1e7).toFixed(2).replace(/\.00$/, "") + " Cr";
	if (a >= 1e5) return (v / 1e5).toFixed(2).replace(/\.00$/, "") + " Lac";
	if (a >= 1e3) return (v / 1e3).toFixed(1).replace(/\.0$/, "") + "K";
	return format_number(v, null, 0);
};

fibersoft_hall.pill = function (status) {
	const c = fibersoft_hall.STATUS_COLORS[status] || fibersoft_hall.STATUS_COLORS.Expired;
	return `<span class="fh-pill" style="background:${c.bg};color:${c.fg}"><i style="background:${c.dot}"></i>${__(status)}</span>`;
};

fibersoft_hall.esc = function (s) {
	return frappe.utils.escape_html(s == null ? "" : String(s));
};

fibersoft_hall.open_whatsapp = function (booking) {
	frappe.call("fibersoft_hall.booking_actions.get_whatsapp_message", { booking }).then((r) => {
		const d = r.message || {};
		if (!d.phone) {
			frappe.msgprint(__("No mobile number on this booking"));
			return;
		}
		window.open(`https://wa.me/${d.phone}?text=${encodeURIComponent(d.message || "")}`, "_blank");
	});
};

fibersoft_hall.print = function (doctype, name, format) {
	const url = frappe.urllib.get_full_url(
		`/printview?doctype=${encodeURIComponent(doctype)}&name=${encodeURIComponent(name)}` +
			`&format=${encodeURIComponent(format)}&no_letterhead=0&trigger_print=1`
	);
	window.open(url, "_blank");
};
