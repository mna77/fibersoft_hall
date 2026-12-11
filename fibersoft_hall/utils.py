"""Shared helpers: settings, slot timing, availability / double-booking engine, rent pricing."""

from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_datetime, getdate, nowdate, to_timedelta

INACTIVE_STATUSES = ("Cancelled", "Expired")
MANAGER_ROLES = ("Hall Manager", "System Manager")


def require_read(doctype="Hall Booking"):
	if not frappe.has_permission(doctype, "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)


def get_settings():
	return frappe.get_cached_doc("Hall Settings")


def is_manager(user=None):
	roles = frappe.get_roles(user or frappe.session.user)
	return any(r in roles for r in MANAGER_ROLES) or (user or frappe.session.user) == "Administrator"


def get_peak_days():
	raw = get_settings().peak_days or ""
	return {d.strip().lower() for d in raw.replace(",", "\n").splitlines() if d.strip()}


# ---------------------------------------------------------------------------- timing
def slot_datetimes(event_date, from_time, to_time):
	"""Return (start, end) datetimes. A slot ending at/before its start runs past midnight."""
	event_date = getdate(event_date)
	start = datetime.combine(event_date, datetime.min.time()) + to_timedelta(from_time)
	end = datetime.combine(event_date, datetime.min.time()) + to_timedelta(to_time)
	if end <= start:
		end += timedelta(days=1)
	return start, end


def get_shift_times(shift):
	return frappe.get_cached_value("Hall Shift", shift, ["from_time", "to_time"])


# ---------------------------------------------------------------------------- halls
def get_components(hall):
	return set(frappe.get_all("Hall Component", filters={"parent": hall, "parenttype": "Hall"}, pluck="hall"))


def get_related_halls(hall):
	"""Every hall whose bookings can clash with `hall`.

	hall itself + its component halls + any combined hall that uses this hall or one of its components.
	"""
	base = {hall} | get_components(hall)
	parents = set(
		frappe.get_all(
			"Hall Component", filters={"hall": ["in", list(base)], "parenttype": "Hall"}, pluck="parent"
		)
	)
	return sorted(base | parents)


def lock_halls(halls):
	"""Row-lock the hall records so two users cannot book the same slot at the same moment."""
	if halls:
		frappe.db.sql("select name from `tabHall` where name in %(halls)s for update", {"halls": tuple(halls)})


# ---------------------------------------------------------------------------- availability engine
def find_conflicts(hall, start, end, exclude=None, buffer_minutes=None, for_update=False):
	"""Overlapping bookings (incl. changeover buffer and combined/component halls) and closures.

	for_update=True is used when saving: a locking read always sees the latest committed rows, so a booking
	committed by another user while we waited on the hall lock is detected (REPEATABLE READ snapshots are not)."""
	lock = " for update" if for_update else ""
	if buffer_minutes is None:
		buffer_minutes = cint(get_settings().buffer_minutes)
	buf = timedelta(minutes=buffer_minutes)
	halls = get_related_halls(hall)
	start, end = get_datetime(start), get_datetime(end)

	conflicts = frappe.db.sql(
		"""
		select name, customer_name, function_title, hall, event_date, shift, start_datetime, end_datetime,
			booking_status, docstatus, guests, mobile_no
		from `tabHall Booking`
		where hall in %(halls)s
			and name != %(exclude)s
			and docstatus < 2
			and booking_status not in %(inactive)s
			and (docstatus = 1 or ifnull(hold_until, '1900-01-01') >= %(today)s)
			and start_datetime < %(end_b)s
			and end_datetime > %(start_b)s
		order by start_datetime{lock}
		""".format(lock=lock),
		{
			"halls": tuple(halls),
			"exclude": exclude or "",
			"inactive": INACTIVE_STATUSES,
			"today": nowdate(),
			"end_b": end + buf,
			"start_b": start - buf,
		},
		as_dict=True,
	)

	blackouts = frappe.db.sql(
		"""
		select parent as hall, from_date, to_date, reason
		from `tabHall Blackout`
		where parenttype = 'Hall' and parent in %(halls)s
			and from_date <= %(end_d)s and to_date >= %(start_d)s{lock}
		""".format(lock=lock),
		{"halls": tuple(halls), "start_d": start.date(), "end_d": end.date()},
		as_dict=True,
	)
	return conflicts, blackouts


def describe_conflict(c):
	kind = _("Confirmed booking") if c.docstatus == 1 else _("Tentative hold")
	return _("{0} {1} — {2} ({3}, {4} to {5})").format(
		kind,
		c.name,
		c.customer_name or "",
		c.hall,
		get_datetime(c.start_datetime).strftime("%d-%m-%Y %H:%M"),
		get_datetime(c.end_datetime).strftime("%H:%M"),
	)


@frappe.whitelist()
def check_availability(hall, event_date, shift=None, from_time=None, to_time=None, exclude=None, guests=0,
                       with_alternatives=1):
	"""Availability for one slot plus smart alternatives (other halls, shifts and dates)."""
	require_read()
	if not (from_time and to_time):
		if not shift:
			frappe.throw(_("Shift or start/end time is required"))
		from_time, to_time = get_shift_times(shift)
	start, end = slot_datetimes(event_date, from_time, to_time)
	conflicts, blackouts = find_conflicts(hall, start, end, exclude)
	out = {
		"available": not conflicts and not blackouts,
		"conflicts": [dict(c, label=describe_conflict(c)) for c in conflicts],
		"blackouts": blackouts,
		"start": start,
		"end": end,
	}
	if cint(with_alternatives) and not out["available"]:
		out["alternatives"] = get_alternatives(hall, event_date, shift, cint(guests), exclude)
	return out


def get_alternatives(hall, event_date, shift, guests=0, exclude=None):
	alt = {"halls": [], "shifts": [], "dates": []}
	shifts = frappe.get_all("Hall Shift", filters={"is_active": 1}, fields=["name", "from_time", "to_time"],
	                        order_by="sort_order asc, from_time asc")
	shift_map = {s.name: s for s in shifts}
	cur = shift_map.get(shift)

	if cur:
		start, end = slot_datetimes(event_date, cur.from_time, cur.to_time)
		for h in frappe.get_all("Hall", filters={"is_active": 1, "name": ["!=", hall]},
		                        fields=["name", "seating_capacity", "max_capacity"], order_by="seating_capacity desc"):
			cap = h.max_capacity or h.seating_capacity
			if guests and cap and cap < guests:
				continue
			c, b = find_conflicts(h.name, start, end, exclude)
			if not c and not b:
				alt["halls"].append({"hall": h.name, "seating_capacity": h.seating_capacity})

	for s in shifts:
		if s.name == shift:
			continue
		start, end = slot_datetimes(event_date, s.from_time, s.to_time)
		c, b = find_conflicts(hall, start, end, exclude)
		if not c and not b:
			alt["shifts"].append({"shift": s.name, "from_time": str(s.from_time), "to_time": str(s.to_time)})

	if cur:
		d = getdate(event_date)
		for i in range(1, 61):
			if len(alt["dates"]) >= 6:
				break
			for nd in (add_days(d, i), add_days(d, -i)):
				if getdate(nd) < getdate(nowdate()):
					continue
				start, end = slot_datetimes(nd, cur.from_time, cur.to_time)
				c, b = find_conflicts(hall, start, end, exclude)
				if not c and not b:
					alt["dates"].append({"date": str(nd), "weekday": getdate(nd).strftime("%A")})
		alt["dates"] = sorted(alt["dates"], key=lambda x: abs((getdate(x["date"]) - d).days))[:6]
	return alt


@frappe.whitelist()
def find_free_slots(event_date, guests=0):
	"""All free hall × shift combinations on a date that can seat the guests."""
	require_read()
	guests = cint(guests)
	out = []
	shifts = frappe.get_all("Hall Shift", filters={"is_active": 1}, fields=["name", "from_time", "to_time"],
	                        order_by="sort_order asc, from_time asc")
	halls = frappe.get_all("Hall", filters={"is_active": 1}, fields=["name", "seating_capacity", "max_capacity"],
	                       order_by="seating_capacity asc")
	for h in halls:
		cap = h.max_capacity or h.seating_capacity
		if guests and cap and cap < guests:
			continue
		for s in shifts:
			start, end = slot_datetimes(event_date, s.from_time, s.to_time)
			c, b = find_conflicts(h.name, start, end)
			if not c and not b:
				rent = get_hall_rent(h.name, s.name, event_date)
				out.append({"hall": h.name, "shift": s.name, "seating_capacity": h.seating_capacity,
				            "rent": rent["rent"], "basis": rent["basis"]})
	return out


# ---------------------------------------------------------------------------- pricing
@frappe.whitelist()
def get_hall_rent(hall, shift, event_date):
	"""Rent for a hall/shift/date: shift rate, peak weekday rate, then season uplift."""
	require_read("Hall")
	row = frappe.db.get_value("Hall Shift Rate", {"parent": hall, "parenttype": "Hall", "shift": shift},
	                          ["rent", "peak_day_rent"], as_dict=True)
	if not row:
		return {"rent": 0, "basis": _("No rent defined for this shift on the hall")}
	d = getdate(event_date)
	weekday = d.strftime("%A")
	rent, basis = flt(row.rent), [_("Normal day")]
	if weekday.lower() in get_peak_days() and flt(row.peak_day_rent):
		rent, basis = flt(row.peak_day_rent), [_("Peak day ({0})").format(weekday)]
	for s in get_settings().seasons or []:
		if s.from_date and s.to_date and getdate(s.from_date) <= d <= getdate(s.to_date) and flt(s.uplift_percent):
			rent = rent * (1 + flt(s.uplift_percent) / 100.0)
			basis.append(_("{0} {1:+g}%").format(s.season_name, flt(s.uplift_percent)))
			break
	return {"rent": flt(rent, 2), "basis": " · ".join(basis)}


def get_tax_rate(template):
	"""Approximate tax for display: sum of percentage rows on net total + fixed amounts."""
	if not template:
		return 0.0, 0.0
	rows = frappe.get_all("Sales Taxes and Charges", filters={"parent": template,
	                      "parenttype": "Sales Taxes and Charges Template"},
	                      fields=["charge_type", "rate", "tax_amount", "included_in_print_rate"])
	pct = sum(flt(r.rate) for r in rows if r.charge_type == "On Net Total" and not r.included_in_print_rate)
	fixed = sum(flt(r.tax_amount) for r in rows if r.charge_type == "Actual")
	return pct, fixed


# ---------------------------------------------------------------------------- accounts
def get_mode_account(mode_of_payment, company):
	acc = frappe.db.get_value("Mode of Payment Account", {"parent": mode_of_payment, "company": company},
	                          "default_account")
	if not acc:
		frappe.throw(_("Set a default account for Mode of Payment {0} in company {1}").format(
			frappe.bold(mode_of_payment), company))
	return acc


def get_party_account(customer, company):
	"""Receivable account: customer → customer group → company default (no user-level account permission check;
	the calling action has already validated permission on the booking)."""
	acc = frappe.db.get_value("Party Account", {"parenttype": "Customer", "parent": customer, "company": company}, "account")
	if not acc:
		group = frappe.db.get_value("Customer", customer, "customer_group")
		acc = frappe.db.get_value("Party Account", {"parenttype": "Customer Group", "parent": group, "company": company},
		                          "account")
	acc = acc or frappe.get_cached_value("Company", company, "default_receivable_account")
	if not acc:
		frappe.throw(_("Set a Default Receivable Account in company {0}").format(company))
	return acc


def fmt_money(value, company=None):
	from frappe.utils import fmt_money as _fm

	currency = frappe.get_cached_value("Company", company, "default_currency") if company else None
	return _fm(value, currency=currency)


@frappe.whitelist()
def get_tax_info(template=None):
	require_read()
	pct, fixed = get_tax_rate(template)
	return {"percent": pct, "fixed": fixed}


@frappe.whitelist()
def get_service_rate(item):
	"""Selling rate of a service item from the default selling price list."""
	require_read()
	pl = frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
	rate = frappe.db.get_value("Item Price", {"item_code": item, "price_list": pl, "selling": 1}, "price_list_rate")
	if rate is None:
		rate = frappe.db.get_value("Item", item, "standard_rate")
	last_cost = frappe.db.sql(
		"""select pii.rate from `tabPurchase Invoice Item` pii join `tabPurchase Invoice` pi on pi.name = pii.parent
		where pi.docstatus = 1 and pii.item_code = %s order by pi.posting_date desc limit 1""", item)
	return {"rate": flt(rate), "last_cost": flt(last_cost[0][0]) if last_cost else 0}
