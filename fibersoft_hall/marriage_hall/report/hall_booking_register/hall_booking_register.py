# Copyright (c) 2026, Fibersoft and contributors

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	f = frappe._dict(filters or {})
	cond, vals = ["b.docstatus < 2", "b.event_date between %(from_date)s and %(to_date)s"], dict(f)
	for key in ("hall", "shift", "event_type", "customer", "booking_status", "payment_status"):
		if f.get(key):
			cond.append(f"b.{key} = %({key})s")
	if not f.get("booking_status") and not f.get("include_cancelled"):
		cond.append("b.booking_status not in ('Cancelled', 'Expired')")
	data = frappe.db.sql(
		f"""select b.name, b.event_date, b.shift, b.hall, b.event_type, b.customer, b.customer_name, b.function_title,
			b.mobile_no, b.guests, b.actual_guests, b.hall_rent, b.per_head_rate, b.food_amount, b.services_amount,
			b.discount_amount, b.grand_total, b.paid_amount - b.refunded_amount as paid, b.outstanding_amount,
			b.booking_status, b.payment_status, b.menu_package, b.booked_by
		from `tabHall Booking` b where {' and '.join(cond)} order by b.event_date, b.from_time""", vals, as_dict=True)
	cols = [
		{"label": _("Booking"), "fieldname": "name", "fieldtype": "Link", "options": "Hall Booking", "width": 140},
		{"label": _("Date"), "fieldname": "event_date", "fieldtype": "Date", "width": 95},
		{"label": _("Shift"), "fieldname": "shift", "fieldtype": "Link", "options": "Hall Shift", "width": 80},
		{"label": _("Hall"), "fieldname": "hall", "fieldtype": "Link", "options": "Hall", "width": 120},
		{"label": _("Event"), "fieldname": "event_type", "fieldtype": "Link", "options": "Hall Event Type", "width": 90},
		{"label": _("Customer"), "fieldname": "customer_name", "fieldtype": "Data", "width": 150},
		{"label": _("Function"), "fieldname": "function_title", "fieldtype": "Data", "width": 130},
		{"label": _("Mobile"), "fieldname": "mobile_no", "fieldtype": "Data", "width": 110},
		{"label": _("Guests"), "fieldname": "guests", "fieldtype": "Int", "width": 70},
		{"label": _("Actual"), "fieldname": "actual_guests", "fieldtype": "Int", "width": 70},
		{"label": _("Menu"), "fieldname": "menu_package", "fieldtype": "Link", "options": "Hall Menu Package", "width": 110},
		{"label": _("Rent"), "fieldname": "hall_rent", "fieldtype": "Currency", "width": 105},
		{"label": _("Rate/Head"), "fieldname": "per_head_rate", "fieldtype": "Currency", "width": 90},
		{"label": _("Catering"), "fieldname": "food_amount", "fieldtype": "Currency", "width": 110},
		{"label": _("Services"), "fieldname": "services_amount", "fieldtype": "Currency", "width": 100},
		{"label": _("Discount"), "fieldname": "discount_amount", "fieldtype": "Currency", "width": 90},
		{"label": _("Grand Total"), "fieldname": "grand_total", "fieldtype": "Currency", "width": 120},
		{"label": _("Paid"), "fieldname": "paid", "fieldtype": "Currency", "width": 110},
		{"label": _("Balance"), "fieldname": "outstanding_amount", "fieldtype": "Currency", "width": 110},
		{"label": _("Status"), "fieldname": "booking_status", "fieldtype": "Data", "width": 95},
		{"label": _("Payment"), "fieldname": "payment_status", "fieldtype": "Data", "width": 110},
	]
	total = sum(flt(d.grand_total) for d in data)
	paid = sum(flt(d.paid) for d in data)
	summary = [
		{"value": len(data), "label": _("Bookings"), "datatype": "Int", "indicator": "Purple"},
		{"value": sum(d.guests or 0 for d in data), "label": _("Guests"), "datatype": "Int", "indicator": "Blue"},
		{"value": total, "label": _("Booked Value"), "datatype": "Currency", "indicator": "Orange"},
		{"value": paid, "label": _("Collected"), "datatype": "Currency", "indicator": "Green"},
		{"value": sum(flt(d.outstanding_amount) for d in data), "label": _("Balance"), "datatype": "Currency", "indicator": "Red"},
	]
	by_hall = {}
	for d in data:
		by_hall[d.hall] = by_hall.get(d.hall, 0) + flt(d.grand_total)
	chart = {"data": {"labels": list(by_hall), "datasets": [{"name": _("Booked Value"), "values": list(by_hall.values())}]},
	         "type": "bar", "colors": ["#8B5CF6"]} if by_hall else None
	return cols, data, None, chart, summary
