# Copyright (c) 2026, Fibersoft and contributors

import frappe
from frappe import _
from frappe.utils import cint, flt

GROUPS = {"Source": "source", "Event Type": "event_type", "Handled By": "assigned_to", "Month": "month",
          "Lost Reason": "lost_reason", "Preferred Hall": "preferred_hall"}


def execute(filters=None):
	f = frappe._dict(filters or {})
	field = GROUPS.get(f.group_by or "Source", "source")

	def grp(alias=""):
		return (f"date_format({alias}inquiry_date, '%%Y-%%m')" if field == "month"
		        else f"ifnull({alias}{field}, 'Not set')")

	expr = grp()
	rows = frappe.db.sql(
		f"""select {expr} as grp, count(*) as total,
			count(case when status = 'Converted' then 1 end) as converted,
			count(case when status = 'Lost' then 1 end) as lost,
			count(case when status in ('Open', 'Follow Up', 'Quoted') then 1 end) as open,
			sum(expected_guests) as guests, sum(estimated_amount) as pipeline
		from `tabHall Inquiry` where inquiry_date between %(from_date)s and %(to_date)s
		group by grp order by total desc""", f, as_dict=True)
	booked = dict(frappe.db.sql(
		f"""select {grp('i.')} as grp,
			sum(b.grand_total) from `tabHall Inquiry` i join `tabHall Booking` b on b.name = i.booking and b.docstatus = 1
		where i.inquiry_date between %(from_date)s and %(to_date)s group by grp""", f))
	for r in rows:
		r.conversion = flt(cint(r.converted) / cint(r.total) * 100, 1) if r.total else 0
		r.won_value = flt(booked.get(r.grp))
	cols = [
		{"label": _(f.group_by or "Source"), "fieldname": "grp", "fieldtype": "Data", "width": 170},
		{"label": _("Inquiries"), "fieldname": "total", "fieldtype": "Int", "width": 90},
		{"label": _("Converted"), "fieldname": "converted", "fieldtype": "Int", "width": 90},
		{"label": _("Lost"), "fieldname": "lost", "fieldtype": "Int", "width": 70},
		{"label": _("Open"), "fieldname": "open", "fieldtype": "Int", "width": 70},
		{"label": _("Conversion %"), "fieldname": "conversion", "fieldtype": "Percent", "width": 110},
		{"label": _("Expected Guests"), "fieldname": "guests", "fieldtype": "Int", "width": 120},
		{"label": _("Pipeline (Estimate)"), "fieldname": "pipeline", "fieldtype": "Currency", "width": 140},
		{"label": _("Won Booking Value"), "fieldname": "won_value", "fieldtype": "Currency", "width": 140},
	]
	total = sum(cint(r.total) for r in rows)
	conv = sum(cint(r.converted) for r in rows)
	summary = [
		{"value": total, "label": _("Inquiries"), "datatype": "Int", "indicator": "Blue"},
		{"value": conv, "label": _("Converted"), "datatype": "Int", "indicator": "Green"},
		{"value": flt(conv / total * 100, 1) if total else 0, "label": _("Conversion %"), "datatype": "Percent", "indicator": "Purple"},
		{"value": sum(flt(r.won_value) for r in rows), "label": _("Won Value"), "datatype": "Currency", "indicator": "Green"},
	]
	chart = {"data": {"labels": [r.grp for r in rows],
	                  "datasets": [{"name": _("Inquiries"), "values": [r.total for r in rows]},
	                               {"name": _("Converted"), "values": [r.converted for r in rows]}]},
	         "type": "bar", "colors": ["#64748B", "#10B981"]} if rows else None
	return cols, rows, None, chart, summary
