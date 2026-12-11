frappe.ui.form.on("Hall Menu Package", {
	refresh(frm) {
		if (frm.is_new()) return frm.get_field("cost_html").$wrapper.html("");
		frappe.call("fibersoft_hall.marriage_hall.doctype.hall_menu_package.hall_menu_package.get_cost_analysis", { package: frm.doc.name }).then((r) => {
			const m = r.message, f = fibersoft_hall.fmt, esc = fibersoft_hall.esc;
			const good = m.margin_percent >= 50 ? "#10B981" : m.margin_percent >= 30 ? "#F59E0B" : "#EF4444";
			frm.get_field("cost_html").$wrapper.html(`<div class="fh-overview">
				<div class="fh-ov-card" style="--fh-accent:#8B5CF6"><div class="fh-ov-label">${__("Selling Rate / Head")}</div><div class="fh-ov-value">${f(m.rate)}</div></div>
				<div class="fh-ov-card" style="--fh-accent:#EC4899"><div class="fh-ov-label">${__("Food Cost / Head")}</div><div class="fh-ov-value">${f(m.food_cost, { precision: 2 })}</div><div class="fh-ov-sub">${__("From dish BOMs / item valuation")}</div></div>
				<div class="fh-ov-card" style="--fh-accent:${good}"><div class="fh-ov-label">${__("Gross Margin / Head")}</div><div class="fh-ov-value">${f(m.margin, { precision: 2 })}</div><div class="fh-ov-sub">${flt(m.margin_percent, 1)}%</div></div></div>
				<table class="fh-table"><thead><tr><th>${__("Dish")}</th><th>${__("Course")}</th><th class="num">${__("Qty/Head")}</th><th class="num">${__("Unit Cost")}</th><th class="num">${__("Cost/Head")}</th><th>${__("Source")}</th></tr></thead><tbody>
				${m.rows.map((x) => `<tr><td>${esc(x.item_name || x.item)}</td><td>${esc(x.course || "")}</td><td class="num">${x.qty}</td><td class="num">${f(x.unit_cost, { precision: 2 })}</td><td class="num">${f(x.cost, { precision: 2 })}</td><td class="small text-muted">${esc(x.source)}</td></tr>`).join("")}
				</tbody></table>`);
		});
	},
});
