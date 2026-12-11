"""Reports, dashboards, planner, print formats, scheduler jobs and permission checks."""
import json

import frappe
from frappe.utils import add_days, nowdate

from fibersoft_hall.scenarios.scenario import ok, expect_error, RESULTS, D


# platform brand names that must never reach the user interface (built so the words don't appear in source)
FORBIDDEN = ("ERP" + "Next", "Fra" + "ppe")


def run_report(name, filters):
	from frappe.desk.query_report import run
	r = run(name, filters=filters, ignore_prepared_report=True)
	return r


def run():
	frappe.flags.mute_emails = True
	f = {"from_date": add_days(nowdate(), -30), "to_date": add_days(nowdate(), 120)}
	for name, flt_ in (("Hall Booking Register", f), ("Hall Booking Outstanding", {}), ("Hall Occupancy", f),
	                   ("Hall Event Profitability", dict(f, include_cancelled=1)), ("Hall Inquiry Analysis", f),
	                   ("Hall Kitchen Requirement", dict(f, include_tentative=1))):
		r = run_report(name, flt_)
		ok(isinstance(r.get("result"), list), f"report {name}: {len(r['result'])} rows")
	for g in ("Event Type", "Handled By", "Month", "Lost Reason", "Preferred Hall"):
		r = run_report("Hall Inquiry Analysis", dict(f, group_by=g))
		ok(isinstance(r.get("result"), list), f"inquiry analysis grouped by {g}")

	prof = run_report("Hall Event Profitability", dict(f, include_cancelled=1))["result"]
	billed = [r for r in prof if r.get("booking_status") == "Billed"]
	ok(billed and billed[0]["food_cost"] > 0 and billed[0]["vendor_cost"] == 40000 and billed[0]["other_cost"] == 18000,
	   f"profitability split food/vendor/other {billed[0]['food_cost'] if billed else ''}")
	canc = [r for r in prof if r.get("booking_status") == "Cancelled" and r["revenue"]]
	ok(canc and canc[0]["revenue"] == 150000, "cancellation charges counted as income")

	kr = run_report("Hall Kitchen Requirement", dict(f, include_tentative=1))["result"]
	ok(any(r["item_code"] == "RM-CHICKEN" for r in kr), f"kitchen requirement lists materials ({len(kr)})")
	from fibersoft_hall.marriage_hall.report.hall_kitchen_requirement.hall_kitchen_requirement import make_material_request
	big = dict(f, include_tentative=1)
	# create a shortage: huge booking
	try:
		mr = make_material_request(json.dumps(big))
		ok(frappe.db.exists("Material Request", mr), f"purchase request for shortages {mr}")
	except frappe.ValidationError as e:
		ok("No shortages" in str(e), f"no shortages → clear message ({type(e).__name__}: {str(e)[:120]})")

	from fibersoft_hall.planner import get_dashboard_data, get_planner_data, get_calendar_events
	for p in ("This Month", "Last Month", "This Quarter", "This Year", "Next 3 Months"):
		d = get_dashboard_data(p)
		ok("kpis" in d and len(d["monthly"]) == 12 and len(d["heat"]) == 42, f"dashboard {p}: bookings={d['kpis']['bookings']['value']}")
	d = get_dashboard_data("Custom", add_days(nowdate(), 30), add_days(nowdate(), 60), "Grand Hall")
	ok(d["kpis"]["bookings"]["value"] >= 1 and all(x["hall"] == "Grand Hall" for x in d["upcoming"]), "dashboard hall filter")
	ok(d["kpis"]["profit"]["revenue"] > 0, f"dashboard ledger profit {d['kpis']['profit']}")
	pd = get_planner_data(add_days(nowdate(), 35), add_days(nowdate(), 50))
	ok(pd["bookings"] and pd["halls"] and len(pd["days"]) == 16 and "Grand + Crystal" in pd["components"], "planner data")
	ev = get_calendar_events(add_days(nowdate(), 30), add_days(nowdate(), 60))
	ok(len(ev) >= 3 and ev[0].get("color"), f"calendar events {len(ev)}")

	# print formats render
	b = frappe.get_all("Hall Booking", filters={"booking_status": "Billed"}, pluck="name")[0]
	for fmt, dt, name in (("Hall Booking Contract", "Hall Booking", b), ("Hall Function Sheet", "Hall Booking", b),
	                      ("Hall Payment Receipt", "Payment Entry", frappe.get_all("Payment Entry", filters={"hall_booking": b}, pluck="name")[0]),
	                      ("Hall Final Bill", "Sales Invoice", frappe.db.get_value("Hall Booking", b, "sales_invoice"))):
		pf = frappe.get_doc("Print Format", fmt)
		html = frappe.render_template(pf.html, {"doc": frappe.get_doc(dt, name)})
		ok(len(html) > 2000 and "Traceback" not in html and not any(w in html for w in FORBIDDEN),
		   f"print format {fmt} renders ({len(html)} chars)")
	tent = frappe.get_all("Hall Booking", filters={"docstatus": 0, "booking_status": "Tentative"}, pluck="name")
	if tent:
		html = frappe.render_template(frappe.db.get_value("Print Format", "Hall Booking Contract", "html"),
		                              {"doc": frappe.get_doc("Hall Booking", tent[0])})
		ok("Slot held until" in html, "draft contract shows hold date")

	# menu cost analysis & setup status
	from fibersoft_hall.marriage_hall.doctype.hall_menu_package.hall_menu_package import get_cost_analysis
	c = get_cost_analysis("Silver Menu")
	ok(c["food_cost"] > 0 and 0 < c["margin_percent"] < 100, f"menu cost/head {c['food_cost']:.2f}, margin {c['margin_percent']:.1f}%")
	from fibersoft_hall.marriage_hall.doctype.hall_settings.hall_settings import get_setup_status
	st = get_setup_status()
	ok(all(x["ok"] for x in st), f"setup checklist all green {[x['label'] for x in st if not x['ok']]}")

	# inquiry follow ups & lost
	from fibersoft_hall.marriage_hall.doctype.hall_inquiry.hall_inquiry import add_follow_up, mark_lost
	q = frappe.get_doc({"doctype": "Hall Inquiry", "customer_name": "Sana Tariq", "mobile_no": "03335556666",
	                    "event_type": "Mehndi", "event_date": D(70), "shift": "Dinner", "expected_guests": 300,
	                    "next_follow_up": nowdate()}).insert()
	from fibersoft_hall.tasks import create_follow_up_todos, send_event_reminders, refresh_payment_schedules
	create_follow_up_todos()
	ok(frappe.db.exists("ToDo", {"reference_name": q.name, "status": "Open"}), "follow-up ToDo created by scheduler")
	add_follow_up(q.name, "Shared menu, will visit Sunday", "Call", D(3), "Quoted")
	q.reload()
	ok(q.status == "Quoted" and str(q.next_follow_up) == str(frappe.utils.getdate(D(3))) and
	   not frappe.db.exists("ToDo", {"reference_name": q.name, "status": "Open"}), "follow-up logged, ToDo closed")
	mark_lost(q.name, "Price Too High", "Went to cheaper venue")
	ok(frappe.db.get_value("Hall Inquiry", q.name, "status") == "Lost", "inquiry marked lost")
	expect_error(lambda: frappe.get_doc({"doctype": "Hall Inquiry", "customer_name": "x", "mobile_no": "0300",
	                                      "status": "Lost"}).insert(), "lost without reason", "lost reason")

	send_event_reminders()
	refresh_payment_schedules()
	ok(True, "reminder and schedule jobs ran")

	# settings validation
	s = frappe.get_doc("Hall Settings")
	s.payment_plan[0].percent = 40
	expect_error(lambda: s.save(), "payment plan not totalling 100%", "100%")

	# hall validation
	expect_error(lambda: frappe.get_doc({"doctype": "Hall", "hall_name": "Bad Combo", "seating_capacity": 10,
	                                      "is_combined": 1, "components": [{"hall": "Grand Hall"}]}).insert(),
	             "combined hall with one component", "at least two")

	# permissions: kitchen supervisor can read bookings but not cancel
	ks = "kitchen@royal.test"
	if not frappe.db.exists("User", ks):
		u = frappe.get_doc({"doctype": "User", "email": ks, "first_name": "Chef", "send_welcome_email": 0}).insert()
		u.add_roles("Kitchen Supervisor")
	frappe.set_user(ks)
	ok(frappe.has_permission("Hall Booking", "read"), "kitchen supervisor reads bookings")
	ok(not frappe.has_permission("Hall Booking", "create"), "kitchen supervisor cannot create bookings")
	ok(not frappe.has_permission("Hall Booking", "cancel"), "kitchen supervisor cannot cancel")
	frappe.set_user("Administrator")

	# no forbidden words anywhere in the app's user-facing files
	import os, re
	bad = []
	for root, _d, files in os.walk(frappe.get_app_path("fibersoft_hall")):
		for fn in files:
			if fn.endswith((".js", ".json", ".html", ".css")):
				txt = open(os.path.join(root, fn)).read()
				if any(re.search(w + r"(?!\.)", txt) for w in FORBIDDEN):
					bad.append(fn)
	ok(not bad, f"no platform brand names in UI files {sorted(set(bad))[:5]}")

	frappe.db.commit()
	fails = [r for r in RESULTS if not r[0]]
	print(f"\n=== {len(RESULTS) - len(fails)}/{len(RESULTS)} checks passed ===")
	for x in fails:
		print("  FAILED:", x[1])
