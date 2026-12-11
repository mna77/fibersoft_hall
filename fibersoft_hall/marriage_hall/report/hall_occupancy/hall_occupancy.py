# Copyright (c) 2026, Fibersoft and contributors

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, get_first_day, get_last_day, getdate

from fibersoft_hall.planner import _slot_shifts


def execute(filters=None):
	f = frappe._dict(filters or {})
	start, end = getdate(f.from_date), getdate(f.to_date)
	months = []
	m = get_first_day(start)
	while m <= end:
		months.append(m)
		m = getdate(add_months(m, 1))
	shifts = _slot_shifts()
	halls = frappe.get_all("Hall", filters={"is_active": 1, **({"name": f.hall} if f.hall else {})},
	                       fields=["name", "seating_capacity"], order_by="seating_capacity desc")
	counts = frappe.db.sql(
		"""select hall, date_format(event_date, '%%Y-%%m') as m, count(*) as n, sum(grand_total) as v, sum(guests) as g
		from `tabHall Booking` where docstatus < 2 and booking_status in ('Tentative','Confirmed','In Progress','Completed','Billed')
		and event_date between %s and %s group by hall, m""", (start, end), as_dict=True)
	idx = {(c.hall, c.m): c for c in counts}
	cols = [{"label": _("Hall"), "fieldname": "hall", "fieldtype": "Link", "options": "Hall", "width": 140},
	        {"label": _("Seats"), "fieldname": "seats", "fieldtype": "Int", "width": 70}]
	for mm in months:
		key = mm.strftime("%Y_%m")
		cols.append({"label": mm.strftime("%b %y") + " %", "fieldname": key, "fieldtype": "Percent", "width": 85})
	cols += [{"label": _("Bookings"), "fieldname": "bookings", "fieldtype": "Int", "width": 80},
	         {"label": _("Slots"), "fieldname": "slots", "fieldtype": "Int", "width": 70},
	         {"label": _("Occupancy %"), "fieldname": "occupancy", "fieldtype": "Percent", "width": 100},
	         {"label": _("Revenue Booked"), "fieldname": "value", "fieldtype": "Currency", "width": 130},
	         {"label": _("Revenue / Slot"), "fieldname": "per_slot", "fieldtype": "Currency", "width": 120},
	         {"label": _("Guests"), "fieldname": "guests", "fieldtype": "Int", "width": 80}]
	data = []
	for h in halls:
		row = {"hall": h.name, "seats": h.seating_capacity, "bookings": 0, "slots": 0, "value": 0, "guests": 0}
		for mm in months:
			s, e = max(start, mm), min(end, get_last_day(mm))
			slots = ((e - s).days + 1) * shifts
			c = idx.get((h.name, mm.strftime("%Y-%m")))
			n = cint(c.n) if c else 0
			row[mm.strftime("%Y_%m")] = flt(n / slots * 100, 1) if slots else 0
			row["bookings"] += n
			row["slots"] += slots
			row["value"] += flt(c.v) if c else 0
			row["guests"] += cint(c.g) if c else 0
		row["occupancy"] = flt(row["bookings"] / row["slots"] * 100, 1) if row["slots"] else 0
		row["per_slot"] = flt(row["value"] / row["slots"], 0) if row["slots"] else 0
		data.append(row)
	chart = {"data": {"labels": [m.strftime("%b %y") for m in months],
	                  "datasets": [{"name": d["hall"], "values": [d[m.strftime("%Y_%m")] for m in months]} for d in data[:8]]},
	         "type": "line", "colors": ["#8B5CF6", "#EC4899", "#F59E0B", "#14B8A6", "#64748B", "#3B82F6"]} if data else None
	return cols, data, None, chart
