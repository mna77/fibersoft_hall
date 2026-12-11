// Hall Inquiry: lead capture, follow-ups, instant availability and one-click booking
const FH_INQ = "fibersoft_hall.marriage_hall.doctype.hall_inquiry.hall_inquiry.";

frappe.ui.form.on("Hall Inquiry", {
	setup(frm) {
		frm.set_query("preferred_hall", () => ({ filters: { is_active: 1 } }));
		frm.set_query("menu_package", () => ({ filters: { is_active: 1 } }));
	},
	refresh(frm) {
		frm.trigger("availability");
		if (frm.is_new()) return;
		const open = !["Converted", "Lost"].includes(frm.doc.status);
		if (open) {
			frm.add_custom_button(__("Create Booking"), () => frappe.model.open_mapped_doc({ method: FH_INQ + "make_booking", frm }))
				.addClass("btn-primary");
			frm.add_custom_button(__("Log Follow-up"), () => follow_up_dialog(frm));
			frm.add_custom_button(__("Mark Lost"), () => frappe.prompt([
				{ fieldname: "reason", fieldtype: "Select", label: __("Reason"), reqd: 1, options: "Date Not Available\nPrice Too High\nChose Other Venue\nEvent Cancelled\nNo Response\nOther" },
				{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks") },
			], (v) => frappe.call(FH_INQ + "mark_lost", { inquiry: frm.doc.name, ...v }).then(() => frm.reload_doc()), __("Mark Inquiry Lost")));
		}
		if (frm.doc.booking) frm.add_custom_button(__("Open Booking"), () => frappe.set_route("Form", "Hall Booking", frm.doc.booking));
		frm.add_custom_button(__("Free Slots on Date"), () => free_slots(frm));
		if (frm.doc.mobile_no) {
			frm.add_custom_button(__("WhatsApp"), () => {
				let p = String(frm.doc.mobile_no).replace(/\D/g, "");
				if (p.startsWith("0")) p = "92" + p.slice(1);
				const msg = __("Assalam o Alaikum {0}, thank you for your inquiry. {1} is available for your {2} on {3}. Estimated cost: {4}.",
					[frm.doc.customer_name, frm.doc.preferred_hall || __("Our hall"), frm.doc.event_type || __("event"),
						frm.doc.event_date ? frappe.datetime.str_to_user(frm.doc.event_date) : "", fibersoft_hall.fmt(frm.doc.estimated_amount)]);
				window.open(`https://wa.me/${p}?text=${encodeURIComponent(msg)}`, "_blank");
			});
		}
	},
	event_date: (frm) => frm.trigger("availability"),
	alternate_date: (frm) => frm.trigger("availability"),
	shift: (frm) => frm.trigger("availability"),
	preferred_hall: (frm) => frm.trigger("availability"),
	expected_guests: (frm) => frm.trigger("availability"),
	event_type(frm) {
		if (!frm.doc.event_type) return;
		frappe.db.get_value("Hall Event Type", frm.doc.event_type, ["default_shift", "default_menu_package"]).then((r) => {
			if (r.message.default_shift && !frm.doc.shift) frm.set_value("shift", r.message.default_shift);
			if (r.message.default_menu_package && !frm.doc.menu_package) frm.set_value("menu_package", r.message.default_menu_package);
		});
	},
	mobile_no(frm) {
		const digits = String(frm.doc.mobile_no || "").replace(/\D/g, "").slice(-10);
		if (digits.length < 10 || frm.doc.customer) return;
		frappe.db.get_list("Customer", { filters: { mobile_no: ["like", `%${digits}`] }, fields: ["name", "customer_name"], limit: 1 }).then((r) => {
			if (r.length) {
				frm.set_value("customer", r[0].name);
				frm.set_value("source", "Repeat Customer");
				frappe.show_alert({ message: __("Returning customer: {0}", [r[0].customer_name]), indicator: "blue" });
			}
		});
	},
	availability(frm) {
		const $w = frm.get_field("availability_html").$wrapper;
		const d = frm.doc;
		if (!(d.event_date && d.shift) || ["Converted", "Lost"].includes(d.status)) return $w.html("");
		const dates = [d.event_date, d.alternate_date].filter(Boolean);
		Promise.all(dates.map((dt) => d.preferred_hall
			? frappe.call("fibersoft_hall.utils.check_availability", { hall: d.preferred_hall, event_date: dt, shift: d.shift, guests: d.expected_guests || 0 })
			: frappe.call("fibersoft_hall.utils.find_free_slots", { event_date: dt, guests: d.expected_guests || 0 })
		)).then((res) => {
			const esc = fibersoft_hall.esc;
			$w.html(res.map((r, i) => {
				const dt = frappe.datetime.str_to_user(dates[i]);
				if (d.preferred_hall) {
					const m = r.message;
					if (m.available) return `<div class="fh-avail ok">✔ ${__("{0} is free on {1} ({2})", [esc(d.preferred_hall), dt, esc(d.shift)])}</div>`;
					const halls = ((m.alternatives || {}).halls || []).map((h) => esc(h.hall)).join(", ");
					const shifts = ((m.alternatives || {}).shifts || []).map((h) => esc(h.shift)).join(", ");
					return `<div class="fh-avail bad">✖ ${__("{0} is booked on {1} ({2})", [esc(d.preferred_hall), dt, esc(d.shift)])}
						${halls ? "<br>" + __("Free halls") + ": " + halls : ""}${shifts ? "<br>" + __("Free shifts") + ": " + shifts : ""}</div>`;
				}
				const free = (r.message || []).filter((x) => x.shift === d.shift);
				return free.length
					? `<div class="fh-avail ok">✔ ${dt} (${esc(d.shift)}): ${free.map((x) => esc(x.hall)).join(", ")}</div>`
					: `<div class="fh-avail bad">✖ ${__("No hall free on {0} ({1})", [dt, esc(d.shift)])}</div>`;
			}).join(""));
		});
	},
});

function follow_up_dialog(frm) {
	frappe.prompt([
		{ fieldname: "mode", fieldtype: "Select", label: __("Mode"), options: "Call\nWhatsApp\nVisit\nEmail\nSMS", default: "Call" },
		{ fieldname: "remarks", fieldtype: "Small Text", label: __("What was discussed?"), reqd: 1 },
		{ fieldname: "next_follow_up", fieldtype: "Date", label: __("Next Follow-up"), default: frappe.datetime.add_days(frappe.datetime.get_today(), 2) },
		{ fieldname: "status", fieldtype: "Select", label: __("Status"), options: "\nFollow Up\nQuoted", default: frm.doc.status === "Open" ? "Follow Up" : "" },
	], (v) => frappe.call(FH_INQ + "add_follow_up", { inquiry: frm.doc.name, ...v }).then(() => frm.reload_doc()), __("Log Follow-up"), __("Save"));
}

function free_slots(frm) {
	if (!frm.doc.event_date) return frappe.msgprint(__("Set the preferred date first"));
	frappe.call("fibersoft_hall.utils.find_free_slots", { event_date: frm.doc.event_date, guests: frm.doc.expected_guests || 0 }).then((r) => {
		const rows = r.message || [], esc = fibersoft_hall.esc;
		frappe.msgprint({
			title: __("Free on {0}", [frappe.datetime.str_to_user(frm.doc.event_date)]), wide: true,
			message: rows.length ? `<table class="fh-table"><thead><tr><th>${__("Hall")}</th><th>${__("Shift")}</th><th class="num">${__("Seats")}</th><th class="num">${__("Rent")}</th></tr></thead><tbody>
				${rows.map((x) => `<tr><td>${esc(x.hall)}</td><td>${esc(x.shift)}</td><td class="num">${x.seating_capacity}</td><td class="num">${fibersoft_hall.fmt(x.rent)}</td></tr>`).join("")}</tbody></table>`
				: __("Nothing free for this date and guest count"),
		});
	});
}
