// Copyright (c) 2026, Fibersoft and contributors
// Hall Booking form: live availability, pricing, payments, event execution, billing and analysis.

const FH_ACT = "fibersoft_hall.booking_actions.";

frappe.ui.form.on("Hall Booking", {
	setup(frm) {
		frm.set_query("hall", () => ({ filters: { is_active: 1 } }));
		frm.set_query("shift", () => ({ filters: { is_active: 1 } }));
		frm.set_query("menu_package", () => ({ filters: { is_active: 1 } }));
		frm.set_query("cost_center", () => ({ filters: { company: frm.doc.company, is_group: 0 } }));
		frm.set_query("item", "services", () => ({ filters: { is_sales_item: 1, disabled: 0 } }));
		frm.set_query("item", "menu_items", () => ({ filters: { disabled: 0 } }));
		frm.set_query("supplier", "services", () => ({ filters: { disabled: 0 } }));
		frm.set_query("taxes_and_charges", () => ({ filters: { company: frm.doc.company } }));
	},

	onload(frm) {
		frm._tax = { percent: 0, fixed: 0 };
		if (frm.doc.taxes_and_charges) frm.trigger("taxes_and_charges");
	},

	refresh(frm) {
		frm.trigger("render_overview");
		frm.trigger("check_availability");
		frm.trigger("add_buttons");
		if (!frm.is_new() && frm.doc.docstatus === 1) {
			frm.trigger("render_kitchen");
			frm.trigger("render_profit");
		} else {
			frm.get_field("kitchen_html").$wrapper.html(
				`<div class="fh-empty">${__("Kitchen reconciliation is available after the booking is confirmed.")}</div>`
			);
			frm.get_field("profit_html").$wrapper.html(
				`<div class="fh-empty">${__("Profitability is available after the booking is confirmed.")}</div>`
			);
		}
		if (frm.doc.docstatus === 0 && !frm.is_new() && !frm.is_dirty()) {
			setTimeout(() => frm.page.btn_primary && frm.page.btn_primary.find(".btn-label, span").first().text(__("Confirm Booking")), 50);
		}
		const c = fibersoft_hall.STATUS_COLORS[frm.doc.booking_status];
		if (c && !frm.is_new()) frm.page.set_indicator(__(frm.doc.booking_status), c.indicator);
	},

	// ------------------------------------------------------------------ event & slot
	event_type(frm) {
		if (!frm.doc.event_type) return;
		frappe.db.get_value("Hall Event Type", frm.doc.event_type, ["default_shift", "default_menu_package"]).then((r) => {
			const v = r.message || {};
			if (v.default_shift && !frm.doc.shift) frm.set_value("shift", v.default_shift);
			if (v.default_menu_package && !frm.doc.menu_package) frm.set_value("menu_package", v.default_menu_package);
		});
	},
	shift(frm) {
		if (frm.doc.shift && !frm.doc.custom_timing) {
			frappe.db.get_value("Hall Shift", frm.doc.shift, ["from_time", "to_time"]).then((r) => {
				frm.set_value("from_time", r.message.from_time);
				frm.set_value("to_time", r.message.to_time);
			});
		}
		frm.trigger("set_rent");
	},
	hall(frm) {
		frm.trigger("set_rent");
	},
	event_date(frm) {
		frm.trigger("set_rent");
	},
	custom_timing(frm) {
		if (!frm.doc.custom_timing) frm.trigger("shift");
	},
	from_time(frm) {
		frm.trigger("check_availability");
	},
	to_time(frm) {
		frm.trigger("check_availability");
	},
	set_rent(frm) {
		frm.trigger("check_availability");
		if (!(frm.doc.hall && frm.doc.shift && frm.doc.event_date) || frm.doc.docstatus !== 0) return;
		frappe.call("fibersoft_hall.utils.get_hall_rent", {
			hall: frm.doc.hall, shift: frm.doc.shift, event_date: frm.doc.event_date,
		}).then((r) => {
			if (!r.message) return;
			frm.set_value("hall_rent", r.message.rent);
			frm.set_value("rent_basis", r.message.basis);
		});
	},

	check_availability(frm) {
		const $w = frm.get_field("availability_html").$wrapper;
		const d = frm.doc;
		if (!(d.hall && d.event_date && d.shift) || ["Cancelled", "Billed", "Completed"].includes(d.booking_status) || d.docstatus === 2) {
			$w.html(d.hall && d.event_date && d.shift ? "" : `<div class="fh-avail wait">${__("Select hall, date and shift to check availability")}</div>`);
			return;
		}
		clearTimeout(frm._avail_timer);
		frm._avail_timer = setTimeout(() => {
			frappe.call({
				method: "fibersoft_hall.utils.check_availability",
				args: {
					hall: d.hall, event_date: d.event_date, shift: d.shift, guests: d.guests || 0,
					from_time: d.custom_timing ? d.from_time : null, to_time: d.custom_timing ? d.to_time : null,
					exclude: frm.is_new() ? null : d.name,
				},
				callback: (r) => render_availability(frm, r.message || {}),
			});
		}, 350);
	},

	// ------------------------------------------------------------------ pricing
	menu_package(frm) {
		if (!frm.doc.menu_package) return;
		frappe.db.get_doc("Hall Menu Package", frm.doc.menu_package).then((p) => {
			frm.set_value("package_rate", p.per_head_rate);
			const extras = (frm.doc.menu_items || []).filter((m) => m.is_extra);
			frm.clear_table("menu_items");
			p.items.forEach((i) => frm.add_child("menu_items", {
				item: i.item, item_name: i.item_name, course: i.course, qty_per_head: i.qty_per_head, uom: i.uom,
			}));
			extras.forEach((m) => frm.add_child("menu_items", m));
			frm.refresh_field("menu_items");
			if (p.min_guests && (frm.doc.guests || 0) < p.min_guests) {
				frappe.show_alert({ message: __("This package needs at least {0} guests", [p.min_guests]), indicator: "orange" });
			}
			calculate(frm);
		});
	},
	package_rate: (frm) => calculate(frm),
	guests(frm) {
		calculate(frm);
		frm.trigger("check_availability");
	},
	hall_rent: (frm) => calculate(frm),
	discount_percent: (frm) => calculate(frm),
	discount_amount(frm) {
		if (frm._setting_discount) return;
		if (flt(frm.doc.discount_percent)) {
			frm._setting_discount = true;
			frm.set_value("discount_percent", 0).then(() => (frm._setting_discount = false));
		}
		calculate(frm);
	},
	taxes_and_charges(frm) {
		frappe.call("fibersoft_hall.utils.get_tax_info", { template: frm.doc.taxes_and_charges || "" }).then((r) => {
			frm._tax = r.message || { percent: 0, fixed: 0 };
			calculate(frm);
		});
	},
	security_deposit: (frm) => frm.trigger("render_overview"),

	// ------------------------------------------------------------------ panels
	render_overview(frm) {
		const d = frm.doc;
		const $w = frm.get_field("status_html").$wrapper;
		if (frm.is_new()) {
			$w.html("");
			return;
		}
		const netPaid = flt(d.paid_amount) - flt(d.refunded_amount);
		const total = flt(d.billed_amount) || flt(d.grand_total);
		const pct = total ? Math.min(100, Math.round((netPaid / total) * 100)) : 0;
		const days = frappe.datetime.get_day_diff(d.event_date, frappe.datetime.get_today());
		const dayTxt = days > 1 ? __("in {0} days", [days]) : days === 1 ? __("tomorrow") : days === 0 ? __("today") : __("{0} days ago", [-days]);
		const next = (d.payment_schedule || []).find((r) => r.status !== "Paid");
		const card = (accent, label, value, sub) =>
			`<div class="fh-ov-card" style="--fh-accent:${accent}"><div class="fh-ov-label">${label}</div><div class="fh-ov-value">${value}</div><div class="fh-ov-sub">${sub || ""}</div></div>`;
		let deposit = "";
		if (flt(d.security_deposit) || flt(d.deposit_received)) {
			deposit = card("#EC4899", __("Security Deposit"), fibersoft_hall.fmt(flt(d.deposit_received) - flt(d.deposit_refunded) - flt(d.deposit_deducted)),
				`${__(d.deposit_status || "")} · ${__("required")} ${fibersoft_hall.fmt(d.security_deposit)}`);
		}
		$w.html(`<div class="fh-overview">
			${card((fibersoft_hall.STATUS_COLORS[d.booking_status] || {}).dot, __("Status"), fibersoft_hall.pill(d.booking_status),
				d.docstatus === 0 && d.hold_until ? __("Slot held until {0}", [frappe.datetime.str_to_user(d.hold_until)]) : __(d.payment_status || ""))}
			${card("#8B5CF6", __("Event"), fibersoft_hall.esc(frappe.datetime.str_to_user(d.event_date)), `${fibersoft_hall.esc(d.shift || "")} · ${dayTxt}`)}
			${card("#14B8A6", __("Collected"), fibersoft_hall.fmt(netPaid),
				`${pct}% ${__("of")} ${fibersoft_hall.fmt(total)}<div class="fh-progress"><div style="width:${pct}%"></div></div>`)}
			${card(flt(d.outstanding_amount) > 0 ? "#EF4444" : "#10B981", flt(d.outstanding_amount) < 0 ? __("Excess Paid") : __("Balance Due"),
				fibersoft_hall.fmt(Math.abs(flt(d.outstanding_amount))),
				next ? __("Next: {0} on {1}", [fibersoft_hall.fmt(flt(next.amount) - flt(next.paid_amount)), frappe.datetime.str_to_user(next.due_date)]) : "")}
			${deposit}
		</div>`);
	},

	render_kitchen(frm) {
		const $w = frm.get_field("kitchen_html").$wrapper;
		frappe.call(FH_ACT + "get_kitchen_reconciliation", { booking: frm.doc.name }).then((r) => {
			const m = r.message || { rows: [], entries: [] };
			if (!m.rows.length) {
				$w.html(`<div class="fh-empty">${__("Add dishes that have a default BOM (or stock items) to the menu to plan kitchen material.")}</div>`);
				return;
			}
			const n = (v) => format_number(v, null, 2);
			const rows = m.rows.map((x) => `<tr>
				<td><b>${fibersoft_hall.esc(x.item_name)}</b><div class="text-muted small">${fibersoft_hall.esc(x.dishes)}</div></td>
				<td>${fibersoft_hall.esc(x.uom)}</td><td class="num">${n(x.planned)}</td><td class="num">${n(x.issued)}</td>
				<td class="num">${n(x.returned)}</td><td class="num"><b>${n(x.consumed)}</b></td>
				<td class="num ${x.variance > 0.0005 ? "fh-neg" : x.variance < -0.0005 ? "fh-pos" : ""}">${x.variance > 0 ? "+" : ""}${n(x.variance)}</td>
				<td class="num">${fibersoft_hall.fmt(x.cost)}</td>
				<td class="num ${x.in_stock < Math.max(0, x.planned - x.issued) ? "fh-neg" : ""}">${n(x.in_stock)}</td></tr>`).join("");
			const total = m.rows.reduce((a, x) => a + flt(x.cost), 0);
			const entries = (m.entries || []).map((e) =>
				`<a class="fh-chip" href="/app/stock-entry/${e.name}">${e.name} · ${__(e.purpose)}${e.docstatus === 0 ? " (" + __("Draft") + ")" : ""}</a>`).join("");
			$w.html(`<div class="text-muted small" style="margin-bottom:6px">${__("Planned for {0} guests from dish BOMs. Variance = consumed − planned (red = over-use).", [m.guests])}</div>
				<div style="overflow:auto"><table class="fh-table"><thead><tr><th>${__("Material")}</th><th>${__("UOM")}</th>
				<th class="num">${__("Planned")}</th><th class="num">${__("Issued")}</th><th class="num">${__("Returned")}</th>
				<th class="num">${__("Consumed")}</th><th class="num">${__("Variance")}</th><th class="num">${__("Cost")}</th>
				<th class="num">${__("Kitchen Stock")}</th></tr></thead><tbody>${rows}</tbody>
				<tfoot><tr><td colspan="7"><b>${__("Net food cost")}</b></td><td class="num"><b>${fibersoft_hall.fmt(total)}</b></td><td></td></tr></tfoot></table></div>
				<div class="fh-chips">${entries}</div>`);
		});
	},

	render_profit(frm) {
		const $w = frm.get_field("profit_html").$wrapper;
		frappe.call(FH_ACT + "get_profitability", { booking: frm.doc.name }).then((r) => {
			const p = r.message;
			if (!p) return;
			const card = (accent, label, value, sub) =>
				`<div class="fh-ov-card" style="--fh-accent:${accent}"><div class="fh-ov-label">${label}</div><div class="fh-ov-value">${value}</div><div class="fh-ov-sub">${sub || ""}</div></div>`;
			const lines = (rows, sign) => rows.map((x) => `<tr><td>${fibersoft_hall.esc(x.account)}</td><td class="num">${fibersoft_hall.fmt(x.amount)}</td></tr>`).join("")
				|| `<tr><td colspan="2" class="text-muted">${__("Nothing posted yet")}</td></tr>`;
			$w.html(`<div class="fh-overview">
				${card("#14B8A6", __("Revenue Posted"), fibersoft_hall.fmt(p.total_revenue), p.billed ? __("Final bill posted") : __("Expected still to bill: {0}", [fibersoft_hall.fmt(p.expected_revenue)]))}
				${card("#EF4444", __("Costs Posted"), fibersoft_hall.fmt(p.total_cost), p.pending_vendor_cost ? __("+ vendor costs not yet invoiced: {0}", [fibersoft_hall.fmt(p.pending_vendor_cost)]) : __("Food, vendors and expenses"))}
				${card(p.profit >= 0 ? "#10B981" : "#EF4444", __("Profit (Posted)"), fibersoft_hall.fmt(p.profit), __("Margin {0}%", [flt(p.margin, 1)]))}
				${card("#8B5CF6", __("Projected Profit"), fibersoft_hall.fmt(p.projected_profit), __("Margin {0}%", [flt(p.projected_margin, 1)]))}
				${card("#F59E0B", __("Per Head"), fibersoft_hall.fmt(p.revenue_per_head), __("Cost {0} · {1} guests", [fibersoft_hall.fmt(p.cost_per_head), p.guests]))}
			</div>
			<div class="row"><div class="col-md-6"><table class="fh-table"><thead><tr><th>${__("Income Account")}</th><th class="num">${__("Amount")}</th></tr></thead><tbody>${lines(p.revenue)}</tbody></table></div>
			<div class="col-md-6"><table class="fh-table"><thead><tr><th>${__("Expense Account")}</th><th class="num">${__("Amount")}</th></tr></thead><tbody>${lines(p.costs)}</tbody></table></div></div>
			<div class="text-muted small" style="margin-top:6px">${__("Figures come from the general ledger, filtered by this booking's accounting dimension.")}</div>`);
		});
	},

	// ------------------------------------------------------------------ buttons
	add_buttons(frm) {
		const d = frm.doc;
		if (frm.is_new()) return;
		const st = d.booking_status;
		const active = !["Cancelled", "Expired"].includes(st);
		const PAY = __("Payments"), EVT = __("Event"), BK = __("Booking"), SH = __("Share");

		if (active && st !== "Billed" || (st === "Billed" && flt(d.outstanding_amount) > 0)) {
			frm.add_custom_button(__("Receive Payment"), () => receive_payment_dialog(frm), PAY);
		}
		if (active && flt(d.security_deposit) && flt(d.deposit_received) < flt(d.security_deposit)) {
			frm.add_custom_button(__("Receive Security Deposit"), () => deposit_dialog(frm), PAY);
		}
		if (d.deposit_status === "Held") {
			frm.add_custom_button(__("Settle Security Deposit"), () => settle_dialog(frm), PAY);
		}
		if (flt(d.outstanding_amount) < -0.5 && frm.doc.__onload && frm.doc.__onload.is_manager) {
			frm.add_custom_button(__("Refund Excess Payment"), () => refund_excess_dialog(frm), PAY);
		}

		if (d.docstatus === 0) {
			if (st === "Tentative" || st === "Expired") {
				frm.add_custom_button(__("Extend Hold"), () => extend_hold_dialog(frm), BK);
			}
			frm.add_custom_button(__("Reschedule"), () => reschedule_dialog(frm), BK);
			if (st !== "Cancelled") frm.add_custom_button(__("Cancel Booking"), () => cancel_dialog(frm), BK);
		}
		if (d.docstatus === 1) {
			if (st === "Confirmed") {
				frm.add_custom_button(__("Start Event"), () => frm.call({ method: FH_ACT + "start_event", args: { booking: d.name } }).then(() => frm.reload_doc()), EVT);
			}
			if (["Confirmed", "In Progress"].includes(st)) {
				frm.add_custom_button(__("Complete Event"), () => complete_dialog(frm), EVT);
			}
			if (["Confirmed", "In Progress", "Completed"].includes(st)) {
				frm.add_custom_button(__("Kitchen Issue (from Menu)"), () =>
					frappe.call(FH_ACT + "make_kitchen_issue", { booking: d.name }).then((r) => frappe.set_route("Form", "Stock Entry", r.message)), EVT);
				frm.add_custom_button(__("Return Unused Material"), () => return_material_dialog(frm), EVT);
				frm.add_custom_button(__("Record Event Expense"), () => expense_dialog(frm), EVT);
				if ((d.services || []).some((s) => s.is_outsourced && s.supplier && !s.purchase_invoice)) {
					frm.add_custom_button(__("Vendor Invoice"), () => vendor_dialog(frm), EVT);
				}
			}
			if (["Confirmed", "In Progress", "Completed"].includes(st) && !d.sales_invoice) {
				frm.add_custom_button(__("Create Final Bill"), () =>
					frappe.call({ method: FH_ACT + "make_final_invoice", args: { booking: d.name }, freeze: true, freeze_message: __("Preparing final bill…") })
						.then((r) => frappe.set_route("Form", "Sales Invoice", r.message)));
				frm.change_custom_button_type(__("Create Final Bill"), null, st === "Completed" ? "primary" : "default");
			}
			if (["Tentative", "Confirmed"].includes(st)) {
				frm.add_custom_button(__("Reschedule"), () => reschedule_dialog(frm), BK);
				frm.add_custom_button(__("Cancel Booking"), () => cancel_dialog(frm), BK);
			}
		}
		frm.add_custom_button(__("WhatsApp Customer"), () => fibersoft_hall.open_whatsapp(d.name), SH);
		frm.add_custom_button(__("Print Contract"), () => fibersoft_hall.print("Hall Booking", d.name, "Hall Booking Contract"), SH);
		frm.add_custom_button(__("Print Function Sheet"), () => fibersoft_hall.print("Hall Booking", d.name, "Hall Function Sheet"), SH);
		frm.add_custom_button(__("Open in Planner"), () => frappe.set_route("hall-planner", { date: d.event_date }), SH);
	},
});

// ---------------------------------------------------------------------- child tables
frappe.ui.form.on("Hall Booking Menu", {
	is_extra: (frm) => calculate(frm),
	extra_rate_per_head: (frm) => calculate(frm),
	menu_items_remove: (frm) => calculate(frm),
});

frappe.ui.form.on("Hall Booking Service", {
	item(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item) return;
		frappe.call("fibersoft_hall.utils.get_service_rate", { item: row.item }).then((r) => {
			const m = r.message || {};
			frappe.model.set_value(cdt, cdn, "rate", m.rate || 0);
			if (m.last_cost) frappe.model.set_value(cdt, cdn, "cost_rate", m.last_cost);
		});
	},
	qty: (frm) => calculate(frm),
	rate: (frm) => calculate(frm),
	cost_rate: (frm) => calculate(frm),
	is_outsourced: (frm) => calculate(frm),
	services_remove: (frm) => calculate(frm),
});

frappe.ui.form.on("Hall Booking Inventory", {
	qty_issued: (frm) => calculate(frm),
	qty_returned: (frm) => calculate(frm),
	qty_damaged: (frm) => calculate(frm),
	damage_rate: (frm) => calculate(frm),
	inventory_items_remove: (frm) => calculate(frm),
	item(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.item && !row.damage_rate) {
			frappe.db.get_value("Item", row.item, "valuation_rate").then((r) =>
				frappe.model.set_value(cdt, cdn, "damage_rate", flt(r.message.valuation_rate)));
		}
	},
});

// ---------------------------------------------------------------------- calculations (mirrors server)
function calculate(frm) {
	const d = frm.doc;
	const extra = (d.menu_items || []).filter((m) => m.is_extra).reduce((a, m) => a + flt(m.extra_rate_per_head), 0);
	const perHead = flt(d.package_rate) + extra;
	const food = flt(perHead * cint(d.guests), 2);
	let services = 0;
	(d.services || []).forEach((s) => {
		s.amount = flt(flt(s.qty) * flt(s.rate), 2);
		s.cost_amount = s.is_outsourced ? flt(flt(s.qty) * flt(s.cost_rate), 2) : 0;
		services += s.amount;
	});
	let damage = 0;
	(d.inventory_items || []).forEach((r) => {
		r.qty_short = Math.max(flt(r.qty_issued) - flt(r.qty_returned) - flt(r.qty_damaged), 0);
		r.damage_amount = flt((flt(r.qty_damaged) + r.qty_short) * flt(r.damage_rate), 2);
		damage += r.damage_amount;
	});
	const gross = flt(flt(d.hall_rent) + food + services, 2);
	let disc = flt(d.discount_percent) ? flt((gross * flt(d.discount_percent)) / 100, 2) : flt(d.discount_amount);
	disc = Math.min(disc, gross);
	const net = flt(gross - disc, 2);
	const tax = frm._tax ? flt((net * flt(frm._tax.percent)) / 100 + flt(frm._tax.fixed), 2) : flt(d.tax_amount);
	const set = {
		extra_rate_per_head: extra, per_head_rate: perHead, food_amount: food, services_amount: services,
		damage_amount: damage, gross_amount: gross, net_amount: net, tax_amount: tax, grand_total: flt(net + tax, 2),
	};
	if (flt(d.discount_percent)) set.discount_amount = disc;
	frm._setting_discount = true;
	Object.keys(set).forEach((k) => (d[k] = set[k]));
	frm.refresh_fields(Object.keys(set).concat(["services", "inventory_items"]));
	frm._setting_discount = false;
}

// ---------------------------------------------------------------------- availability panel
function render_availability(frm, r) {
	const $w = frm.get_field("availability_html").$wrapper;
	const esc = fibersoft_hall.esc;
	if (r.available) {
		$w.html(`<div class="fh-avail ok">✔ ${__("{0} is available on {1} ({2})", [esc(frm.doc.hall), frappe.datetime.str_to_user(frm.doc.event_date), esc(frm.doc.shift)])}</div>`);
		return;
	}
	let html = `<div class="fh-avail bad"><b>✖ ${__("Not available")}</b><ul>`;
	(r.blackouts || []).forEach((b) => (html += `<li>${__("{0} closed {1} – {2}: {3}", [esc(b.hall), frappe.datetime.str_to_user(b.from_date), frappe.datetime.str_to_user(b.to_date), esc(b.reason || "")])}</li>`));
	(r.conflicts || []).forEach((c) => (html += `<li><a href="/app/hall-booking/${c.name}">${esc(c.label)}</a></li>`));
	html += "</ul>";
	const alt = r.alternatives || {};
	if ((alt.halls || []).length) {
		html += `<div class="fh-alt-title">${__("Other halls free for this slot")}</div><div class="fh-chips">` +
			alt.halls.map((h) => `<span class="fh-chip" data-set="hall" data-val="${esc(h.hall)}">${esc(h.hall)} · ${h.seating_capacity} ${__("seats")}</span>`).join("") + "</div>";
	}
	if ((alt.shifts || []).length) {
		html += `<div class="fh-alt-title">${__("Other shifts free in this hall")}</div><div class="fh-chips">` +
			alt.shifts.map((s) => `<span class="fh-chip" data-set="shift" data-val="${esc(s.shift)}">${esc(s.shift)} (${s.from_time.slice(0, 5)}–${s.to_time.slice(0, 5)})</span>`).join("") + "</div>";
	}
	if ((alt.dates || []).length) {
		html += `<div class="fh-alt-title">${__("Nearest free dates")}</div><div class="fh-chips">` +
			alt.dates.map((x) => `<span class="fh-chip" data-set="event_date" data-val="${x.date}">${frappe.datetime.str_to_user(x.date)} · ${__(x.weekday)}</span>`).join("") + "</div>";
	}
	html += "</div>";
	$w.html(html);
	$w.find(".fh-chip[data-set]").on("click", function () {
		if (frm.doc.docstatus !== 0) {
			frappe.msgprint(__("Use Booking → Reschedule to move a confirmed booking."));
			return;
		}
		frm.set_value($(this).data("set"), $(this).data("val"));
	});
}

// ---------------------------------------------------------------------- dialogs
function after(frm, msg) {
	frappe.show_alert({ message: msg, indicator: "green" });
	frm.reload_doc();
}

function receive_payment_dialog(frm) {
	const d = frm.doc;
	const next = (d.payment_schedule || []).find((r) => r.status !== "Paid");
	let suggested = next ? flt(next.amount) - flt(next.paid_amount) : flt(d.outstanding_amount);
	if (d.docstatus === 0) {
		const needed = flt(d.advance_required) - (flt(d.paid_amount) - flt(d.refunded_amount));
		if (needed > 0) suggested = needed;
	}
	const dlg = new frappe.ui.Dialog({
		title: __("Receive Payment — {0}", [d.customer_name]),
		fields: [
			{ fieldtype: "HTML", options: `<div class="text-muted small">${__("Balance due")}: <b>${fibersoft_hall.fmt(d.outstanding_amount)}</b>${d.docstatus === 0 ? " · " + __("Advance needed to confirm") + ": <b>" + fibersoft_hall.fmt(d.advance_required) + "</b>" : ""}</div>` },
			{ fieldname: "amount", fieldtype: "Currency", label: __("Amount"), reqd: 1, default: Math.max(suggested, 0) },
			{ fieldname: "mode_of_payment", fieldtype: "Link", options: "Mode of Payment", label: __("Mode of Payment"), reqd: 1, default: frappe.boot.fh_default_mop || "Cash" },
			{ fieldtype: "Column Break" },
			{ fieldname: "posting_date", fieldtype: "Date", label: __("Date"), default: frappe.datetime.get_today(), reqd: 1 },
			{ fieldname: "reference_no", fieldtype: "Data", label: __("Receipt / Cheque / Transaction No") },
			{ fieldtype: "Section Break" },
			{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks") },
			{ fieldname: "print_receipt", fieldtype: "Check", label: __("Print receipt after saving"), default: 1 },
		],
		primary_action_label: __("Receive"),
		primary_action(v) {
			frappe.call({
				method: FH_ACT + "receive_payment", freeze: true,
				args: { booking: d.name, amount: v.amount, mode_of_payment: v.mode_of_payment, reference_no: v.reference_no, posting_date: v.posting_date, remarks: v.remarks },
			}).then((r) => {
				dlg.hide();
				if (v.print_receipt) fibersoft_hall.print("Payment Entry", r.message, "Hall Payment Receipt");
				after(frm, __("Payment {0} received", [r.message]));
			});
		},
	});
	dlg.show();
}

function deposit_dialog(frm) {
	const d = frm.doc;
	frappe.prompt([
		{ fieldname: "amount", fieldtype: "Currency", label: __("Deposit Amount"), reqd: 1, default: flt(d.security_deposit) - flt(d.deposit_received) },
		{ fieldname: "mode_of_payment", fieldtype: "Link", options: "Mode of Payment", label: __("Mode of Payment"), reqd: 1, default: "Cash" },
		{ fieldname: "reference_no", fieldtype: "Data", label: __("Reference No") },
	], (v) => frappe.call({ method: FH_ACT + "receive_deposit", args: { booking: d.name, ...v }, freeze: true })
		.then(() => after(frm, __("Security deposit received"))), __("Receive Security Deposit"), __("Receive"));
}

function settle_dialog(frm) {
	const d = frm.doc;
	const held = flt(d.deposit_received) - flt(d.deposit_refunded) - flt(d.deposit_deducted);
	const dlg = new frappe.ui.Dialog({
		title: __("Settle Security Deposit"),
		fields: [
			{ fieldtype: "HTML", options: `<div class="text-muted small">${__("Deposit held")}: <b>${fibersoft_hall.fmt(held)}</b> · ${__("Damage charges on booking")}: <b>${fibersoft_hall.fmt(d.damage_amount)}</b></div>` },
			{ fieldname: "deduction", fieldtype: "Currency", label: __("Deduct for Damages"), default: Math.min(flt(d.damage_amount), held),
				onchange: () => dlg.set_value("refund", held - flt(dlg.get_value("deduction"))) },
			{ fieldname: "refund", fieldtype: "Currency", label: __("Refund to Customer"), read_only: 1, default: held - Math.min(flt(d.damage_amount), held) },
			{ fieldname: "mode_of_payment", fieldtype: "Link", options: "Mode of Payment", label: __("Refund Mode"), default: "Cash" },
		],
		primary_action_label: __("Settle"),
		primary_action(v) {
			frappe.call({ method: FH_ACT + "settle_deposit", args: { booking: d.name, deduction: v.deduction, mode_of_payment: v.mode_of_payment }, freeze: true })
				.then(() => { dlg.hide(); after(frm, __("Deposit settled")); });
		},
	});
	dlg.show();
}

function refund_excess_dialog(frm) {
	frappe.prompt([
		{ fieldname: "amount", fieldtype: "Currency", label: __("Refund Amount"), reqd: 1, default: -flt(frm.doc.outstanding_amount) },
		{ fieldname: "mode_of_payment", fieldtype: "Link", options: "Mode of Payment", label: __("Mode"), reqd: 1, default: "Cash" },
	], (v) => frappe.call({ method: FH_ACT + "refund_excess", args: { booking: frm.doc.name, ...v }, freeze: true })
		.then(() => after(frm, __("Refund paid"))), __("Refund Excess Payment"), __("Refund"));
}

function extend_hold_dialog(frm) {
	frappe.prompt({ fieldname: "hold_until", fieldtype: "Date", label: __("Hold Until"), reqd: 1, default: frappe.datetime.add_days(frappe.datetime.get_today(), 3) },
		(v) => frappe.call({ method: FH_ACT + "extend_hold", args: { booking: frm.doc.name, hold_until: v.hold_until } })
			.then(() => after(frm, __("Hold extended"))), __("Extend Tentative Hold"), __("Extend"));
}

function reschedule_dialog(frm) {
	const d = frm.doc;
	const dlg = new frappe.ui.Dialog({
		title: __("Reschedule {0}", [d.name]),
		fields: [
			{ fieldname: "event_date", fieldtype: "Date", label: __("New Date"), reqd: 1, default: d.event_date, onchange: () => check() },
			{ fieldname: "shift", fieldtype: "Link", options: "Hall Shift", label: __("Shift"), reqd: 1, default: d.shift, onchange: () => check() },
			{ fieldname: "hall", fieldtype: "Link", options: "Hall", label: __("Hall"), reqd: 1, default: d.hall, onchange: () => check(),
				get_query: () => ({ filters: { is_active: 1 } }) },
			{ fieldname: "status", fieldtype: "HTML" },
			{ fieldname: "reprice", fieldtype: "Check", label: __("Re-price hall rent for the new date/shift") },
			{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason") },
		],
		primary_action_label: __("Reschedule"),
		primary_action(v) {
			frappe.call({ method: FH_ACT + "reschedule_booking", args: { booking: d.name, ...v }, freeze: true })
				.then((r) => { dlg.hide(); after(frm, __("Moved to {0}", [r.message])); });
		},
	});
	function check() {
		const v = dlg.get_values(true);
		if (!(v.event_date && v.shift && v.hall)) return;
		frappe.call("fibersoft_hall.utils.check_availability", { hall: v.hall, event_date: v.event_date, shift: v.shift, exclude: d.name, with_alternatives: 0 })
			.then((r) => dlg.fields_dict.status.$wrapper.html(r.message.available
				? `<div class="fh-avail ok">✔ ${__("Available")}</div>`
				: `<div class="fh-avail bad">✖ ${(r.message.conflicts || []).map((c) => fibersoft_hall.esc(c.label)).join("<br>") || __("Hall closed")}</div>`));
	}
	dlg.show();
	check();
}

function cancel_dialog(frm) {
	const d = frm.doc;
	frappe.call(FH_ACT + "get_cancellation_preview", { booking: d.name }).then((r) => {
		const p = r.message;
		const isMgr = frm.doc.__onload && frm.doc.__onload.is_manager;
		const dlg = new frappe.ui.Dialog({
			title: __("Cancel Booking {0}", [d.name]),
			fields: [
				{ fieldtype: "HTML", options: `<div class="fh-avail bad">
					${__("Cancelling {0} day(s) before the event.", [p.days_before_event])}<br>
					${__("Paid")}: <b>${fibersoft_hall.fmt(p.net_paid)}</b> · ${__("Policy refund")}: <b>${flt(p.refund_percent)}% = ${fibersoft_hall.fmt(p.refund_amount)}</b><br>
					${__("Cancellation charges kept")}: <b>${fibersoft_hall.fmt(p.cancellation_charges)}</b>
					${p.deposit_held > 0 ? "<br>" + __("Security deposit {0} will be returned in full.", [fibersoft_hall.fmt(p.deposit_held)]) : ""}</div>` },
				{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
				{ fieldname: "refund_amount", fieldtype: "Currency", label: __("Refund Amount"), default: p.refund_amount, read_only: isMgr ? 0 : 1,
					description: isMgr ? __("Managers may override the policy amount") : "" },
				{ fieldname: "mode_of_payment", fieldtype: "Link", options: "Mode of Payment", label: __("Refund Mode"), default: "Cash", depends_on: `eval:${p.net_paid > 0 || p.deposit_held > 0}` },
			],
			primary_action_label: __("Cancel Booking"),
			primary_action(v) {
				frappe.confirm(__("Cancel this booking and post the refund? This cannot be undone."), () =>
					frappe.call({ method: FH_ACT + "cancel_booking", args: { booking: d.name, ...v }, freeze: true })
						.then(() => { dlg.hide(); after(frm, __("Booking cancelled")); }));
			},
		});
		dlg.get_primary_btn().removeClass("btn-primary").addClass("btn-danger");
		dlg.show();
	});
}

function complete_dialog(frm) {
	const d = frm.doc;
	frappe.prompt([
		{ fieldname: "actual_guests", fieldtype: "Int", label: __("Actual Guests Served"), reqd: 1, default: d.actual_guests || d.guests,
			description: __("Booked: {0}. The final bill uses the higher of booked and actual guests when minimum guarantee is on.", [d.guests]) },
		{ fieldname: "feedback_rating", fieldtype: "Rating", label: __("Customer Rating") },
		{ fieldname: "feedback", fieldtype: "Small Text", label: __("Customer Feedback") },
	], (v) => frappe.call({ method: FH_ACT + "complete_event", args: { booking: d.name, ...v } })
		.then(() => after(frm, __("Event completed — create the final bill next"))), __("Complete Event"), __("Complete"));
}

function return_material_dialog(frm) {
	frappe.call(FH_ACT + "get_kitchen_reconciliation", { booking: frm.doc.name }).then((r) => {
		const rows = (r.message.rows || []).filter((x) => x.issued - x.returned > 0);
		if (!rows.length) {
			frappe.msgprint(__("Nothing has been issued to this event yet."));
			return;
		}
		const dlg = new frappe.ui.Dialog({
			title: __("Return Unused Kitchen Material"),
			size: "large",
			fields: [{
				fieldname: "items", fieldtype: "Table", label: __("Items"), cannot_add_rows: true, in_place_edit: true,
				data: rows.map((x) => ({ item_code: x.item_code, item_name: x.item_name, net_issued: x.issued - x.returned, qty: 0 })),
				fields: [
					{ fieldname: "item_code", fieldtype: "Link", options: "Item", label: __("Item"), read_only: 1, in_list_view: 1 },
					{ fieldname: "item_name", fieldtype: "Data", label: __("Name"), read_only: 1, in_list_view: 1 },
					{ fieldname: "net_issued", fieldtype: "Float", label: __("Net Issued"), read_only: 1, in_list_view: 1 },
					{ fieldname: "qty", fieldtype: "Float", label: __("Return Qty"), in_list_view: 1 },
				],
			}],
			primary_action_label: __("Return to Kitchen Store"),
			primary_action(v) {
				const items = (v.items || []).filter((x) => flt(x.qty) > 0).map((x) => ({ item_code: x.item_code, qty: x.qty }));
				frappe.call({ method: FH_ACT + "make_material_return", args: { booking: frm.doc.name, items }, freeze: true })
					.then((res) => { dlg.hide(); after(frm, __("Returned via {0}", [res.message])); });
			},
		});
		dlg.show();
	});
}

function expense_dialog(frm) {
	frappe.prompt([
		{ fieldname: "expense_account", fieldtype: "Link", options: "Account", label: __("Expense Account"), reqd: 1,
			default: frappe.boot.fh_expense_account,
			get_query: () => ({ filters: { company: frm.doc.company, root_type: "Expense", is_group: 0 } }) },
		{ fieldname: "amount", fieldtype: "Currency", label: __("Amount"), reqd: 1 },
		{ fieldname: "mode_of_payment", fieldtype: "Link", options: "Mode of Payment", label: __("Paid By"), reqd: 1, default: "Cash" },
		{ fieldname: "remarks", fieldtype: "Small Text", label: __("Details"), reqd: 1, description: __("e.g. Extra waiters, generator diesel, cleaning") },
	], (v) => frappe.call({ method: FH_ACT + "record_expense", args: { booking: frm.doc.name, ...v }, freeze: true })
		.then(() => after(frm, __("Expense recorded"))), __("Record Event Expense"), __("Save"));
}

function vendor_dialog(frm) {
	const rows = (frm.doc.services || []).filter((s) => s.is_outsourced && s.supplier && !s.purchase_invoice);
	frappe.prompt({
		fieldname: "row", fieldtype: "Select", label: __("Service"), reqd: 1,
		options: rows.map((s) => ({ value: s.name, label: `${s.item_name || s.item} — ${s.supplier} (${fibersoft_hall.fmt(s.cost_amount)})` })),
	}, (v) => frappe.call(FH_ACT + "make_vendor_invoice", { booking: frm.doc.name, row_name: v.row })
		.then((r) => frappe.set_route("Form", "Purchase Invoice", r.message)), __("Create Vendor Purchase Invoice"), __("Create"));
}
