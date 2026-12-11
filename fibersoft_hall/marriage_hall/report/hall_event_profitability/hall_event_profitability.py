# Copyright (c) 2026, Fibersoft and contributors
"""Event-wise profitability straight from the general ledger (Hall Booking accounting dimension)."""

import frappe
from frappe import _
from frappe.utils import cint, flt


def execute(filters=None):
	f = frappe._dict(filters or {})
	cond = ["b.docstatus < 2", "b.event_date between %(from_date)s and %(to_date)s"]
	for key in ("hall", "event_type", "customer"):
		if f.get(key):
			cond.append(f"b.{key} = %({key})s")
	if not f.include_cancelled:
		cond.append("b.booking_status not in ('Cancelled', 'Expired')")
	bookings = frappe.db.sql(
		f"""select b.name, b.event_date, b.hall, b.event_type, b.customer_name, b.guests, b.actual_guests,
			b.booking_status, b.net_amount, b.sales_invoice
		from `tabHall Booking` b where {' and '.join(cond)} order by b.event_date""", f, as_dict=True)
	if not bookings:
		return columns(), []
	names = [b.name for b in bookings]
	gl = frappe.db.sql(
		"""select gle.hall_booking, acc.root_type, gle.voucher_type, sum(gle.credit - gle.debit) as amt
		from `tabGL Entry` gle join `tabAccount` acc on acc.name = gle.account
		where gle.is_cancelled = 0 and gle.hall_booking in %(n)s and acc.root_type in ('Income', 'Expense')
		group by gle.hall_booking, acc.root_type, gle.voucher_type""", {"n": tuple(names)}, as_dict=True)
	pending_vendor = dict(frappe.db.sql(
		"""select parent, sum(cost_amount) from `tabHall Booking Service` where parent in %(n)s and is_outsourced = 1
		and (purchase_invoice is null or purchase_invoice = '' or purchase_invoice not in
			(select name from `tabPurchase Invoice` where docstatus = 1)) group by parent""", {"n": tuple(names)}))
	agg = {}
	for g in gl:
		a = agg.setdefault(g.hall_booking, {"revenue": 0, "food": 0, "vendor": 0, "other": 0})
		if g.root_type == "Income":
			a["revenue"] += flt(g.amt)
		elif g.voucher_type == "Stock Entry":  # kitchen issues net of returns
			a["food"] += -flt(g.amt)
		elif g.voucher_type == "Purchase Invoice":  # outsourced vendors
			a["vendor"] += -flt(g.amt)
		else:  # journal entries: staff, fuel, cleaning and other direct expenses
			a["other"] += -flt(g.amt)
	data = []
	for b in bookings:
		a = agg.get(b.name, {"revenue": 0, "food": 0, "vendor": 0, "other": 0})
		cost = a["food"] + a["vendor"] + a["other"]
		guests = cint(b.actual_guests) or cint(b.guests)
		row = dict(b, revenue=a["revenue"], food_cost=a["food"], vendor_cost=a["vendor"], other_cost=a["other"],
		           total_cost=cost, profit=a["revenue"] - cost,
		           margin=flt((a["revenue"] - cost) / a["revenue"] * 100, 1) if a["revenue"] else 0,
		           pending_vendor=flt(pending_vendor.get(b.name)),
		           unbilled=0 if b.sales_invoice or b.booking_status in ("Cancelled", "Expired") else flt(b.net_amount),
		           profit_per_head=flt((a["revenue"] - cost) / guests, 0) if guests else 0,
		           guests_served=guests)
		data.append(row)
	tr = sum(d["revenue"] for d in data)
	tc = sum(d["total_cost"] for d in data)
	summary = [
		{"value": tr, "label": _("Revenue"), "datatype": "Currency", "indicator": "Green"},
		{"value": tc, "label": _("Costs"), "datatype": "Currency", "indicator": "Red"},
		{"value": tr - tc, "label": _("Profit"), "datatype": "Currency", "indicator": "Blue" if tr >= tc else "Red"},
		{"value": flt((tr - tc) / tr * 100, 1) if tr else 0, "label": _("Margin %"), "datatype": "Percent", "indicator": "Purple"},
		{"value": sum(d["unbilled"] for d in data), "label": _("Not Yet Billed"), "datatype": "Currency", "indicator": "Orange"},
	]
	top = sorted(data, key=lambda d: d["profit"], reverse=True)[:12]
	chart = {"data": {"labels": [d["name"] for d in top],
	                  "datasets": [{"name": _("Revenue"), "values": [d["revenue"] for d in top]},
	                               {"name": _("Cost"), "values": [d["total_cost"] for d in top]},
	                               {"name": _("Profit"), "values": [d["profit"] for d in top]}]},
	         "type": "bar", "colors": ["#14B8A6", "#EC4899", "#8B5CF6"]}
	return columns(), data, None, chart, summary


def columns():
	return [
		{"label": _("Booking"), "fieldname": "name", "fieldtype": "Link", "options": "Hall Booking", "width": 140},
		{"label": _("Date"), "fieldname": "event_date", "fieldtype": "Date", "width": 95},
		{"label": _("Hall"), "fieldname": "hall", "fieldtype": "Link", "options": "Hall", "width": 120},
		{"label": _("Event"), "fieldname": "event_type", "fieldtype": "Data", "width": 90},
		{"label": _("Customer"), "fieldname": "customer_name", "fieldtype": "Data", "width": 150},
		{"label": _("Guests"), "fieldname": "guests_served", "fieldtype": "Int", "width": 70},
		{"label": _("Status"), "fieldname": "booking_status", "fieldtype": "Data", "width": 90},
		{"label": _("Revenue"), "fieldname": "revenue", "fieldtype": "Currency", "width": 120},
		{"label": _("Food Cost"), "fieldname": "food_cost", "fieldtype": "Currency", "width": 110},
		{"label": _("Vendor Cost"), "fieldname": "vendor_cost", "fieldtype": "Currency", "width": 110},
		{"label": _("Other Expenses"), "fieldname": "other_cost", "fieldtype": "Currency", "width": 115},
		{"label": _("Total Cost"), "fieldname": "total_cost", "fieldtype": "Currency", "width": 115},
		{"label": _("Profit"), "fieldname": "profit", "fieldtype": "Currency", "width": 120},
		{"label": _("Margin %"), "fieldname": "margin", "fieldtype": "Percent", "width": 85},
		{"label": _("Profit / Head"), "fieldname": "profit_per_head", "fieldtype": "Currency", "width": 105},
		{"label": _("Vendor Cost Not Invoiced"), "fieldname": "pending_vendor", "fieldtype": "Currency", "width": 150},
		{"label": _("Not Yet Billed"), "fieldname": "unbilled", "fieldtype": "Currency", "width": 120},
	]
