"""Data APIs for the Hall Planner (visual calendar), the standard calendar view and the Hall Dashboard.
Every figure is computed live from bookings, payments and the general ledger."""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, flt, get_first_day, get_last_day, getdate, nowdate

from fibersoft_hall.utils import get_peak_days

ACTIVE = ("Tentative", "Confirmed", "In Progress", "Completed", "Billed")
COLORS = {"Tentative": "#F59E0B", "Confirmed": "#3B82F6", "In Progress": "#8B5CF6", "Completed": "#10B981",
          "Billed": "#14B8A6", "Cancelled": "#EF4444", "Expired": "#9CA3AF"}


def _slot_shifts():
	"""Number of bookable (non-overlapping) shifts per day: shifts shorter than 8 hours."""
	n = 0
	for s in frappe.get_all("Hall Shift", filters={"is_active": 1}, fields=["from_time", "to_time"]):
		dur = (s.to_time - s.from_time).total_seconds() / 3600
		if dur <= 0:
			dur += 24
		if dur < 8:
			n += 1
	return n or 1


def _check_read():
	if not frappe.has_permission("Hall Booking", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)


# ---------------------------------------------------------------------------- calendar view
@frappe.whitelist()
def get_calendar_events(start, end, filters=None):
	_check_read()
	from frappe.desk.calendar import get_event_conditions

	conditions = get_event_conditions("Hall Booking", filters)
	rows = frappe.db.sql(
		f"""
		select name, customer_name, function_title, hall, shift, start_datetime, end_datetime, booking_status,
			event_type, guests, docstatus, 0 as all_day
		from `tabHall Booking`
		where start_datetime <= %(end)s and end_datetime >= %(start)s and docstatus < 2
			and booking_status in %(active)s {conditions}
		""",
		{"start": start, "end": end, "active": ACTIVE},
		as_dict=True,
	)
	for r in rows:
		r.customer_name = f"{r.hall} · {r.customer_name} ({r.guests})"
		r.color = COLORS.get(r.booking_status)
	return rows


# ---------------------------------------------------------------------------- planner grid
@frappe.whitelist()
def get_planner_data(from_date, to_date, hall=None, include_inactive=0):
	_check_read()
	from_date, to_date = getdate(from_date), getdate(to_date)
	if (to_date - from_date).days > 92:
		frappe.throw(_("Planner range is limited to 3 months"))
	hall_filters = {"is_active": 1}
	if hall:
		hall_filters["name"] = hall
	halls = frappe.get_all("Hall", filters=hall_filters,
	                       fields=["name", "hall_code", "seating_capacity", "max_capacity", "color", "is_combined", "hall_type"],
	                       order_by="is_combined asc, seating_capacity desc")
	components = {}
	for c in frappe.get_all("Hall Component", filters={"parenttype": "Hall"}, fields=["parent", "hall"]):
		components.setdefault(c.parent, []).append(c.hall)
	shifts = frappe.get_all("Hall Shift", filters={"is_active": 1}, fields=["name", "from_time", "to_time", "color"],
	                        order_by="sort_order asc, from_time asc")
	statuses = list(ACTIVE) + (["Cancelled", "Expired"] if cint(include_inactive) else [])
	bookings = frappe.db.sql(
		"""
		select name, customer_name, function_title, hall, shift, event_date, from_time, to_time, booking_status,
			docstatus, guests, event_type, mobile_no, grand_total, outstanding_amount, paid_amount, refunded_amount,
			hold_until, payment_status
		from `tabHall Booking`
		where event_date between %(f)s and %(t)s and docstatus < 2 and booking_status in %(st)s
		order by event_date, from_time
		""",
		{"f": add_days(from_date, -1), "t": to_date, "st": tuple(statuses)},
		as_dict=True,
	)
	blackouts = frappe.db.sql(
		"""select parent as hall, from_date, to_date, reason from `tabHall Blackout`
		where parenttype = 'Hall' and from_date <= %s and to_date >= %s""", (to_date, from_date), as_dict=True)
	event_colors = dict(frappe.get_all("Hall Event Type", fields=["name", "color"], as_list=True))
	peak = get_peak_days()
	days = []
	d = from_date
	while d <= to_date:
		days.append({"date": str(d), "day": d.day, "weekday": d.strftime("%a"), "peak": d.strftime("%A").lower() in peak})
		d += timedelta(days=1)
	for b in bookings:
		b.from_time, b.to_time = str(b.from_time)[:5], str(b.to_time)[:5]
		b.event_date = str(b.event_date)
		b.color = COLORS.get(b.booking_status)
		b.event_color = event_colors.get(b.event_type)
		b.hold_until = str(b.hold_until) if b.hold_until else None
	return {"halls": halls, "components": components, "shifts": shifts, "bookings": bookings, "days": days,
	        "blackouts": [dict(b, from_date=str(b.from_date), to_date=str(b.to_date)) for b in blackouts],
	        "today": nowdate(), "status_colors": COLORS}


# ---------------------------------------------------------------------------- dashboard
def _period(period, from_date=None, to_date=None):
	today = getdate(nowdate())
	if period == "Custom" and from_date and to_date:
		f, t = getdate(from_date), getdate(to_date)
	elif period == "Last Month":
		f = get_first_day(add_months(today, -1)); t = get_last_day(f)
	elif period == "This Quarter":
		q = (today.month - 1) // 3
		f = getdate(f"{today.year}-{q * 3 + 1:02d}-01"); t = get_last_day(add_months(f, 2))
	elif period == "This Year":
		f = getdate(f"{today.year}-01-01"); t = getdate(f"{today.year}-12-31")
	elif period == "Next 3 Months":
		f = today; t = add_days(add_months(today, 3), -1)
	else:
		f = get_first_day(today); t = get_last_day(today)
	span = (getdate(t) - getdate(f)).days + 1
	pf, pt = add_days(f, -span), add_days(f, -1)
	return getdate(f), getdate(t), getdate(pf), getdate(pt)


def _hall_cond(hall, alias=""):
	return (f" and {alias}hall = %(hall)s" if hall else "")


def _booking_stats(f, t, hall):
	return frappe.db.sql(
		f"""
		select
			count(case when booking_status in %(active)s then 1 end) as bookings,
			count(case when booking_status in ('Confirmed','In Progress','Completed','Billed') then 1 end) as confirmed,
			count(case when booking_status = 'Tentative' then 1 end) as tentative,
			count(case when booking_status = 'Cancelled' then 1 end) as cancelled,
			sum(case when booking_status in %(active)s then grand_total else 0 end) as booked_value,
			sum(case when booking_status in %(active)s then guests else 0 end) as guests,
			sum(case when booking_status in %(active)s then food_amount else 0 end) as food,
			sum(case when booking_status in %(active)s then hall_rent else 0 end) as rent,
			sum(case when booking_status in %(active)s then services_amount else 0 end) as services
		from `tabHall Booking`
		where event_date between %(f)s and %(t)s and docstatus < 2 {_hall_cond(hall)}
		""",
		{"f": f, "t": t, "hall": hall, "active": ACTIVE},
		as_dict=True,
	)[0]


def _collections(f, t, hall):
	join = " join `tabHall Booking` hb on hb.name = pe.hall_booking" + (" and hb.hall = %(hall)s" if hall else "")
	r = frappe.db.sql(
		f"""
		select sum(case when pe.payment_type = 'Receive' then pe.paid_amount else 0 end) as received,
			sum(case when pe.payment_type = 'Pay' then pe.paid_amount else 0 end) as refunded,
			count(case when pe.payment_type = 'Receive' then 1 end) as receipts
		from `tabPayment Entry` pe {join}
		where pe.docstatus = 1 and pe.party_type = 'Customer' and pe.posting_date between %(f)s and %(t)s
		""",
		{"f": f, "t": t, "hall": hall},
		as_dict=True,
	)[0]
	return flt(r.received), flt(r.refunded), cint(r.receipts)


def _profit(f, t, hall):
	r = frappe.db.sql(
		f"""
		select sum(case when acc.root_type = 'Income' then gle.credit - gle.debit else 0 end) as revenue,
			sum(case when acc.root_type = 'Expense' then gle.debit - gle.credit else 0 end) as cost
		from `tabGL Entry` gle
		join `tabAccount` acc on acc.name = gle.account
		join `tabHall Booking` hb on hb.name = gle.hall_booking
		where gle.is_cancelled = 0 and hb.event_date between %(f)s and %(t)s {_hall_cond(hall, 'hb.')}
		""",
		{"f": f, "t": t, "hall": hall},
		as_dict=True,
	)[0]
	return flt(r.revenue), flt(r.cost)


def _slots(f, t, hall):
	halls = frappe.db.count("Hall", {"is_active": 1, "is_combined": 0, **({"name": hall} if hall else {})}) or 1
	return halls * _slot_shifts() * ((getdate(t) - getdate(f)).days + 1)


def _trend(cur, prev):
	if not prev:
		return None
	return flt((flt(cur) - flt(prev)) / abs(flt(prev)) * 100, 1)


@frappe.whitelist()
def get_dashboard_data(period="This Month", from_date=None, to_date=None, hall=None):
	_check_read()
	hall = hall or None
	f, t, pf, pt = _period(period, from_date, to_date)
	cur, prev = _booking_stats(f, t, hall), _booking_stats(pf, pt, hall)
	rec, refd, receipts = _collections(f, t, hall)
	prec, prefd, _x = _collections(pf, pt, hall)
	rev, cost = _profit(f, t, hall)
	prev_rev, prev_cost = _profit(pf, pt, hall)
	slots = _slots(f, t, hall)
	booked_slots = frappe.db.sql(
		f"""select count(*) from `tabHall Booking` where event_date between %(f)s and %(t)s and docstatus < 2
		and booking_status in %(active)s {_hall_cond(hall)}""", {"f": f, "t": t, "hall": hall, "active": ACTIVE})[0][0]
	outstanding = frappe.db.sql(
		f"""select sum(outstanding_amount), count(*) from `tabHall Booking` where docstatus < 2 and outstanding_amount > 0
		and booking_status in %(active)s {_hall_cond(hall)}""", {"hall": hall, "active": ACTIVE})[0]
	overdue = frappe.db.sql(
		f"""select sum(t.amount - t.paid_amount), count(distinct p.name) from `tabHall Booking Payment Term` t
		join `tabHall Booking` p on p.name = t.parent where p.docstatus < 2 and p.booking_status in %(active)s
		and t.status != 'Paid' and t.due_date < %(today)s {_hall_cond(hall, 'p.')}""",
		{"hall": hall, "active": ACTIVE, "today": nowdate()})[0]
	inq = frappe.db.sql(
		"""select count(*) as total, count(case when status = 'Converted' then 1 end) as converted,
		count(case when status = 'Lost' then 1 end) as lost,
		count(case when status in ('Open','Follow Up','Quoted') then 1 end) as open
		from `tabHall Inquiry` where inquiry_date between %s and %s""", (f, t), as_dict=True)[0]
	deposits = frappe.db.sql(
		f"""select sum(deposit_received - deposit_refunded - deposit_deducted) from `tabHall Booking`
		where docstatus < 2 and deposit_status = 'Held' {_hall_cond(hall)}""", {"hall": hall})[0][0]
	upcoming7 = frappe.db.count("Hall Booking", {"docstatus": ["<", 2], "booking_status": ["in", ["Tentative", "Confirmed"]],
	                                             "event_date": ["between", [nowdate(), add_days(nowdate(), 7)]],
	                                             **({"hall": hall} if hall else {})})
	kpis = {
		"bookings": {"value": cint(cur.bookings), "trend": _trend(cur.bookings, prev.bookings),
		             "confirmed": cint(cur.confirmed), "tentative": cint(cur.tentative), "cancelled": cint(cur.cancelled)},
		"booked_value": {"value": flt(cur.booked_value), "trend": _trend(cur.booked_value, prev.booked_value),
		                 "rent": flt(cur.rent), "food": flt(cur.food), "services": flt(cur.services)},
		"collections": {"value": rec - refd, "trend": _trend(rec - refd, prec - prefd), "received": rec,
		                "refunded": refd, "receipts": receipts},
		"outstanding": {"value": flt(outstanding[0]), "count": cint(outstanding[1]), "overdue": flt(overdue[0]),
		                "overdue_count": cint(overdue[1])},
		"occupancy": {"value": flt(booked_slots / slots * 100, 1) if slots else 0, "booked": cint(booked_slots),
		              "slots": slots},
		"guests": {"value": cint(cur.guests), "avg": flt(cint(cur.guests) / cint(cur.bookings)) if cint(cur.bookings) else 0,
		           "per_head": flt(cur.food) / cint(cur.guests) if cint(cur.guests) else 0,
		           "trend": _trend(cur.guests, prev.guests)},
		"profit": {"value": rev - cost, "revenue": rev, "cost": cost, "margin": flt((rev - cost) / rev * 100, 1) if rev else 0,
		           "trend": _trend(rev - cost, prev_rev - prev_cost)},
		"inquiries": {"value": cint(inq.total), "converted": cint(inq.converted), "lost": cint(inq.lost), "open": cint(inq.open),
		              "conversion": flt(cint(inq.converted) / cint(inq.total) * 100, 1) if cint(inq.total) else 0},
		"deposits": {"value": flt(deposits)},
		"upcoming": {"value": upcoming7},
	}
	return {
		"from_date": str(f), "to_date": str(t), "prev_from": str(pf), "prev_to": str(pt),
		"kpis": kpis,
		"monthly": _monthly(t, hall),
		"by_hall": _by_hall(f, t),
		"by_event_type": _group(f, t, hall, "event_type"),
		"by_shift": _group(f, t, hall, "shift"),
		"inquiry_sources": frappe.db.sql(
			"""select source as label, count(*) as total, count(case when status='Converted' then 1 end) as converted
			from `tabHall Inquiry` where inquiry_date between %s and %s group by source order by total desc""",
			(f, t), as_dict=True),
		"lost_reasons": frappe.db.sql(
			"""select ifnull(lost_reason, 'Not given') as label, count(*) as total from `tabHall Inquiry`
			where status = 'Lost' and inquiry_date between %s and %s group by lost_reason order by total desc""",
			(f, t), as_dict=True),
		"upcoming": _upcoming(hall),
		"dues": _dues(hall),
		"follow_ups": frappe.get_all("Hall Inquiry", filters={"status": ["in", ["Open", "Follow Up", "Quoted"]],
		                             "next_follow_up": ["<=", add_days(nowdate(), 2)]},
		                             fields=["name", "customer_name", "mobile_no", "event_date", "next_follow_up", "status",
		                                     "expected_guests"], order_by="next_follow_up asc", limit=15),
		"recent_payments": frappe.db.sql(
			f"""select pe.name, pe.posting_date, pe.paid_amount, pe.payment_type, pe.mode_of_payment, pe.party_name,
			pe.hall_booking from `tabPayment Entry` pe join `tabHall Booking` hb on hb.name = pe.hall_booking
			where pe.docstatus = 1 {_hall_cond(hall, 'hb.')} order by pe.posting_date desc, pe.creation desc limit 12""",
			{"hall": hall}, as_dict=True),
		"heat": _heat(hall),
	}


def _monthly(to_date, hall):
	start = get_first_day(add_months(to_date, -11))
	end = get_last_day(to_date)
	months = []
	m = start
	while m <= end:
		months.append(m.strftime("%Y-%m"))
		m = getdate(add_months(m, 1))
	data = {k: {"month": k, "bookings": 0, "value": 0, "collected": 0, "cancelled": 0, "guests": 0} for k in months}
	for r in frappe.db.sql(
		f"""select date_format(event_date, '%%Y-%%m') as m, count(case when booking_status in %(active)s then 1 end) as b,
		sum(case when booking_status in %(active)s then grand_total else 0 end) as v,
		count(case when booking_status = 'Cancelled' then 1 end) as c,
		sum(case when booking_status in %(active)s then guests else 0 end) as g
		from `tabHall Booking` where docstatus < 2 and event_date between %(s)s and %(e)s {_hall_cond(hall)} group by m""",
		{"s": start, "e": end, "hall": hall, "active": ACTIVE}, as_dict=True):
		if r.m in data:
			data[r.m].update({"bookings": cint(r.b), "value": flt(r.v), "cancelled": cint(r.c), "guests": cint(r.g)})
	join = " join `tabHall Booking` hb on hb.name = pe.hall_booking" + (" and hb.hall = %(hall)s" if hall else "")
	for r in frappe.db.sql(
		f"""select date_format(pe.posting_date, '%%Y-%%m') as m,
		sum(case when pe.payment_type = 'Receive' then pe.paid_amount else -pe.paid_amount end) as v
		from `tabPayment Entry` pe {join} where pe.docstatus = 1 and pe.posting_date between %(s)s and %(e)s group by m""",
		{"s": start, "e": end, "hall": hall}, as_dict=True):
		if r.m in data:
			data[r.m]["collected"] = flt(r.v)
	out = []
	for k in months:
		row = data[k]
		row["label"] = getdate(k + "-01").strftime("%b %y")
		out.append(row)
	return out


def _by_hall(f, t):
	slots_per_hall = _slot_shifts() * ((t - f).days + 1)
	rows = frappe.db.sql(
		"""select h.name as label, h.seating_capacity, count(b.name) as bookings, sum(ifnull(b.grand_total, 0)) as value,
		sum(ifnull(b.guests, 0)) as guests
		from `tabHall` h left join `tabHall Booking` b on b.hall = h.name and b.docstatus < 2
			and b.booking_status in %(active)s and b.event_date between %(f)s and %(t)s
		where h.is_active = 1 group by h.name order by value desc""",
		{"f": f, "t": t, "active": ACTIVE}, as_dict=True)
	for r in rows:
		r.occupancy = flt(cint(r.bookings) / slots_per_hall * 100, 1)
	return rows


def _group(f, t, hall, field):
	return frappe.db.sql(
		f"""select ifnull({field}, 'Not set') as label, count(*) as bookings, sum(grand_total) as value, sum(guests) as guests
		from `tabHall Booking` where docstatus < 2 and booking_status in %(active)s and event_date between %(f)s and %(t)s
		{_hall_cond(hall)} group by {field} order by bookings desc""",
		{"f": f, "t": t, "hall": hall, "active": ACTIVE}, as_dict=True)


def _upcoming(hall):
	return frappe.db.sql(
		f"""select name, customer_name, function_title, hall, shift, event_date, event_type, guests, booking_status,
		grand_total, outstanding_amount, mobile_no, payment_status
		from `tabHall Booking` where docstatus < 2 and booking_status in ('Tentative','Confirmed','In Progress')
		and event_date between %(today)s and %(to)s {_hall_cond(hall)} order by event_date, from_time limit 25""",
		{"today": nowdate(), "to": add_days(nowdate(), 14), "hall": hall}, as_dict=True)


def _dues(hall):
	return frappe.db.sql(
		f"""select p.name, p.customer_name, p.mobile_no, p.event_date, p.hall, t.description, t.due_date,
		t.amount - t.paid_amount as due, t.status
		from `tabHall Booking Payment Term` t join `tabHall Booking` p on p.name = t.parent
		where p.docstatus < 2 and p.booking_status in %(active)s and t.status != 'Paid'
		and t.due_date <= %(to)s {_hall_cond(hall, 'p.')} order by t.due_date limit 25""",
		{"to": add_days(nowdate(), 7), "hall": hall, "active": ACTIVE}, as_dict=True)


def _heat(hall):
	start = getdate(nowdate())
	end = add_days(start, 41)
	halls = frappe.db.count("Hall", {"is_active": 1, "is_combined": 0, **({"name": hall} if hall else {})}) or 1
	shifts = _slot_shifts()
	counts = dict(frappe.db.sql(
		f"""select event_date, count(*) from `tabHall Booking` where docstatus < 2 and booking_status in %(active)s
		and event_date between %(s)s and %(e)s {_hall_cond(hall)} group by event_date""",
		{"s": start, "e": end, "hall": hall, "active": ACTIVE}))
	out = []
	d = start
	peak = get_peak_days()
	while d <= getdate(end):
		c = cint(counts.get(d))
		out.append({"date": str(d), "day": d.day, "weekday": d.strftime("%a"), "count": c,
		            "pct": min(100, flt(c / (halls * shifts) * 100, 0)), "peak": d.strftime("%A").lower() in peak})
		d += timedelta(days=1)
	return out
