"""End-to-end business scenarios for Fibersoft Hall Manager (run against a real Fibersoft ERP v15 site)."""
import frappe
from frappe.utils import add_days, nowdate, flt, getdate

from fibersoft_hall import booking_actions as A
from fibersoft_hall.utils import check_availability, find_free_slots, get_hall_rent

RESULTS = []


def ok(cond, label):
	RESULTS.append((bool(cond), label))
	print(("PASS " if cond else "FAIL ") + label)


def expect_error(fn, label, contains=None):
	try:
		fn()
	except Exception as e:
		frappe.db.rollback(save_point="sp") if False else None
		msg = str(e)
		ok(contains is None or contains.lower() in msg.lower(), f"{label} → blocked ({msg[:90]})")
		frappe.clear_messages()
		return
	ok(False, f"{label} → was NOT blocked")


def D(n):
	return add_days(nowdate(), n)


def masters():
	s = frappe.get_single("Hall Settings")
	s.buffer_minutes = 30
	s.peak_days = "Friday\nSaturday\nSunday"
	s.set("seasons", [])
	s.append("seasons", {"season_name": "Wedding Season", "from_date": D(-400), "to_date": D(-300), "uplift_percent": 10})
	s.save()

	def hall(name, seats, maxc, rates, **kw):
		if frappe.db.exists("Hall", name):
			return
		d = frappe.get_doc({"doctype": "Hall", "hall_name": name, "seating_capacity": seats, "max_capacity": maxc,
		                    "rates": [{"shift": sh, "rent": r, "peak_day_rent": p} for sh, r, p in rates], **kw})
		d.insert()

	rates = [("Lunch", 150000, 180000), ("Hi-Tea", 80000, 90000), ("Dinner", 200000, 250000), ("Full Day", 320000, 380000)]
	hall("Grand Hall", 800, 1000, rates, color="#8B5CF6")
	hall("Crystal Hall", 400, 450, rates, color="#EC4899")
	hall("Garden Lawn", 1500, 2000, rates, hall_type="Lawn", color="#10B981",
	     blackouts=[{"from_date": D(100), "to_date": D(103), "reason": "Grass renovation"}])
	hall("Grand + Crystal", 0, 1450, rates, is_combined=1,
	     components=[{"hall": "Grand Hall"}, {"hall": "Crystal Hall"}])

	# raw materials (stock) and dishes (BOM per 100 heads)
	for code, uom in (("RM-RICE", "Kg"), ("RM-CHICKEN", "Kg"), ("RM-OIL", "Litre"), ("RM-SPICE", "Kg")):
		if not frappe.db.exists("Item", code):
			frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": code.replace("RM-", "").title(),
			                "item_group": "Raw Material", "stock_uom": uom, "is_stock_item": 1}).insert()
	for code in ("DISH-BIRYANI", "DISH-QORMA", "DISH-KHEER", "DISH-NAAN"):
		if not frappe.db.exists("Item", code):
			frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": code.replace("DISH-", "").title(),
			                "item_group": "Products", "stock_uom": "Nos", "is_stock_item": 0}).insert()

	def bom(item, rows):
		if frappe.db.exists("BOM", {"item": item, "docstatus": 1}):
			return
		b = frappe.get_doc({"doctype": "BOM", "item": item, "quantity": 100, "company": "Royal Banquets",
		                    "rm_cost_as_per": "Valuation Rate",
		                    "items": [{"item_code": c, "qty": q, "rate": r} for c, q, r in rows]})
		b.insert(); b.submit()

	bom("DISH-BIRYANI", [("RM-RICE", 12, 400), ("RM-CHICKEN", 15, 800), ("RM-OIL", 3, 600), ("RM-SPICE", 0.5, 2000)])
	bom("DISH-QORMA", [("RM-CHICKEN", 10, 800), ("RM-OIL", 2, 600), ("RM-SPICE", 0.4, 2000)])

	if not frappe.db.exists("Hall Menu Package", "Silver Menu"):
		frappe.get_doc({"doctype": "Hall Menu Package", "package_name": "Silver Menu", "per_head_rate": 1800,
		                "items": [{"item": "DISH-BIRYANI", "course": "Rice", "qty_per_head": 1},
		                          {"item": "DISH-QORMA", "course": "Main Course", "qty_per_head": 1},
		                          {"item": "DISH-KHEER", "course": "Dessert", "qty_per_head": 1},
		                          {"item": "DISH-NAAN", "course": "Bread", "qty_per_head": 2}]}).insert()

	# opening kitchen stock
	if not frappe.db.exists("Stock Entry", {"remarks": "Opening kitchen stock (test)"}):
		se = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "purpose": "Material Receipt",
		                     "company": "Royal Banquets", "remarks": "Opening kitchen stock (test)",
		                     "items": [{"item_code": c, "qty": q, "t_warehouse": "Kitchen Store - RB", "basic_rate": r}
		                               for c, q, r in (("RM-RICE", 500, 400), ("RM-CHICKEN", 600, 800),
		                                               ("RM-OIL", 200, 600), ("RM-SPICE", 50, 2000))]})
		se.insert(); se.submit()
	ok(True, "masters created")


def new_booking(hall, date, shift, guests=500, customer="Ahmed Raza", **kw):
	if not frappe.db.exists("Customer", customer):
		frappe.get_doc({"doctype": "Customer", "customer_name": customer, "customer_group": "Individual",
		                "territory": "Pakistan", "mobile_no": "03001234567"}).insert()
	pkg = frappe.get_doc("Hall Menu Package", "Silver Menu")
	r = get_hall_rent(hall, shift, date)
	b = frappe.get_doc({"doctype": "Hall Booking", "customer": customer, "mobile_no": "03001234567",
	                    "event_type": "Barat", "event_date": date, "shift": shift, "hall": hall, "guests": guests,
	                    "hall_rent": r["rent"], "rent_basis": r["basis"], "menu_package": pkg.name,
	                    "package_rate": pkg.per_head_rate, "company": "Royal Banquets",
	                    "menu_items": [{"item": i.item, "course": i.course, "qty_per_head": i.qty_per_head} for i in pkg.items],
	                    **kw})
	b.insert()
	return b


def run():
	frappe.flags.mute_emails = True
	masters()
	officer = "officer@royal.test"
	if not frappe.db.exists("User", officer):
		u = frappe.get_doc({"doctype": "User", "email": officer, "first_name": "Booking", "send_welcome_email": 0})
		u.insert()
		u.add_roles("Hall Booking Officer")
	ev = D(40)

	# ---------- inquiry → booking
	inq = frappe.get_doc({"doctype": "Hall Inquiry", "customer_name": "Bilal Khan", "mobile_no": "03211112222",
	                      "event_type": "Walima", "event_date": ev, "shift": "Dinner", "preferred_hall": "Grand Hall",
	                      "expected_guests": 600, "menu_package": "Silver Menu", "source": "Facebook"}).insert()
	ok(flt(inq.estimated_amount) > 0, f"inquiry estimate {inq.estimated_amount}")
	from fibersoft_hall.marriage_hall.doctype.hall_inquiry.hall_inquiry import make_booking
	b1 = make_booking(inq.name)
	b1.insert()
	ok(b1.booking_status == "Tentative" and b1.hold_until, "inquiry mapped to tentative booking with hold")
	ok(len(b1.menu_items) == 4 and b1.per_head_rate == 1800, "menu copied from package")
	exp_total = b1.hall_rent + 600 * 1800
	ok(abs(b1.grand_total - exp_total) < 1, f"grand total {b1.grand_total} = rent + 600×1800")
	ok(len(b1.payment_schedule) == 3 and abs(sum(r.amount for r in b1.payment_schedule) - b1.grand_total) < 0.01,
	   "payment schedule built from plan and sums to total")
	ok(len(b1.checklist) == 9, "checklist populated")
	ok(frappe.db.get_value("Hall Inquiry", inq.name, "status") == "Quoted", "inquiry marked Quoted")

	# ---------- double booking prevention
	expect_error(lambda: new_booking("Grand Hall", ev, "Dinner", customer="Clash One"),
	             "same hall/date/shift as tentative hold", "clashes")
	expect_error(lambda: new_booking("Grand + Crystal", ev, "Dinner", customer="Clash Two"),
	             "combined hall while component is booked", "clashes")
	expect_error(lambda: new_booking("Grand Hall", ev, "Full Day", customer="Clash Three"),
	             "Full Day overlapping Dinner", "clashes")
	lunch = new_booking("Grand Hall", ev, "Lunch", customer="Lunch Guest", guests=300)
	ok(lunch.name, "Lunch in same hall same day allowed (no overlap)")
	tea = new_booking("Grand Hall", ev, "Hi-Tea", customer="Tea Guest", guests=200)
	ok(tea.name, "Hi-Tea 16:30 allowed after Lunch 16:00 with 30-min buffer")
	ok(new_booking("Crystal Hall", ev, "Lunch", customer="Custom Time", guests=100, custom_timing=1, from_time="16:10:00",
	               to_time="18:00:00").end_datetime, "custom timing in another hall allowed")
	expect_error(lambda: new_booking("Grand Hall", ev, "Lunch", customer="Gap", guests=100, custom_timing=1, from_time="18:40:00",
	                                 to_time="18:55:00"), "custom slot inside 30-min changeover buffer", "clashes")
	cr = new_booking("Crystal Hall", D(41), "Dinner", customer="Crystal Guest", guests=350)
	expect_error(lambda: new_booking("Grand + Crystal", D(41), "Dinner", customer="Combo"),
	             "combined hall while Crystal (component) booked", "clashes")
	combo = new_booking("Grand + Crystal", D(42), "Dinner", customer="Combo Guest", guests=1200)
	expect_error(lambda: new_booking("Crystal Hall", D(42), "Dinner", customer="Comp"),
	             "component hall while combined booked", "clashes")
	expect_error(lambda: new_booking("Garden Lawn", D(101), "Dinner", customer="Lawn"), "blackout dates", "closed")
	if not frappe.db.exists("Customer", "Big"):
		frappe.get_doc({"doctype": "Customer", "customer_name": "Big", "customer_group": "Individual", "territory": "Pakistan"}).insert()
	frappe.set_user("officer@royal.test")
	if frappe.session.user != "Administrator":
		expect_error(lambda: new_booking("Crystal Hall", D(50), "Dinner", customer="Big", guests=900),
		             "officer booking 900 guests in 450-capacity hall", "maximum capacity")
	frappe.set_user("Administrator")
	av = check_availability("Grand Hall", ev, "Dinner", guests=600)
	ok(not av["available"] and av["alternatives"]["halls"] and av["alternatives"]["dates"],
	   f"alternatives offered: halls={[h['hall'] for h in av['alternatives']['halls']]} dates={len(av['alternatives']['dates'])}")
	ok(len(find_free_slots(D(60), 500)) >= 6, "free slot finder works")

	# ---------- expired hold frees slot
	frappe.db.set_value("Hall Booking", cr.name, "hold_until", D(-1))
	from fibersoft_hall.tasks import expire_tentative_bookings
	expire_tentative_bookings()
	ok(frappe.db.get_value("Hall Booking", cr.name, "booking_status") == "Expired", "scheduler expired old hold")
	x = new_booking("Crystal Hall", D(41), "Dinner", customer="Late Comer", guests=300)
	ok(x.name, "expired hold slot rebooked")

	# ---------- advance / confirmation as a non-manager officer
	officer = "officer@royal.test"
	if not frappe.db.exists("User", officer):
		u = frappe.get_doc({"doctype": "User", "email": officer, "first_name": "Booking", "send_welcome_email": 0})
		u.insert()
		u.add_roles("Hall Booking Officer")
	frappe.set_user(officer)
	bk = frappe.get_doc("Hall Booking", b1.name)
	expect_error(lambda: bk.submit(), "confirm without minimum advance (officer)", "Minimum advance")
	pe1 = A.receive_payment(b1.name, flt(bk.advance_required), "Cash", "RCPT-1")
	bk = frappe.get_doc("Hall Booking", b1.name)
	ok(bk.paid_amount == flt(bk.advance_required) and bk.payment_status == "Advance Received",
	   f"advance received by officer via Payment Entry {pe1}")
	ok(frappe.db.get_value("Payment Entry", pe1, "hall_booking") == b1.name, "payment tagged with booking dimension")
	bk.submit()
	ok(bk.booking_status == "Confirmed", "booking confirmed after advance")
	ok(frappe.db.get_value("Hall Inquiry", inq.name, "status") == "Converted", "inquiry converted")
	ok(bk.payment_schedule[0].status == "Paid", "first instalment marked paid")
	expect_error(lambda: A.cancel_booking(b1.name, "test"), "officer cancelling confirmed booking", "Hall Manager")
	frappe.set_user("Administrator")

	# ---------- deposit
	bk = frappe.get_doc("Hall Booking", b1.name)
	bk.security_deposit = 25000
	bk.append("services", {"item": "SVC-DJ", "qty": 1, "rate": 25000})
	bk.append("services", {"item": "SVC-PHOTO", "qty": 1, "rate": 60000, "is_outsourced": 1, "supplier": None,
	                       "cost_rate": 40000})
	sup = "Lens Studio"
	if not frappe.db.exists("Supplier", sup):
		frappe.get_doc({"doctype": "Supplier", "supplier_name": sup, "supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0})}).insert()
	bk.services[-1].supplier = sup
	old_total = bk.grand_total
	bk.save()
	ok(abs(bk.grand_total - old_total - 85000) < 1, "services added after confirmation update totals")
	A.receive_deposit(b1.name, 25000, "Cash")
	bk.reload()
	ok(bk.deposit_received == 25000 and bk.deposit_status == "Held", "security deposit held (liability JE)")

	# ---------- vendor invoice for outsourced service
	pi = A.make_vendor_invoice(b1.name, bk.services[-1].name)
	pid = frappe.get_doc("Purchase Invoice", pi); pid.submit()
	ok(pid.items[0].hall_booking == b1.name, "vendor purchase invoice tagged to booking")

	# ---------- event execution + kitchen
	A.start_event(b1.name)
	ok(frappe.db.get_value("Hall Booking", b1.name, "booking_status") == "In Progress", "event started (manager early start)")
	se_name = A.make_kitchen_issue(b1.name)
	se = frappe.get_doc("Stock Entry", se_name)
	rice = next(i for i in se.items if i.item_code == "RM-RICE")
	ok(abs(rice.qty - 600 * 12 / 100) < 0.01, f"kitchen issue explodes BOM per head (rice {rice.qty} kg for 600 guests)")
	se.submit()
	ret = A.make_material_return(b1.name, [{"item_code": "RM-RICE", "qty": 5}])
	rec = A.get_kitchen_reconciliation(b1.name)
	rr = next(r for r in rec["rows"] if r["item_code"] == "RM-RICE")
	ok(rr["issued"] == 72 and rr["returned"] == 5 and rr["consumed"] == 67, f"kitchen reconciliation rice {rr}")
	A.record_expense(b1.name, "Event Direct Expenses - RB", 18000, "Cash", "Waiters wages")

	bk.reload()
	bk.inventory_items = []
	bk.append("inventory_items", {"item": "SVC-BRIDAL", "qty_issued": 100, "qty_returned": 96, "qty_damaged": 2,
	                              "damage_rate": 1500})
	bk.save()
	ok(bk.damage_amount == 4 * 1500, f"damage charges computed {bk.damage_amount} (2 broken + 2 missing)")
	A.settle_deposit(b1.name, 6000, "Cash")
	bk.reload()
	ok(bk.deposit_deducted == 6000 and bk.deposit_refunded == 19000 and bk.deposit_status == "Settled",
	   "deposit settled: 6000 kept for damages, 19000 refunded")
	A.complete_event(b1.name, 650, 5, "Excellent food")
	bk.reload()
	ok(bk.booking_status == "Completed" and bk.actual_guests == 650, "event completed with actual guests")

	# ---------- final bill
	si_name = A.make_final_invoice(b1.name)
	si = frappe.get_doc("Sales Invoice", si_name)
	cat = next(i for i in si.items if i.item_code == "HALL-CATERING")
	ok(cat.qty == 650, "catering billed on 650 actual guests")
	ok(not any(i.item_code == "HALL-DAMAGE" for i in si.items), "damages already recovered from deposit not billed twice")
	ok(abs(sum(a.allocated_amount for a in si.advances) - bk.paid_amount) < 1, "advances of this booking allocated")
	si.submit()
	bk.reload()
	ok(bk.booking_status == "Billed" and bk.sales_invoice == si_name, "booking marked Billed")
	ok(abs(bk.outstanding_amount - (si.grand_total - bk.paid_amount)) < 1, f"outstanding {bk.outstanding_amount}")
	A.receive_payment(b1.name, bk.outstanding_amount, "Cash")
	bk.reload()
	ok(bk.payment_status == "Fully Paid" and abs(bk.outstanding_amount) < 1, "balance collected → Fully Paid")
	ok(flt(frappe.db.get_value("Sales Invoice", si_name, "outstanding_amount")) < 1, "invoice outstanding cleared")

	p = A.get_profitability(b1.name)
	ok(p["total_revenue"] > 0 and p["total_cost"] > 0, f"profitability rev {p['total_revenue']} cost {p['total_cost']} margin {p['margin']:.1f}%")
	exp_cost = 40000 + 18000 + frappe.db.get_value("Stock Entry", se_name, "total_outgoing_value") - \
		frappe.db.get_value("Stock Entry", ret, "total_incoming_value")
	ok(abs(p["total_cost"] - exp_cost) < 1, f"cost = vendor + expense + net food ({exp_cost})")
	expect_error(lambda: (lambda d: (setattr(d, "hall_rent", 1), d.save()))(frappe.get_doc("Hall Booking", b1.name)),
	             "changing charges on billed booking", "can no longer")

	# ---------- cancellation with policy refund (event 45 days ahead → 50%)
	c = new_booking("Garden Lawn", D(45), "Dinner", customer="Cancel Customer", guests=800)
	A.receive_payment(c.name, 300000, "Cash")
	c.reload(); c.submit()
	prev = A.get_cancellation_preview(c.name)
	ok(prev["refund_percent"] == 50 and prev["refund_amount"] == 150000, f"cancellation preview {prev}")
	res = A.cancel_booking(c.name, "Family emergency")
	c.reload()
	ok(c.booking_status == "Cancelled" and c.refund_amount == 150000 and c.cancellation_charges == 150000,
	   "cancelled with 50% refund")
	ok(res.get("refund_entry") and frappe.db.get_value("Payment Entry", res["refund_entry"], "payment_type") == "Pay",
	   "refund paid by Payment Entry")
	ok(frappe.db.get_value("Sales Invoice", res["sales_invoice"], "outstanding_amount") == 0,
	   "cancellation charges invoice settled from advance")
	ok(c.payment_status in ("Fully Paid", "Refunded") and abs(c.outstanding_amount) < 1,
	   f"cancelled booking balances to zero (status {c.payment_status}, outstanding {c.outstanding_amount})")
	again = new_booking("Garden Lawn", D(45), "Dinner", customer="Next Customer", guests=700)
	ok(again.name, "cancelled slot can be booked again")

	# ---------- reschedule
	expect_error(lambda: A.reschedule_booking(again.name, ev, "Dinner", "Grand Hall"), "reschedule into a booked slot",
	             "Confirmed booking")
	A.reschedule_booking(again.name, D(46), "Lunch", "Garden Lawn", reprice=1, reason="Customer request")
	again.reload()
	ok(str(again.event_date) == str(getdate(D(46))) and again.shift == "Lunch", "rescheduled to free slot")

	# ---------- discount approval
	frappe.set_user(officer)
	d = frappe.get_doc("Hall Booking", tea.name)
	d.discount_percent = 25
	expect_error(lambda: d.save(), "officer giving 25% discount", "exceeds")
	frappe.set_user("Administrator")

	# ---------- tentative cancellation without payment
	A.cancel_booking(lunch.name, "Changed mind")
	ok(frappe.db.get_value("Hall Booking", lunch.name, "booking_status") == "Cancelled", "tentative cancelled")

	frappe.db.commit()
	fails = [r for r in RESULTS if not r[0]]
	print(f"\n=== {len(RESULTS) - len(fails)}/{len(RESULTS)} checks passed ===")
	for f in fails:
		print("  FAILED:", f[1])
