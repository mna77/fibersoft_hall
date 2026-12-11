frappe.ui.form.on("Hall Settings", {
	setup(frm) {
		const co = () => ({ filters: { company: frm.doc.company, is_group: 0 } });
		["security_deposit_account", "damage_income_account", "expense_account", "consumption_account", "kitchen_warehouse", "crockery_warehouse", "cost_center"]
			.forEach((f) => frm.set_query(f, co));
		frm.set_query("security_deposit_account", () => ({ filters: { company: frm.doc.company, is_group: 0, root_type: "Liability" } }));
		frm.set_query("damage_income_account", () => ({ filters: { company: frm.doc.company, is_group: 0, root_type: "Income" } }));
		frm.set_query("expense_account", () => ({ filters: { company: frm.doc.company, is_group: 0, root_type: "Expense" } }));
		frm.set_query("consumption_account", () => ({ filters: { company: frm.doc.company, is_group: 0, root_type: "Expense" } }));
		frm.set_query("taxes_and_charges", () => ({ filters: { company: frm.doc.company } }));
	},
	refresh(frm) {
		frm.add_custom_button(__("Run One-Click Setup"), () => frappe.confirm(
			__("Create missing billing items, accounts, warehouses, shifts, event types and default policies for {0}? Existing records are kept.", [frm.doc.company || __("the default company")]),
			() => frappe.call({ method: "fibersoft_hall.install.setup_defaults", args: { company: frm.doc.company }, freeze: true, freeze_message: __("Setting up…") })
				.then(() => { frappe.show_alert({ message: __("Setup complete"), indicator: "green" }); frm.reload_doc(); })));
		frm.add_custom_button(__("Open Planner"), () => frappe.set_route("hall-planner"));
		frappe.call("fibersoft_hall.marriage_hall.doctype.hall_settings.hall_settings.get_setup_status").then((r) => {
			const rows = r.message || [];
			const done = rows.filter((x) => x.ok).length;
			frm.get_field("setup_html").$wrapper.html(`<div class="fh-ov-card" style="--fh-accent:${done === rows.length ? "#10B981" : "#F59E0B"}">
				<div class="fh-ov-label">${__("Setup checklist")} · ${done}/${rows.length}</div>
				<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px">${rows.map((x) =>
					`<span class="fh-pill" style="background:${x.ok ? "#D1FAE5" : "#FEE2E2"};color:${x.ok ? "#065F46" : "#991B1B"}">${x.ok ? "✔" : "✖"} ${x.label}</span>`).join("")}</div></div>`);
		});
	},
});
