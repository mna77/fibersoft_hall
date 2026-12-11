// Hall Dashboard — live KPIs, trends and action lists. All figures come from bookings, payments and the ledger.

frappe.pages["hall-dashboard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Hall Dashboard"), single_column: true });
	wrapper.dash = new HallDashboard(page);
};
frappe.pages["hall-dashboard"].on_page_show = (wrapper) => wrapper.dash && wrapper.dash.refresh();

const FH_PALETTE = ["#8B5CF6", "#EC4899", "#F59E0B", "#14B8A6", "#64748B", "#3B82F6", "#10B981", "#EF4444", "#A855F7", "#F97316"];

class HallDashboard {
	constructor(page) {
		this.page = page;
		this.period = "This Month";
		this.hall = "";
		this.charts = {};
		this.modes = { trend: "bar", trendMetric: "value", events: "donut", halls: "value", shifts: "pie", sources: "bar" };
		this.make();
	}

	make() {
		const esc = fibersoft_hall.esc;
		this.page.set_primary_action(__("New Booking"), () => frappe.new_doc("Hall Booking"), "add");
		this.page.set_secondary_action(__("Planner"), () => frappe.set_route("hall-planner"));
		this.$el = $(`<div class="fh-page">
			<div class="fh-toolbar">
				<select class="fh-period">${["This Month", "Last Month", "This Quarter", "This Year", "Next 3 Months", "Custom"].map((p) => `<option>${__(p)}</option>`).join("")}</select>
				<input type="date" class="fh-from" style="display:none"><input type="date" class="fh-to" style="display:none">
				<select class="fh-hall"><option value="">${__("All Halls")}</option></select>
				<span class="fh-range text-muted small"></span>
				<span class="fh-spacer"></span>
				<button class="fh-btn fh-refresh">⟳ ${__("Refresh")}</button>
				<button class="fh-btn fh-print">🖨 ${__("Print")}</button>
			</div>
			<div class="fh-kpis"></div>
			<div class="fh-grid">
				<div class="fh-card fh-span-8"><div class="fh-card-head"><h4>${__("12-Month Trend")}</h4>
					<div class="fh-seg" data-mode="trendMetric"><button data-v="value">${__("Value")}</button><button data-v="bookings">${__("Bookings")}</button><button data-v="guests">${__("Guests")}</button></div>
					<div class="fh-seg" data-mode="trend"><button data-v="bar">${__("Bar")}</button><button data-v="line">${__("Line")}</button></div></div>
					<div class="fh-chart" data-chart="trend"></div></div>
				<div class="fh-card fh-span-4"><div class="fh-card-head"><h4>${__("Event Types")}</h4>
					<div class="fh-seg" data-mode="events"><button data-v="donut">${__("Donut")}</button><button data-v="pie">${__("Pie")}</button><button data-v="bar">${__("Bar")}</button></div></div>
					<div class="fh-chart" data-chart="events"></div></div>
				<div class="fh-card fh-span-6"><div class="fh-card-head"><h4>${__("Hall Performance")}</h4>
					<div class="fh-seg" data-mode="halls"><button data-v="value">${__("Value")}</button><button data-v="bookings">${__("Bookings")}</button><button data-v="occupancy">${__("Occupancy %")}</button></div></div>
					<div class="fh-chart" data-chart="halls"></div></div>
				<div class="fh-card fh-span-3"><div class="fh-card-head"><h4>${__("Shifts")}</h4>
					<div class="fh-seg" data-mode="shifts"><button data-v="pie">${__("Pie")}</button><button data-v="bar">${__("Bar")}</button></div></div>
					<div class="fh-chart" data-chart="shifts"></div></div>
				<div class="fh-card fh-span-3"><div class="fh-card-head"><h4>${__("Inquiry Sources")}</h4>
					<div class="fh-seg" data-mode="sources"><button data-v="bar">${__("Bar")}</button><button data-v="pie">${__("Pie")}</button></div></div>
					<div class="fh-chart" data-chart="sources"></div></div>
				<div class="fh-card fh-span-12"><div class="fh-card-head"><h4>${__("Next 6 Weeks — Daily Occupancy")}</h4><span class="text-muted small">${__("Click a day to open it in the planner")}</span></div>
					<div class="fh-heat"></div></div>
				<div class="fh-card fh-span-6"><div class="fh-card-head"><h4>${__("Upcoming Events (14 days)")}</h4><a class="small" href="/app/hall-booking?booking_status=Confirmed">${__("All")}</a></div><div class="fh-card-body" data-list="upcoming"></div></div>
				<div class="fh-card fh-span-6"><div class="fh-card-head"><h4>${__("Payments Due & Overdue")}</h4><a class="small" href="/app/query-report/Hall Booking Outstanding">${__("Report")}</a></div><div class="fh-card-body" data-list="dues"></div></div>
				<div class="fh-card fh-span-6"><div class="fh-card-head"><h4>${__("Inquiry Follow-ups Due")}</h4><a class="small" href="/app/hall-inquiry">${__("All")}</a></div><div class="fh-card-body" data-list="follow_ups"></div></div>
				<div class="fh-card fh-span-6"><div class="fh-card-head"><h4>${__("Recent Payments")}</h4></div><div class="fh-card-body" data-list="recent_payments"></div></div>
			</div></div>`).appendTo(this.page.main);

		frappe.db.get_list("Hall", { filters: { is_active: 1 }, fields: ["name"], limit: 200 }).then((rows) =>
			rows.forEach((r) => this.$el.find(".fh-hall").append(`<option value="${esc(r.name)}">${esc(r.name)}</option>`)));

		this.$el.on("change", ".fh-period", (e) => {
			this.period = ["This Month", "Last Month", "This Quarter", "This Year", "Next 3 Months", "Custom"][e.currentTarget.selectedIndex];
			this.$el.find(".fh-from, .fh-to").toggle(this.period === "Custom");
			if (this.period !== "Custom") this.refresh();
		});
		this.$el.on("change", ".fh-from, .fh-to", () => this.refresh());
		this.$el.on("change", ".fh-hall", (e) => { this.hall = $(e.currentTarget).val(); this.refresh(); });
		this.$el.on("click", ".fh-refresh", () => this.refresh());
		this.$el.on("click", ".fh-print", () => window.print());
		this.$el.on("click", ".fh-seg[data-mode] button", (e) => {
			const mode = $(e.currentTarget).closest(".fh-seg").data("mode");
			this.modes[mode] = $(e.currentTarget).data("v");
			this.draw_charts();
		});
	}

	refresh() {
		const args = { period: this.period, hall: this.hall };
		if (this.period === "Custom") {
			args.from_date = this.$el.find(".fh-from").val();
			args.to_date = this.$el.find(".fh-to").val();
			if (!args.from_date || !args.to_date) return;
		}
		frappe.call("fibersoft_hall.planner.get_dashboard_data", args).then((r) => {
			this.data = r.message;
			this.$el.find(".fh-range").text(`${frappe.datetime.str_to_user(this.data.from_date)} – ${frappe.datetime.str_to_user(this.data.to_date)}`);
			this.render_kpis();
			this.draw_charts();
			this.render_heat();
			this.render_lists();
		});
	}

	// ------------------------------------------------------------------ KPI cards
	render_kpis() {
		const k = this.data.kpis, f = fibersoft_hall.fmt, sh = fibersoft_hall.short;
		const range = [this.data.from_date, this.data.to_date];
		const trend = (t) => t == null ? "" : `<span class="trend ${t >= 0 ? "up" : "down"}">${t >= 0 ? "▲" : "▼"} ${Math.abs(t)}%</span>`;
		const hallF = this.hall ? { hall: this.hall } : {};
		const cards = [
			{ lbl: __("Bookings"), val: k.bookings.value, ic: "📅", c: "#8B5CF6", sub: `${trend(k.bookings.trend)}<span>${k.bookings.confirmed} ${__("confirmed")}</span><span>${k.bookings.tentative} ${__("tentative")}</span><span>${k.bookings.cancelled} ${__("cancelled")}</span>`,
				go: () => frappe.set_route("List", "Hall Booking", { event_date: ["between", range], ...hallF }) },
			{ lbl: __("Booked Value"), val: sh(k.booked_value.value), ic: "💰", c: "#F59E0B", sub: `${trend(k.booked_value.trend)}<span>${__("Rent")} ${sh(k.booked_value.rent)}</span><span>${__("Food")} ${sh(k.booked_value.food)}</span><span>${__("Services")} ${sh(k.booked_value.services)}</span>`,
				go: () => frappe.set_route("query-report", "Hall Booking Register", { from_date: range[0], to_date: range[1], ...hallF }) },
			{ lbl: __("Net Collections"), val: sh(k.collections.value), ic: "💵", c: "#14B8A6", sub: `${trend(k.collections.trend)}<span>${k.collections.receipts} ${__("receipts")}</span><span>${__("Refunds")} ${sh(k.collections.refunded)}</span>`,
				go: () => frappe.set_route("List", "Payment Entry", { posting_date: ["between", range], hall_booking: ["is", "set"], docstatus: 1 }) },
			{ lbl: __("Balance Due"), val: sh(k.outstanding.value), ic: "⏳", c: "#EF4444", sub: `<span>${k.outstanding.count} ${__("bookings")}</span><span style="color:#dc2626">${__("Overdue")} ${sh(k.outstanding.overdue)} (${k.outstanding.overdue_count})</span>`,
				go: () => frappe.set_route("query-report", "Hall Booking Outstanding", hallF) },
			{ lbl: __("Occupancy"), val: `${k.occupancy.value}%`, ic: "🏛", c: "#EC4899", sub: `<span>${k.occupancy.booked} ${__("of")} ${k.occupancy.slots} ${__("slots")}</span><div class="fh-progress" style="width:100%"><div style="width:${Math.min(100, k.occupancy.value)}%"></div></div>`,
				go: () => frappe.set_route("query-report", "Hall Occupancy", { from_date: range[0], to_date: range[1] }) },
			{ lbl: __("Guests"), val: format_number(k.guests.value, null, 0), ic: "👥", c: "#3B82F6", sub: `${trend(k.guests.trend)}<span>${__("Avg")} ${format_number(k.guests.avg, null, 0)}/${__("event")}</span><span>${f(k.guests.per_head)}/${__("head")}</span>`,
				go: () => frappe.set_route("query-report", "Hall Booking Register", { from_date: range[0], to_date: range[1], ...hallF }) },
			{ lbl: __("Event Profit (Ledger)"), val: sh(k.profit.value), ic: "📈", c: k.profit.value >= 0 ? "#10B981" : "#EF4444", sub: `${trend(k.profit.trend)}<span>${__("Margin")} ${k.profit.margin}%</span><span>${__("Rev")} ${sh(k.profit.revenue)}</span>`,
				go: () => frappe.set_route("query-report", "Hall Event Profitability", { from_date: range[0], to_date: range[1], ...hallF }) },
			{ lbl: __("Inquiries"), val: k.inquiries.value, ic: "📞", c: "#64748B", sub: `<span>${__("Conversion")} <b>${k.inquiries.conversion}%</b></span><span>${k.inquiries.open} ${__("open")}</span><span>${k.inquiries.lost} ${__("lost")}</span>`,
				go: () => frappe.set_route("query-report", "Hall Inquiry Analysis", { from_date: range[0], to_date: range[1] }) },
			{ lbl: __("Deposits Held"), val: sh(k.deposits.value), ic: "🔐", c: "#A855F7", sub: `<span>${__("Refundable security deposits")}</span>`,
				go: () => frappe.set_route("List", "Hall Booking", { deposit_status: "Held" }) },
			{ lbl: __("Next 7 Days"), val: k.upcoming.value, ic: "⏰", c: "#F97316", sub: `<span>${__("events coming up")}</span>`,
				go: () => frappe.set_route("hall-planner", { date: frappe.datetime.get_today() }) },
		];
		const $k = this.$el.find(".fh-kpis").empty();
		cards.forEach((c) => {
			$(`<div class="fh-kpi" style="border-top:3px solid ${c.c}"><div class="ic" style="background:${c.c}1a">${c.ic}</div>
				<div class="lbl">${c.lbl}</div><div class="val">${c.val}</div><div class="sub">${c.sub}</div></div>`).on("click", c.go).appendTo($k);
		});
	}

	// ------------------------------------------------------------------ charts
	chart(key, opts) {
		const $c = this.$el.find(`[data-chart="${key}"]`);
		$c.empty();
		if (!opts.data.labels.length) {
			$c.html(`<div class="fh-empty">${__("No data for this period")}</div>`);
			return;
		}
		this.charts[key] = new frappe.Chart($c[0], { height: 260, colors: FH_PALETTE, axisOptions: { xIsSeries: 1 }, ...opts });
	}

	draw_charts() {
		if (!this.data) return;
		const D = this.data, m = this.modes;
		this.$el.find(".fh-seg[data-mode]").each((_, el) => {
			const mode = $(el).data("mode");
			$(el).find("button").removeClass("active").filter(`[data-v="${m[mode]}"]`).addClass("active");
		});
		const labels = D.monthly.map((x) => x.label);
		const series = m.trendMetric === "value"
			? [{ name: __("Booked Value"), values: D.monthly.map((x) => x.value) }, { name: __("Collected"), values: D.monthly.map((x) => x.collected) }]
			: m.trendMetric === "bookings"
				? [{ name: __("Bookings"), values: D.monthly.map((x) => x.bookings) }, { name: __("Cancelled"), values: D.monthly.map((x) => x.cancelled) }]
				: [{ name: __("Guests"), values: D.monthly.map((x) => x.guests) }];
		this.chart("trend", { type: m.trend, data: { labels, datasets: series },
			tooltipOptions: { formatTooltipY: (v) => (m.trendMetric === "value" ? fibersoft_hall.fmt(v) : format_number(v, null, 0)) } });

		const pie = (rows, key) => ({ labels: rows.map((x) => x.label), datasets: [{ name: __("Bookings"), values: rows.map((x) => flt(x[key])) }] });
		this.chart("events", { type: m.events === "donut" ? "donut" : m.events, data: pie(D.by_event_type, "bookings") });
		const hk = m.halls;
		this.chart("halls", { type: "bar", data: { labels: D.by_hall.map((x) => x.label), datasets: [{ name: hk, values: D.by_hall.map((x) => flt(x[hk])) }] },
			tooltipOptions: { formatTooltipY: (v) => (hk === "value" ? fibersoft_hall.fmt(v) : hk === "occupancy" ? v + "%" : v) } });
		this.chart("shifts", { type: m.shifts, data: pie(D.by_shift, "bookings") });
		this.chart("sources", { type: m.sources, data: m.sources === "pie" ? pie(D.inquiry_sources, "total") : {
			labels: D.inquiry_sources.map((x) => x.label),
			datasets: [{ name: __("Inquiries"), values: D.inquiry_sources.map((x) => x.total) }, { name: __("Converted"), values: D.inquiry_sources.map((x) => x.converted) }] } });
	}

	render_heat() {
		const $h = this.$el.find(".fh-heat").empty();
		this.data.heat.forEach((d) => {
			const a = d.pct / 100;
			const bg = d.count ? `rgba(139,92,246,${0.15 + a * 0.75})` : d.peak ? "#fff7ed" : "#fff";
			const fg = a > 0.5 ? "#fff" : "#374151";
			$(`<div style="background:${bg};color:${fg}" title="${frappe.datetime.str_to_user(d.date)}: ${d.count} ${__("events")} (${d.pct}%)">
				<b>${d.day}</b><span style="font-size:9px">${__(d.weekday)}${d.count ? " · " + d.count : ""}</span></div>`)
				.on("click", () => frappe.set_route("hall-planner", { date: d.date })).appendTo($h);
		});
	}

	// ------------------------------------------------------------------ lists
	render_lists() {
		const D = this.data, esc = fibersoft_hall.esc, f = fibersoft_hall.fmt;
		const table = (key, head, rows, empty) => {
			const $w = this.$el.find(`[data-list="${key}"]`);
			if (!rows.length) return $w.html(`<div class="fh-empty">${empty}</div>`);
			$w.html(`<table class="fh-table"><thead><tr>${head.map((h) => `<th class="${h[1] || ""}">${h[0]}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table>`);
		};
		table("upcoming", [[__("Date")], [__("Customer")], [__("Hall")], [__("Guests"), "num"], [__("Balance"), "num"], [__("Status")]],
			D.upcoming.map((b) => `<tr data-route="hall-booking/${esc(b.name)}" style="cursor:pointer"><td>${frappe.datetime.str_to_user(b.event_date)}<div class="small text-muted">${esc(b.shift)}</div></td>
				<td><b>${esc(b.function_title || b.customer_name)}</b><div class="small text-muted">${esc(b.event_type || "")}</div></td><td>${esc(b.hall)}</td>
				<td class="num">${b.guests}</td><td class="num ${flt(b.outstanding_amount) > 0 ? "fh-neg" : ""}">${f(b.outstanding_amount)}</td><td>${fibersoft_hall.pill(b.booking_status)}</td></tr>`),
			__("No events in the next 14 days"));
		const today = frappe.datetime.get_today();
		table("dues", [[__("Due")], [__("Customer")], [__("Instalment")], [__("Amount"), "num"], [""]],
			D.dues.map((t) => `<tr><td class="${t.due_date < today ? "fh-neg" : ""}">${frappe.datetime.str_to_user(t.due_date)}</td>
				<td><a href="/app/hall-booking/${esc(t.name)}"><b>${esc(t.customer_name)}</b></a><div class="small text-muted">${__("Event")} ${frappe.datetime.str_to_user(t.event_date)}</div></td>
				<td>${esc(t.description)}</td><td class="num"><b>${f(t.due)}</b></td>
				<td><a class="fh-chip" target="_blank" href="https://wa.me/${this.phone(t.mobile_no)}?text=${encodeURIComponent(
					__("Dear {0}, a payment of {1} ({2}) for your booking {3} on {4} is due on {5}. Thank you.", [t.customer_name, f(t.due), t.description, t.name, frappe.datetime.str_to_user(t.event_date), frappe.datetime.str_to_user(t.due_date)]))}">💬</a></td></tr>`),
			__("No payments due this week"));
		table("follow_ups", [[__("Follow up")], [__("Customer")], [__("Event Date")], [__("Guests"), "num"], [__("Status")]],
			D.follow_ups.map((q) => `<tr data-route="hall-inquiry/${esc(q.name)}" style="cursor:pointer"><td class="${q.next_follow_up < today ? "fh-neg" : ""}">${frappe.datetime.str_to_user(q.next_follow_up)}</td>
				<td><b>${esc(q.customer_name)}</b><div class="small text-muted">${esc(q.mobile_no)}</div></td><td>${q.event_date ? frappe.datetime.str_to_user(q.event_date) : ""}</td>
				<td class="num">${q.expected_guests || ""}</td><td>${__(q.status)}</td></tr>`),
			__("No follow-ups due"));
		table("recent_payments", [[__("Date")], [__("Customer")], [__("Mode")], [__("Amount"), "num"]],
			D.recent_payments.map((p) => `<tr data-route="payment-entry/${esc(p.name)}" style="cursor:pointer"><td>${frappe.datetime.str_to_user(p.posting_date)}</td>
				<td><b>${esc(p.party_name)}</b><div class="small text-muted">${esc(p.hall_booking)}</div></td><td>${esc(p.mode_of_payment || "")}</td>
				<td class="num ${p.payment_type === "Pay" ? "fh-neg" : "fh-pos"}">${p.payment_type === "Pay" ? "−" : ""}${f(p.paid_amount)}</td></tr>`),
			__("No payments yet"));
		this.$el.find("tr[data-route]").on("click", (e) => frappe.set_route(...String($(e.currentTarget).data("route")).split("/")));
	}

	phone(m) {
		let p = String(m || "").replace(/\D/g, "");
		return p.startsWith("0") ? "92" + p.slice(1) : p;
	}
}
