# Copyright (c) 2026, Fibersoft and contributors

import frappe
from frappe import _
from frappe.utils import date_diff, flt, nowdate


def execute(filters=None):
	f = frappe._dict(filters or {})
	cond = ["p.docstatus < 2", "p.booking_status in ('Tentative','Confirmed','In Progress','Completed','Billed')",
	        "p.outstanding_amount > 0.5"]
	if f.hall:
		cond.append("p.hall = %(hall)s")
	if f.customer:
		cond.append("p.customer = %(customer)s")
	if f.event_from:
		cond.append("p.event_date >= %(event_from)s")
	if f.event_to:
		cond.append("p.event_date <= %(event_to)s")
	rows = frappe.db.sql(
		f"""select p.name, p.customer, p.customer_name, p.mobile_no, p.hall, p.event_date, p.shift, p.booking_status,
			p.grand_total, p.billed_amount, p.paid_amount - p.refunded_amount as paid, p.outstanding_amount,
			(select sum(t.amount - t.paid_amount) from `tabHall Booking Payment Term` t where t.parent = p.name
				and t.status != 'Paid' and t.due_date < %(today)s) as overdue,
			(select min(t.due_date) from `tabHall Booking Payment Term` t where t.parent = p.name and t.status != 'Paid') as next_due
		from `tabHall Booking` p where {' and '.join(cond)} order by p.event_date""",
		dict(f, today=nowdate()), as_dict=True)
	data = []
	for r in rows:
		r.days_to_event = date_diff(r.event_date, nowdate())
		r.overdue = flt(r.overdue)
		r.bucket = (_("Event passed") if r.days_to_event < 0 else _("Within 7 days") if r.days_to_event <= 7
		            else _("8–30 days") if r.days_to_event <= 30 else _("Later"))
		if f.only_overdue and not r.overdue:
			continue
		data.append(r)
	cols = [
		{"label": _("Booking"), "fieldname": "name", "fieldtype": "Link", "options": "Hall Booking", "width": 140},
		{"label": _("Customer"), "fieldname": "customer_name", "fieldtype": "Data", "width": 160},
		{"label": _("Mobile"), "fieldname": "mobile_no", "fieldtype": "Data", "width": 110},
		{"label": _("Hall"), "fieldname": "hall", "fieldtype": "Link", "options": "Hall", "width": 120},
		{"label": _("Event Date"), "fieldname": "event_date", "fieldtype": "Date", "width": 95},
		{"label": _("Days to Event"), "fieldname": "days_to_event", "fieldtype": "Int", "width": 90},
		{"label": _("When"), "fieldname": "bucket", "fieldtype": "Data", "width": 105},
		{"label": _("Status"), "fieldname": "booking_status", "fieldtype": "Data", "width": 95},
		{"label": _("Total / Billed"), "fieldname": "grand_total", "fieldtype": "Currency", "width": 120},
		{"label": _("Paid"), "fieldname": "paid", "fieldtype": "Currency", "width": 110},
		{"label": _("Balance"), "fieldname": "outstanding_amount", "fieldtype": "Currency", "width": 115},
		{"label": _("Overdue"), "fieldname": "overdue", "fieldtype": "Currency", "width": 110},
		{"label": _("Next Due"), "fieldname": "next_due", "fieldtype": "Date", "width": 95},
	]
	for r in data:
		if r.billed_amount:
			r.grand_total = r.billed_amount
	buckets = {}
	for r in data:
		buckets[r.bucket] = buckets.get(r.bucket, 0) + flt(r.outstanding_amount)
	chart = {"data": {"labels": list(buckets), "datasets": [{"name": _("Balance"), "values": list(buckets.values())}]},
	         "type": "donut", "colors": ["#EF4444", "#F59E0B", "#8B5CF6", "#14B8A6"]} if buckets else None
	summary = [
		{"value": sum(flt(r.outstanding_amount) for r in data), "label": _("Total Balance"), "datatype": "Currency", "indicator": "Red"},
		{"value": sum(r.overdue for r in data), "label": _("Overdue Instalments"), "datatype": "Currency", "indicator": "Orange"},
		{"value": len(data), "label": _("Bookings"), "datatype": "Int", "indicator": "Blue"},
	]
	return cols, data, None, chart, summary
