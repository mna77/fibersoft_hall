// Hall Planner — visual availability grid: halls × shifts × days.
// Click a free cell to book, click a booking to act on it, drag a booking to reschedule.

frappe.pages["hall-planner"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Hall Planner"), single_column: true });
	wrapper.planner = new HallPlanner(page, wrapper);
};

frappe.pages["hall-planner"].on_page_show = function (wrapper) {
	const opts = frappe.route_options || {};
	if (wrapper.planner && opts.date) {
		wrapper.planner.anchor = frappe.datetime.str_to_obj(opts.date);
		frappe.route_options = null;
	}
	wrapper.planner && wrapper.planner.load();
};

class HallPlanner {
	constructor(page, wrapper) {
		this.page = page;
		this.wrapper = wrapper;
		this.anchor = new Date();
		this.range = "Month";
		this.view = "Grid";
		this.hall = "";
		this.show_inactive = 0;
		this.make();
	}

	make() {
		const esc = fibersoft_hall.esc;
		this.page.set_primary_action(__("New Booking"), () => frappe.new_doc("Hall Booking"), "add");
		this.page.add_menu_item(__("Dashboard"), () => frappe.set_route("hall-dashboard"));
		this.page.add_menu_item(__("Booking List"), () => frappe.set_route("List", "Hall Booking"));
		this.$body = $(`<div class="fh-page">
			<div class="fh-toolbar">
				<button class="fh-btn" data-nav="-1">‹</button>
				<button class="fh-btn" data-nav="0">${__("Today")}</button>
				<button class="fh-btn" data-nav="1">›</button>
				<b class="fh-title" style="font-size:15px;margin:0 6px"></b>
				<div class="fh-seg fh-range">
					<button data-range="Week">${__("Week")}</button><button data-range="2 Weeks">${__("2 Weeks")}</button><button data-range="Month">${__("Month")}</button>
				</div>
				<div class="fh-seg fh-view"><button data-view="Grid">${__("Grid")}</button><button data-view="Agenda">${__("Agenda")}</button></div>
				<select class="fh-hall"><option value="">${__("All Halls")}</option></select>
				<label style="font-size:12px;margin:0;display:flex;gap:4px;align-items:center"><input type="checkbox" class="fh-inactive"> ${__("Show cancelled")}</label>
				<span class="fh-spacer"></span>
				<button class="fh-btn fh-find">🔍 ${__("Find Free Slot")}</button>
				<button class="fh-btn fh-print">🖨 ${__("Print")}</button>
			</div>
			<div class="fh-legend" style="margin:-4px 2px 10px"></div>
			<div class="fh-planner-body"></div>
		</div>`).appendTo(this.page.main);

		const legend = Object.entries(fibersoft_hall.STATUS_COLORS).filter(([k]) => !["Cancelled", "Expired"].includes(k))
			.map(([k, c]) => `<span><i style="background:${c.dot}"></i>${__(k)}</span>`).join("");
		this.$body.find(".fh-legend").html(legend + `<span><i style="background:#fff7ed;border:1px solid #fdba74"></i>${__("Peak day")}</span>
			<span><i style="background:repeating-linear-gradient(45deg,#e5e7eb,#e5e7eb 2px,#fff 2px,#fff 4px)"></i>${__("Closed")}</span>
			<span style="margin-left:auto">${__("Tip: drag a booking to another free cell to reschedule it.")}</span>`);

		frappe.db.get_list("Hall", { filters: { is_active: 1 }, fields: ["name"], limit: 200, order_by: "seating_capacity desc" }).then((rows) => {
			const $s = this.$body.find(".fh-hall");
			rows.forEach((r) => $s.append(`<option value="${esc(r.name)}">${esc(r.name)}</option>`));
		});

		this.$body.on("click", "[data-nav]", (e) => this.navigate(cint($(e.currentTarget).data("nav"))));
		this.$body.on("click", "[data-range]", (e) => { this.range = $(e.currentTarget).data("range"); this.load(); });
		this.$body.on("click", "[data-view]", (e) => { this.view = $(e.currentTarget).data("view"); this.render(); });
		this.$body.on("change", ".fh-hall", (e) => { this.hall = $(e.currentTarget).val(); this.load(); });
		this.$body.on("change", ".fh-inactive", (e) => { this.show_inactive = e.currentTarget.checked ? 1 : 0; this.load(); });
		this.$body.on("click", ".fh-find", () => this.find_slot());
		this.$body.on("click", ".fh-print", () => window.print());
	}

	period() {
		const a = new Date(this.anchor.getFullYear(), this.anchor.getMonth(), this.anchor.getDate());
		let from, to;
		if (this.range === "Month") {
			from = new Date(a.getFullYear(), a.getMonth(), 1);
			to = new Date(a.getFullYear(), a.getMonth() + 1, 0);
		} else {
			const days = this.range === "Week" ? 7 : 14;
			from = new Date(a);
			from.setDate(a.getDate() - ((a.getDay() + 6) % 7)); // Monday
			to = new Date(from);
			to.setDate(from.getDate() + days - 1);
		}
		return [frappe.datetime.obj_to_str(from), frappe.datetime.obj_to_str(to)];
	}

	navigate(step) {
		if (step === 0) this.anchor = new Date();
		else if (this.range === "Month") this.anchor = new Date(this.anchor.getFullYear(), this.anchor.getMonth() + step, 1);
		else this.anchor.setDate(this.anchor.getDate() + step * (this.range === "Week" ? 7 : 14));
		this.load();
	}

	load() {
		const [from, to] = this.period();
		this.$body.find("[data-range]").removeClass("active").filter(`[data-range="${this.range}"]`).addClass("active");
		const title = this.range === "Month"
			? this.anchor.toLocaleString(undefined, { month: "long", year: "numeric" })
			: `${frappe.datetime.str_to_user(from)} – ${frappe.datetime.str_to_user(to)}`;
		this.$body.find(".fh-title").text(title);
		frappe.call("fibersoft_hall.planner.get_planner_data", { from_date: from, to_date: to, hall: this.hall, include_inactive: this.show_inactive })
			.then((r) => { this.data = r.message; this.render(); });
	}

	render() {
		this.$body.find("[data-view]").removeClass("active").filter(`[data-view="${this.view}"]`).addClass("active");
		if (!this.data) return;
		if (!this.data.halls.length) {
			this.$body.find(".fh-planner-body").html(`<div class="fh-empty">${__("No active halls. Create a Hall first.")}
				<br><button class="fh-btn primary" style="margin-top:8px" onclick="frappe.new_doc('Hall')">${__("New Hall")}</button></div>`);
			return;
		}
		this.view === "Agenda" ? this.render_agenda() : this.render_grid();
	}

	// ------------------------------------------------------------------ grid
	related(hall) {
		const comps = this.data.components;
		const base = new Set([hall, ...(comps[hall] || [])]);
		Object.entries(comps).forEach(([parent, kids]) => { if (kids.some((k) => base.has(k))) base.add(parent); });
		return base;
	}

	overlaps(b, shift) {
		const mins = (t) => { const [h, m] = String(t).split(":"); return cint(h) * 60 + cint(m); };
		let s1 = mins(b.from_time), e1 = mins(b.to_time), s2 = mins(shift.from_time), e2 = mins(shift.to_time);
		if (e1 <= s1) e1 += 1440;
		if (e2 <= s2) e2 += 1440;
		return s1 < e2 && e1 > s2;
	}

	render_grid() {
		const D = this.data, esc = fibersoft_hall.esc;
		const today = D.today;
		const byDate = {};
		D.bookings.forEach((b) => (byDate[b.event_date] = byDate[b.event_date] || []).push(b));
		let head = `<tr><th class="rowhead">${__("Hall / Shift")}</th>`;
		D.days.forEach((d) => {
			const n = (byDate[d.date] || []).filter((b) => !["Cancelled", "Expired"].includes(b.booking_status)).length;
			head += `<th class="${d.date === today ? "today" : d.peak ? "peak" : ""}" title="${d.date}">
				<div>${__(d.weekday)}</div><div style="font-size:14px;color:#111">${d.day}</div><div style="font-size:10px">${n ? n + " " + __("events") : ""}</div></th>`;
		});
		head += "</tr>";
		let body = "";
		D.halls.forEach((h) => {
			const rel = this.related(h.name);
			D.shifts.forEach((s, si) => {
				const label = si === 0
					? `<div class="hallhead">${esc(h.name)}</div><div class="shifthead">${esc(s.name)} · ${h.seating_capacity || ""} ${__("seats")}${h.is_combined ? " · " + __("Combined") : ""}</div>`
					: `<div class="shifthead" style="padding-left:2px">${esc(s.name)} <span style="opacity:.7">${String(s.from_time).slice(0, 5)}–${String(s.to_time).slice(0, 5)}</span></div>`;
				body += `<tr><td class="rowhead" style="border-left:4px solid ${h.color || "#8B5CF6"};${si === D.shifts.length - 1 ? "border-bottom:2px solid #e5e7eb" : ""}">${label}</td>`;
				D.days.forEach((d) => {
					const past = d.date < today;
					const closed = D.blackouts.find((x) => rel.has(x.hall) && x.from_date <= d.date && x.to_date >= d.date);
					const list = (byDate[d.date] || []);
					const own = list.filter((b) => b.hall === h.name && b.shift === s.name);
					const blocking = list.filter((b) => !own.includes(b) && rel.has(b.hall) && !["Cancelled", "Expired"].includes(b.booking_status) && this.overlaps(b, s));
					let inner = "";
					own.forEach((b) => {
						const c = fibersoft_hall.STATUS_COLORS[b.booking_status] || {};
						const drag = ["Tentative", "Confirmed"].includes(b.booking_status) ? 'draggable="true"' : "";
						inner += `<div class="fh-bk" ${drag} data-bk="${esc(b.name)}" style="background:${c.bg};color:${c.fg};border-color:${b.event_color || c.dot}"
							title="${esc(b.customer_name)} · ${esc(b.event_type || "")} · ${b.guests} ${__("guests")} · ${__(b.booking_status)}">
							<b>${esc(b.function_title || b.customer_name)}</b><small>${b.guests} · ${esc(b.event_type || "")}</small></div>`;
					});
					if (!own.length && blocking.length) {
						const b = blocking[0];
						inner = `<div class="fh-bk blocked" data-bk="${esc(b.name)}" style="background:#f8fafc;color:#64748b;border-color:#cbd5e1"
							title="${__("Blocked by {0} in {1} ({2})", [b.name, b.hall, b.shift])}"><b>${esc(b.hall === h.name ? b.shift : b.hall)}</b><small>${__("blocked")}</small></div>`;
					}
					if (!inner && !past && !closed) inner = `<div class="fh-free">+</div>`;
					const cls = ["cell", past ? "past" : "", closed ? "closed" : ""].join(" ");
					body += `<td class="${cls}" data-hall="${esc(h.name)}" data-shift="${esc(s.name)}" data-date="${d.date}"
						data-free="${!own.length && !blocking.length && !past && !closed ? 1 : 0}" title="${closed ? esc(closed.reason || __("Closed")) : esc(s.name)}">${inner}</td>`;
				});
				body += "</tr>";
			});
		});
		const shiftLegend = D.shifts.map((s) => `${esc(s.name)} ${String(s.from_time).slice(0, 5)}–${String(s.to_time).slice(0, 5)}`).join(" · ");
		this.$body.find(".fh-planner-body").html(`<div class="text-muted small" style="margin:0 2px 6px">${__("Rows per hall")}: ${shiftLegend}</div>
			<div class="fh-planner-wrap"><table class="fh-planner"><thead>${head}</thead><tbody>${body}</tbody></table></div>`);
		this.bind_grid();
		const $t = this.$body.find("th.today");
		if ($t.length) {
			const wrap = this.$body.find(".fh-planner-wrap")[0];
			wrap.scrollLeft = Math.max(0, $t[0].offsetLeft - 200);
		}
	}

	bind_grid() {
		const me = this;
		const $b = this.$body.find(".fh-planner");
		$b.on("click", "td.cell", function (e) {
			const $bk = $(e.target).closest("[data-bk]");
			if ($bk.length) return me.show_booking($bk.data("bk"));
			if ($(this).data("free") == 1) {
				frappe.new_doc("Hall Booking", { hall: $(this).data("hall"), shift: $(this).data("shift"), event_date: $(this).data("date") });
			}
		});
		$b.on("dragstart", "[data-bk][draggable]", function (e) {
			e.originalEvent.dataTransfer.setData("text/plain", $(this).data("bk"));
		});
		$b.on("dragover", "td.cell[data-free='1']", (e) => { e.preventDefault(); $(e.currentTarget).css("background", "#ede9fe"); });
		$b.on("dragleave", "td.cell", (e) => $(e.currentTarget).css("background", ""));
		$b.on("drop", "td.cell[data-free='1']", function (e) {
			e.preventDefault();
			$(this).css("background", "");
			const name = e.originalEvent.dataTransfer.getData("text/plain");
			const b = me.data.bookings.find((x) => x.name === name);
			if (!b) return;
			const to = { hall: $(this).data("hall"), shift: $(this).data("shift"), date: $(this).data("date") };
			frappe.confirm(__("Move {0} ({1}) to {2} · {3} · {4}?", [name, fibersoft_hall.esc(b.customer_name), to.hall, to.shift, frappe.datetime.str_to_user(to.date)]), () => {
				frappe.call({
					method: "fibersoft_hall.booking_actions.reschedule_booking", freeze: true,
					args: { booking: name, event_date: to.date, shift: to.shift, hall: to.hall, reason: __("Moved on planner") },
				}).then(() => { frappe.show_alert({ message: __("Booking moved"), indicator: "green" }); me.load(); });
			});
		});
	}

	show_booking(name) {
		const b = this.data.bookings.find((x) => x.name === name);
		if (!b) return frappe.set_route("Form", "Hall Booking", name);
		const esc = fibersoft_hall.esc;
		const paid = flt(b.paid_amount) - flt(b.refunded_amount);
		const d = new frappe.ui.Dialog({
			title: `${b.name} · ${b.customer_name}`,
			fields: [{ fieldtype: "HTML", options: `
				<div style="display:flex;gap:8px;align-items:center;margin-bottom:8px">${fibersoft_hall.pill(b.booking_status)} <span class="text-muted">${esc(b.payment_status || "")}</span></div>
				<table class="fh-table">
					<tr><td>${__("Function")}</td><td><b>${esc(b.function_title || b.event_type || "")}</b></td></tr>
					<tr><td>${__("Hall / Shift")}</td><td>${esc(b.hall)} · ${esc(b.shift)} (${b.from_time}–${b.to_time})</td></tr>
					<tr><td>${__("Date")}</td><td>${frappe.datetime.str_to_user(b.event_date)}</td></tr>
					<tr><td>${__("Guests")}</td><td>${b.guests}</td></tr>
					<tr><td>${__("Mobile")}</td><td><a href="tel:${esc(b.mobile_no)}">${esc(b.mobile_no || "")}</a></td></tr>
					<tr><td>${__("Total / Paid")}</td><td>${fibersoft_hall.fmt(b.grand_total)} / ${fibersoft_hall.fmt(paid)}</td></tr>
					<tr><td>${__("Balance")}</td><td><b style="color:${flt(b.outstanding_amount) > 0 ? "#dc2626" : "#059669"}">${fibersoft_hall.fmt(b.outstanding_amount)}</b></td></tr>
					${b.hold_until && b.docstatus === 0 ? `<tr><td>${__("Hold until")}</td><td>${frappe.datetime.str_to_user(b.hold_until)}</td></tr>` : ""}
				</table>` }],
			primary_action_label: __("Open Booking"),
			primary_action: () => { d.hide(); frappe.set_route("Form", "Hall Booking", name); },
			secondary_action_label: __("WhatsApp"),
			secondary_action: () => fibersoft_hall.open_whatsapp(name),
		});
		d.show();
	}

	// ------------------------------------------------------------------ agenda
	render_agenda() {
		const D = this.data, esc = fibersoft_hall.esc;
		const groups = {};
		D.bookings.forEach((b) => (groups[b.event_date] = groups[b.event_date] || []).push(b));
		const days = D.days.filter((d) => groups[d.date]);
		if (!days.length) {
			this.$body.find(".fh-planner-body").html(`<div class="fh-empty">${__("No bookings in this period")}</div>`);
			return;
		}
		const html = days.map((d) => `<div class="fh-agenda-day"><h5>${__(d.weekday)} ${frappe.datetime.str_to_user(d.date)}
			${d.peak ? `<span class="fh-pill" style="background:#fff7ed;color:#9a3412;margin-left:6px">${__("Peak")}</span>` : ""}</h5>
			${groups[d.date].map((b) => `<div class="fh-agenda-item" data-bk="${esc(b.name)}">
				<div style="width:96px;color:#6b7280">${b.from_time}–${b.to_time}</div>
				<div style="flex:1"><b>${esc(b.function_title || b.customer_name)}</b>
					<div class="text-muted small">${esc(b.hall)} · ${esc(b.event_type || "")} · ${b.guests} ${__("guests")} · ${esc(b.mobile_no || "")}</div></div>
				<div style="text-align:right">${fibersoft_hall.pill(b.booking_status)}
					<div class="small" style="color:${flt(b.outstanding_amount) > 0 ? "#dc2626" : "#059669"}">${__("Bal")} ${fibersoft_hall.fmt(b.outstanding_amount)}</div></div>
			</div>`).join("")}</div>`).join("");
		this.$body.find(".fh-planner-body").html(html);
		this.$body.find(".fh-agenda-item").on("click", (e) => this.show_booking($(e.currentTarget).data("bk")));
	}

	// ------------------------------------------------------------------ free slot finder
	find_slot() {
		const d = new frappe.ui.Dialog({
			title: __("Find a Free Slot"),
			size: "large",
			fields: [
				{ fieldname: "event_date", fieldtype: "Date", label: __("Date"), reqd: 1, default: frappe.datetime.get_today(), onchange: () => search() },
				{ fieldtype: "Column Break" },
				{ fieldname: "guests", fieldtype: "Int", label: __("Guests"), onchange: () => search() },
				{ fieldtype: "Section Break" },
				{ fieldname: "results", fieldtype: "HTML" },
			],
		});
		const search = () => {
			const v = d.get_values(true);
			if (!v.event_date) return;
			frappe.call("fibersoft_hall.utils.find_free_slots", { event_date: v.event_date, guests: v.guests || 0 }).then((r) => {
				const rows = r.message || [];
				const esc = fibersoft_hall.esc;
				d.fields_dict.results.$wrapper.html(rows.length
					? `<table class="fh-table"><thead><tr><th>${__("Hall")}</th><th>${__("Shift")}</th><th class="num">${__("Seats")}</th><th class="num">${__("Rent")}</th><th>${__("Basis")}</th><th></th></tr></thead><tbody>
						${rows.map((x) => `<tr><td><b>${esc(x.hall)}</b></td><td>${esc(x.shift)}</td><td class="num">${x.seating_capacity}</td>
						<td class="num">${fibersoft_hall.fmt(x.rent)}</td><td class="small text-muted">${esc(x.basis)}</td>
						<td><button class="btn btn-xs btn-primary" data-h="${esc(x.hall)}" data-s="${esc(x.shift)}">${__("Book")}</button></td></tr>`).join("")}</tbody></table>`
					: `<div class="fh-empty">${__("No free hall for this date and guest count")}</div>`);
				d.fields_dict.results.$wrapper.find("button[data-h]").on("click", function () {
					d.hide();
					frappe.new_doc("Hall Booking", { hall: $(this).data("h"), shift: $(this).data("s"), event_date: v.event_date, guests: v.guests || 0 });
				});
			});
		};
		d.show();
		search();
	}
}
