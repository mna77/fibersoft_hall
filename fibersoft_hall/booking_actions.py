"""Whitelisted actions on a Hall Booking: payments, deposits, event execution, billing,
cancellation & refunds, rescheduling, kitchen stock and expenses.

Every action creates standard accounting / stock documents (Payment Entry, Journal Entry,
Sales Invoice, Stock Entry, Purchase Invoice) tagged with the "Hall Booking" accounting
dimension, so the general ledger is the single source of truth for event profitability.
"""

import json
from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate, now_datetime, nowdate

from fibersoft_hall.marriage_hall.doctype.hall_booking.hall_booking import refresh_booking
from fibersoft_hall.utils import (
	find_conflicts,
	get_hall_rent,
	get_mode_account,
	get_party_account,
	get_related_halls,
	get_settings,
	get_shift_times,
	is_manager,
	lock_halls,
	slot_datetimes,
	describe_conflict,
)


@contextmanager
def _posting_as_system():
	"""Booking staff may not hold accounting roles; once permission on the booking is verified the app
	posts the standard document itself and then records the real user as its owner."""
	user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		yield user
	finally:
		frappe.set_user(user)


def _insert(doc, submit=True):
	with _posting_as_system() as user:
		doc.flags.ignore_permissions = True
		doc.insert()
		if submit:
			doc.submit()
	if user != "Administrator":
		frappe.db.set_value(doc.doctype, doc.name, "owner", user, update_modified=False)
	return doc.name


def _get_booking(name, ptype="write"):
	doc = frappe.get_doc("Hall Booking", name)
	doc.check_permission(ptype)
	return doc


def _require_manager(action):
	if not is_manager():
		frappe.throw(_("Only a Hall Manager can {0}").format(action), frappe.PermissionError)


def _require_setting(settings, field, label):
	if not settings.get(field):
		frappe.throw(_("Set {0} in Hall Settings first").format(frappe.bold(label)))
	return settings.get(field)


def _account_currency(account):
	return frappe.get_cached_value("Account", account, "account_currency")


# ---------------------------------------------------------------------------- payments
@frappe.whitelist()
def receive_payment(booking, amount, mode_of_payment=None, reference_no=None, reference_date=None,
                    posting_date=None, remarks=None):
	doc = _get_booking(booking)
	amount = flt(amount)
	if amount <= 0:
		frappe.throw(_("Amount must be greater than zero"))
	if doc.booking_status in ("Cancelled", "Expired"):
		frappe.throw(_("Cannot receive payment on a {0} booking").format(doc.booking_status))
	settings = get_settings()
	mode_of_payment = mode_of_payment or _require_setting(settings, "default_mode_of_payment", "Default Mode of Payment")
	paid_to = get_mode_account(mode_of_payment, doc.company)
	paid_from = get_party_account(doc.customer, doc.company)
	posting_date = posting_date or nowdate()

	pe = frappe.new_doc("Payment Entry")
	pe.update({
		"payment_type": "Receive",
		"company": doc.company,
		"posting_date": posting_date,
		"mode_of_payment": mode_of_payment,
		"party_type": "Customer",
		"party": doc.customer,
		"party_name": doc.customer_name,
		"paid_from": paid_from,
		"paid_from_account_currency": _account_currency(paid_from),
		"paid_to": paid_to,
		"paid_to_account_currency": _account_currency(paid_to),
		"paid_amount": amount,
		"received_amount": amount,
		"source_exchange_rate": 1,
		"target_exchange_rate": 1,
		"reference_no": reference_no or doc.name,
		"reference_date": reference_date or posting_date,
		"cost_center": doc.cost_center,
		"hall_booking": doc.name,
		"remarks": remarks or _("Payment for {0} — {1} on {2} at {3}").format(
			doc.name, doc.event_type, frappe.format_value(doc.event_date, {"fieldtype": "Date"}), doc.hall),
	})
	if doc.sales_invoice and frappe.db.get_value("Sales Invoice", doc.sales_invoice, "outstanding_amount") > 0:
		outstanding = flt(frappe.db.get_value("Sales Invoice", doc.sales_invoice, "outstanding_amount"))
		pe.append("references", {
			"reference_doctype": "Sales Invoice",
			"reference_name": doc.sales_invoice,
			"allocated_amount": min(amount, outstanding),
		})
	_insert(pe)
	refresh_booking(doc.name)
	return pe.name


@frappe.whitelist()
def receive_deposit(booking, amount, mode_of_payment=None, reference_no=None, posting_date=None):
	doc = _get_booking(booking)
	settings = get_settings()
	deposit_acc = _require_setting(settings, "security_deposit_account", "Security Deposit Account")
	mode_of_payment = mode_of_payment or _require_setting(settings, "default_mode_of_payment", "Default Mode of Payment")
	amount = flt(amount)
	if amount <= 0:
		frappe.throw(_("Amount must be greater than zero"))
	cash = get_mode_account(mode_of_payment, doc.company)
	je = _make_je(doc, posting_date, _("Security deposit received for {0}").format(doc.name), [
		{"account": cash, "debit_in_account_currency": amount},
		{"account": deposit_acc, "credit_in_account_currency": amount},
	], reference_no)
	refresh_booking(doc.name)
	return je


@frappe.whitelist()
def settle_deposit(booking, deduction=0, mode_of_payment=None, posting_date=None, remarks=None):
	"""Refund the security deposit, keeping `deduction` as damage recovery income."""
	doc = _get_booking(booking)
	settings = get_settings()
	deposit_acc = _require_setting(settings, "security_deposit_account", "Security Deposit Account")
	held = flt(doc.deposit_received) - flt(doc.deposit_refunded) - flt(doc.deposit_deducted)
	if held <= 0:
		frappe.throw(_("No security deposit is held for this booking"))
	deduction = flt(deduction)
	if deduction < 0 or deduction > held + 0.001:
		frappe.throw(_("Deduction must be between 0 and the held deposit {0}").format(held))
	refund = flt(held - deduction, 2)
	rows = [{"account": deposit_acc, "debit_in_account_currency": held}]
	if refund:
		mode_of_payment = mode_of_payment or _require_setting(settings, "default_mode_of_payment",
		                                                      "Default Mode of Payment")
		rows.append({"account": get_mode_account(mode_of_payment, doc.company), "credit_in_account_currency": refund})
	if deduction:
		dmg = _require_setting(settings, "damage_income_account", "Damage Recovery Income Account")
		rows.append({"account": dmg, "credit_in_account_currency": deduction})
	je = _make_je(doc, posting_date, remarks or _("Security deposit settled for {0}: refund {1}, deducted {2}").format(
		doc.name, refund, deduction), rows)
	refresh_booking(doc.name)
	return je


def _make_je(doc, posting_date, remark, rows, reference_no=None):
	je = frappe.new_doc("Journal Entry")
	je.update({
		"voucher_type": "Journal Entry",
		"company": doc.company,
		"posting_date": posting_date or nowdate(),
		"user_remark": remark,
		"cheque_no": reference_no or doc.name,
		"cheque_date": posting_date or nowdate(),
	})
	for r in rows:
		r.update({"cost_center": doc.cost_center, "hall_booking": doc.name})
		je.append("accounts", r)
	return _insert(je)


@frappe.whitelist()
def record_expense(booking, expense_account, amount, mode_of_payment=None, remarks=None, posting_date=None):
	"""Direct event expense (staff wages, fuel, cleaning...) charged to the booking."""
	doc = _get_booking(booking)
	amount = flt(amount)
	if amount <= 0:
		frappe.throw(_("Amount must be greater than zero"))
	if frappe.get_cached_value("Account", expense_account, "root_type") != "Expense":
		frappe.throw(_("{0} is not an expense account").format(expense_account))
	settings = get_settings()
	mode_of_payment = mode_of_payment or _require_setting(settings, "default_mode_of_payment", "Default Mode of Payment")
	cash = get_mode_account(mode_of_payment, doc.company)
	return _make_je(doc, posting_date, remarks or _("Event expense for {0}").format(doc.name), [
		{"account": expense_account, "debit_in_account_currency": amount},
		{"account": cash, "credit_in_account_currency": amount},
	])


# ---------------------------------------------------------------------------- event execution
@frappe.whitelist()
def start_event(booking):
	doc = _get_booking(booking)
	if doc.docstatus != 1 or doc.booking_status != "Confirmed":
		frappe.throw(_("Only a confirmed booking can be started"))
	if getdate(doc.event_date) > getdate(nowdate()) and not is_manager():
		frappe.throw(_("The event is on {0}; it can be started on the event day").format(
			frappe.format_value(doc.event_date, {"fieldtype": "Date"})))
	doc.db_set({"booking_status": "In Progress", "event_started_on": now_datetime()})
	doc.add_comment("Info", _("Event started"))
	return "In Progress"


@frappe.whitelist()
def complete_event(booking, actual_guests=None, feedback_rating=None, feedback=None):
	doc = _get_booking(booking)
	if doc.docstatus != 1 or doc.booking_status not in ("Confirmed", "In Progress"):
		frappe.throw(_("Only a confirmed or running event can be completed"))
	doc.booking_status = "Completed"
	doc.completed_on = now_datetime()
	doc.event_started_on = doc.event_started_on or doc.completed_on
	if actual_guests is not None and str(actual_guests) != "":
		doc.actual_guests = cint(actual_guests)
	if feedback_rating:
		doc.feedback_rating = flt(feedback_rating)
	if feedback:
		doc.feedback = feedback
	doc.flags.ignore_validate_update_after_submit = True
	doc.save()
	return "Completed"


# ---------------------------------------------------------------------------- billing
def _billable_guests(doc, settings):
	actual = cint(doc.actual_guests)
	if not actual:
		return cint(doc.guests)
	return max(actual, cint(doc.guests)) if cint(settings.bill_minimum_guarantee) else actual


def _allocate_booking_advances(si, booking):
	"""Pull only this booking's unallocated advances into the invoice."""
	si.set("advances", [])
	entries = si.get_advance_entries()
	remaining = flt(si.rounded_total or si.grand_total)
	for e in entries:
		if remaining <= 0:
			break
		if e.reference_type != "Payment Entry":
			continue
		if frappe.db.get_value("Payment Entry", e.reference_name, "hall_booking") != booking:
			continue
		alloc = min(flt(e.amount), remaining)
		remaining -= alloc
		si.append("advances", {
			"doctype": "Sales Invoice Advance",
			"reference_type": e.reference_type,
			"reference_name": e.reference_name,
			"reference_row": e.reference_row,
			"remarks": e.remarks,
			"advance_amount": flt(e.amount),
			"allocated_amount": alloc,
			"ref_exchange_rate": flt(e.exchange_rate) or 1,
		})


def _new_invoice(doc, settings):
	si = frappe.new_doc("Sales Invoice")
	si.update({
		"customer": doc.customer,
		"company": doc.company,
		"posting_date": nowdate(),
		"set_posting_time": 1,
		"due_date": max(getdate(nowdate()), getdate(doc.event_date)),
		"cost_center": doc.cost_center,
		"hall_booking": doc.name,
		"remarks": _("{0} at {1} on {2} ({3})").format(doc.event_type, doc.hall,
		                                               frappe.format_value(doc.event_date, {"fieldtype": "Date"}), doc.shift),
	})
	return si


def _add_item(si, doc, item_code, qty, rate, description=None):
	si.append("items", {
		"item_code": item_code,
		"qty": qty,
		"rate": rate,
		"price_list_rate": rate,
		"description": description,
		"cost_center": doc.cost_center,
		"hall_booking": doc.name,
	})


def _finalise_invoice(si, doc, taxes_template=None):
	if taxes_template:
		si.taxes_and_charges = taxes_template
		from erpnext.controllers.accounts_controller import get_taxes_and_charges

		si.set("taxes", [])
		for t in get_taxes_and_charges("Sales Taxes and Charges Template", taxes_template) or []:
			si.append("taxes", t)
	si.set_missing_values()
	for row in si.items:  # set_missing_values may reset price fields from the price list
		row.hall_booking = doc.name
	si.calculate_taxes_and_totals()
	_allocate_booking_advances(si, doc.name)
	si.calculate_taxes_and_totals()


@frappe.whitelist()
def make_final_invoice(booking):
	doc = _get_booking(booking)
	if not (frappe.has_permission("Sales Invoice", "create") or is_manager()):
		frappe.throw(_("You need permission to create Sales Invoices"), frappe.PermissionError)
	if doc.docstatus != 1 or doc.booking_status not in ("Confirmed", "In Progress", "Completed"):
		frappe.throw(_("Final bill can be made for a confirmed or completed booking"))
	existing = frappe.db.get_value("Sales Invoice", {"hall_booking": doc.name, "docstatus": ["<", 2]}, "name")
	if existing:
		frappe.throw(_("Invoice {0} already exists for this booking").format(
			frappe.utils.get_link_to_form("Sales Invoice", existing)))
	settings = get_settings()
	rent_item = _require_setting(settings, "hall_rent_item", "Hall Rent Item")
	food_item = _require_setting(settings, "catering_item", "Catering Item")

	si = _new_invoice(doc, settings)
	date_str = frappe.format_value(doc.event_date, {"fieldtype": "Date"})
	if flt(doc.hall_rent):
		_add_item(si, doc, rent_item, 1, doc.hall_rent,
		          _("Hall rent — {0}, {1}, {2} shift ({3})").format(doc.hall, date_str, doc.shift, doc.rent_basis or ""))
	guests = _billable_guests(doc, settings)
	if flt(doc.per_head_rate) and guests:
		menu = ", ".join(m.item_name or m.item for m in doc.menu_items)
		desc = _("Catering — {0}: {1} guests × {2}/head").format(doc.menu_package or _("Custom menu"), guests,
		                                                          flt(doc.per_head_rate))
		if cint(doc.actual_guests) and cint(doc.actual_guests) != cint(doc.guests):
			desc += _(" (booked {0}, actual {1})").format(doc.guests, doc.actual_guests)
		if menu:
			desc += "<br><small>" + frappe.utils.escape_html(menu) + "</small>"
		_add_item(si, doc, food_item, guests, doc.per_head_rate, desc)
	for s in doc.services:
		if flt(s.amount):
			_add_item(si, doc, s.item, s.qty, s.rate, s.description or s.item_name)
	damages = flt(doc.damage_amount) - flt(doc.deposit_deducted)
	if damages > 0:
		dmg_item = _require_setting(settings, "damage_item", "Damage Charges Item")
		lines = ", ".join(f"{d.item_name or d.item}: {flt(d.qty_damaged) + flt(d.qty_short):g}"
		                  for d in doc.inventory_items if flt(d.damage_amount))
		_add_item(si, doc, dmg_item, 1, damages, _("Damaged / missing items — {0}").format(lines))
	if not si.items:
		frappe.throw(_("Nothing to bill on this booking"))
	if flt(doc.discount_amount):
		si.apply_discount_on = "Net Total"
		si.discount_amount = flt(doc.discount_amount)
	with _posting_as_system():
		_finalise_invoice(si, doc, doc.taxes_and_charges)
	return _insert(si, submit=False)


# ---------------------------------------------------------------------------- cancellation & refunds
@frappe.whitelist()
def get_cancellation_preview(booking):
	doc = _get_booking(booking, "read")
	return _cancellation_terms(doc)


def _cancellation_terms(doc):
	settings = get_settings()
	days = date_diff(doc.event_date, nowdate())
	net_paid = flt(doc.paid_amount) - flt(doc.refunded_amount)
	pct = 0
	for slab in sorted(settings.cancellation_slabs or [], key=lambda s: cint(s.days_before_event), reverse=True):
		if days >= cint(slab.days_before_event):
			pct = flt(slab.refund_percent)
			break
	if not settings.cancellation_slabs:
		pct = 100
	refund = flt(net_paid * pct / 100, 2)
	return {
		"days_before_event": days,
		"net_paid": net_paid,
		"refund_percent": pct,
		"refund_amount": refund,
		"cancellation_charges": flt(net_paid - refund, 2),
		"deposit_held": flt(doc.deposit_received) - flt(doc.deposit_refunded) - flt(doc.deposit_deducted),
	}


@frappe.whitelist()
def cancel_booking(booking, reason, refund_amount=None, mode_of_payment=None):
	"""Cancel with policy-based refund. Forfeited advance is booked as cancellation income;
	the refund is paid back with a Payment Entry; any security deposit is returned in full."""
	doc = _get_booking(booking)
	if doc.booking_status in ("Cancelled", "Billed", "Completed"):
		frappe.throw(_("A {0} booking cannot be cancelled").format(doc.booking_status))
	if not reason:
		frappe.throw(_("Cancellation reason is required"))
	if doc.docstatus == 1:
		_require_manager(_("cancel a confirmed booking"))

	terms = _cancellation_terms(doc)
	refund = terms["refund_amount"]
	if refund_amount is not None and str(refund_amount) != "" and flt(refund_amount) != refund:
		_require_manager(_("override the policy refund"))
		refund = flt(refund_amount)
	if refund < 0 or refund > terms["net_paid"] + 0.001:
		frappe.throw(_("Refund must be between 0 and the amount paid ({0})").format(terms["net_paid"]))
	charges = flt(terms["net_paid"] - refund, 2)
	settings = get_settings()
	created = {}

	if charges > 0:
		item = _require_setting(settings, "cancellation_item", "Cancellation Charges Item")
		si = _new_invoice(doc, settings)
		_add_item(si, doc, item, 1, charges, _("Cancellation charges — {0} cancelled {1} days before the event ({2}% refunded)")
		          .format(doc.name, terms["days_before_event"], flt(terms["refund_percent"])))
		with _posting_as_system():
			_finalise_invoice(si, doc, None)
		_insert(si)
		created["sales_invoice"] = si.name
		doc.db_set("sales_invoice", si.name)

	if refund > 0:
		created["refund_entry"] = _make_refund(doc, refund, mode_of_payment, reason)

	held = terms["deposit_held"]
	if held > 0:
		created["deposit_refund"] = settle_deposit(doc.name, 0, mode_of_payment,
		                                           remarks=_("Deposit returned on cancellation of {0}").format(doc.name))

	doc.db_set({
		"booking_status": "Cancelled",
		"cancellation_date": nowdate(),
		"cancellation_reason": reason,
		"refund_percent": terms["refund_percent"],
		"refund_amount": refund,
		"cancellation_charges": charges,
		"hold_until": None,
	})
	doc.add_comment("Info", _("Booking cancelled: {0}. Refund {1}, charges {2}.").format(reason, refund, charges))
	if doc.inquiry:
		frappe.db.set_value("Hall Inquiry", doc.inquiry, {"status": "Lost", "lost_reason": "Event Cancelled"})
	refresh_booking(doc.name)
	return created


def _make_refund(doc, amount, mode_of_payment, reason):
	settings = get_settings()
	mode_of_payment = mode_of_payment or _require_setting(settings, "default_mode_of_payment", "Default Mode of Payment")
	paid_from = get_mode_account(mode_of_payment, doc.company)
	paid_to = get_party_account(doc.customer, doc.company)
	pe = frappe.new_doc("Payment Entry")
	pe.update({
		"payment_type": "Pay",
		"company": doc.company,
		"posting_date": nowdate(),
		"mode_of_payment": mode_of_payment,
		"party_type": "Customer",
		"party": doc.customer,
		"party_name": doc.customer_name,
		"paid_from": paid_from,
		"paid_from_account_currency": _account_currency(paid_from),
		"paid_to": paid_to,
		"paid_to_account_currency": _account_currency(paid_to),
		"paid_amount": amount,
		"received_amount": amount,
		"source_exchange_rate": 1,
		"target_exchange_rate": 1,
		"reference_no": doc.name,
		"reference_date": nowdate(),
		"cost_center": doc.cost_center,
		"hall_booking": doc.name,
		"remarks": _("Refund on cancellation of {0}: {1}").format(doc.name, reason),
	})
	return _insert(pe)


@frappe.whitelist()
def refund_excess(booking, amount, mode_of_payment=None):
	"""Return an over-payment to the customer after billing."""
	doc = _get_booking(booking)
	_require_manager(_("refund customer payments"))
	excess = -flt(doc.outstanding_amount)
	if flt(amount) <= 0 or flt(amount) > excess + 0.001:
		frappe.throw(_("Refund cannot exceed the excess paid ({0})").format(max(excess, 0)))
	pe = _make_refund(doc, flt(amount), mode_of_payment, _("Excess payment refund"))
	refresh_booking(doc.name)
	return pe


# ---------------------------------------------------------------------------- reschedule / hold
@frappe.whitelist()
def reschedule_booking(booking, event_date, shift, hall=None, reprice=0, reason=None):
	doc = _get_booking(booking)
	if doc.booking_status not in ("Tentative", "Confirmed", "Expired"):
		frappe.throw(_("A {0} booking cannot be rescheduled").format(doc.booking_status))
	if getdate(event_date) < getdate(nowdate()) and not is_manager():
		frappe.throw(_("New date cannot be in the past"))
	hall = hall or doc.hall
	from_time, to_time = get_shift_times(shift)
	start, end = slot_datetimes(event_date, from_time, to_time)
	lock_halls(get_related_halls(hall))
	conflicts, blackouts = find_conflicts(hall, start, end, exclude=doc.name, for_update=True)
	if conflicts or blackouts:
		msg = "<br>".join([describe_conflict(c) for c in conflicts] +
		                  [_("{0} closed: {1}").format(b.hall, b.reason or "") for b in blackouts])
		frappe.throw(msg, title=_("New Slot Not Available"))
	old = f"{frappe.format_value(doc.event_date, {'fieldtype': 'Date'})} {doc.shift} @ {doc.hall}"
	values = {"event_date": event_date, "shift": shift, "hall": hall, "from_time": from_time, "to_time": to_time,
	          "start_datetime": start, "end_datetime": end, "custom_timing": 0}
	if doc.booking_status == "Expired":
		values.update({"booking_status": "Tentative",
		               "hold_until": add_days(nowdate(), cint(get_settings().hold_days) or 3)})
	if cint(reprice):
		r = get_hall_rent(hall, shift, event_date)
		values.update({"hall_rent": r["rent"], "rent_basis": r["basis"]})
	doc.db_set(values)
	new = f"{frappe.format_value(event_date, {'fieldtype': 'Date'})} {shift} @ {hall}"
	doc.add_comment("Info", _("Rescheduled from {0} to {1}. {2}").format(old, new, reason or ""))
	doc.reload()
	doc.calculate_totals()
	doc.update_payment_summary(save=True)
	return new


@frappe.whitelist()
def extend_hold(booking, hold_until):
	doc = _get_booking(booking)
	if doc.docstatus != 0:
		frappe.throw(_("Only tentative bookings have a hold"))
	if getdate(hold_until) < getdate(nowdate()):
		frappe.throw(_("Hold date must be today or later"))
	max_days = cint(get_settings().hold_days) or 3
	if date_diff(hold_until, nowdate()) > max_days * 3 and not is_manager():
		frappe.throw(_("Holds longer than {0} days need a Hall Manager").format(max_days * 3))
	doc.hold_until = hold_until
	doc.save()
	return doc.booking_status


# ---------------------------------------------------------------------------- kitchen stock
def _default_bom(item):
	return frappe.db.get_value("BOM", {"item": item, "is_default": 1, "is_active": 1, "docstatus": 1},
	                           ["name", "quantity"], as_dict=True)


def get_planned_materials(doc, guests=None):
	"""Raw materials needed for the menu: dish BOM exploded per head; stock dishes without BOM used directly."""
	guests = cint(guests) or _billable_guests(doc, get_settings())
	req = {}
	for m in doc.menu_items:
		need = flt(m.qty_per_head) * guests
		if not need:
			continue
		bom = _default_bom(m.item)
		if bom:
			for bi in frappe.get_all("BOM Item", filters={"parent": bom.name, "parenttype": "BOM"},
			                         fields=["item_code", "item_name", "stock_qty", "stock_uom"]):
				q = need / (flt(bom.quantity) or 1) * flt(bi.stock_qty)
				r = req.setdefault(bi.item_code, {"item_code": bi.item_code, "item_name": bi.item_name,
				                                  "uom": bi.stock_uom, "qty": 0, "dishes": set()})
				r["qty"] += q
				r["dishes"].add(m.item_name or m.item)
		elif frappe.get_cached_value("Item", m.item, "is_stock_item"):
			r = req.setdefault(m.item, {"item_code": m.item, "item_name": m.item_name, "qty": 0, "dishes": set(),
			                            "uom": frappe.get_cached_value("Item", m.item, "stock_uom")})
			r["qty"] += need
			r["dishes"].add(m.item_name or m.item)
	for r in req.values():
		r["qty"] = flt(r["qty"], 3)
		r["dishes"] = ", ".join(sorted(r["dishes"]))
	return sorted(req.values(), key=lambda x: x["item_name"] or x["item_code"])


@frappe.whitelist()
def make_kitchen_issue(booking):
	doc = _get_booking(booking, "read")
	frappe.has_permission("Stock Entry", "create", throw=True)
	settings = get_settings()
	wh = _require_setting(settings, "kitchen_warehouse", "Kitchen Store Warehouse")
	issued = {r.item_code: r.issued - r.returned for r in _stock_movements(doc.name)}
	rows = [r for r in get_planned_materials(doc) if r["qty"] - flt(issued.get(r["item_code"])) > 0.0005]
	if not rows:
		frappe.throw(_("No pending raw materials: add dishes with a BOM (or stock items) to the menu, "
		               "or the full requirement is already issued."))
	se = frappe.new_doc("Stock Entry")
	se.update({"stock_entry_type": "Material Issue", "purpose": "Material Issue", "company": doc.company,
	           "from_warehouse": wh, "hall_booking": doc.name,
	           "remarks": _("Kitchen issue for {0} ({1} guests)").format(doc.name, _billable_guests(doc, settings))})
	for r in rows:
		se.append("items", {
			"item_code": r["item_code"], "qty": flt(r["qty"] - flt(issued.get(r["item_code"])), 3),
			"s_warehouse": wh, "uom": r["uom"], "stock_uom": r["uom"], "conversion_factor": 1,
			"expense_account": settings.consumption_account or None, "cost_center": doc.cost_center,
			"hall_booking": doc.name,
		})
	se.set_missing_values()
	se.insert()
	return se.name


def _stock_movements(booking):
	return frappe.db.sql(
		"""
		select sed.item_code, max(sed.item_name) as item_name, max(sed.stock_uom) as uom,
			sum(case when se.purpose = 'Material Issue' then sed.transfer_qty else 0 end) as issued,
			sum(case when se.purpose = 'Material Receipt' then sed.transfer_qty else 0 end) as returned,
			sum(case when se.purpose = 'Material Issue' then sed.amount else 0 end) as issued_value,
			sum(case when se.purpose = 'Material Receipt' then sed.amount else 0 end) as returned_value
		from `tabStock Entry Detail` sed
		join `tabStock Entry` se on se.name = sed.parent
		where se.docstatus = 1 and se.hall_booking = %s and se.purpose in ('Material Issue', 'Material Receipt')
		group by sed.item_code
		""",
		booking,
		as_dict=True,
	)


@frappe.whitelist()
def make_material_return(booking, items):
	"""Return unused kitchen material at the valuation it was issued at."""
	doc = _get_booking(booking, "read")
	frappe.has_permission("Stock Entry", "create", throw=True)
	settings = get_settings()
	wh = _require_setting(settings, "kitchen_warehouse", "Kitchen Store Warehouse")
	items = json.loads(items) if isinstance(items, str) else items
	moves = {r.item_code: r for r in _stock_movements(doc.name)}
	se = frappe.new_doc("Stock Entry")
	se.update({"stock_entry_type": "Material Receipt", "purpose": "Material Receipt", "company": doc.company,
	           "to_warehouse": wh, "hall_booking": doc.name, "remarks": _("Unused material returned from {0}").format(doc.name)})
	for it in items:
		qty = flt(it.get("qty"))
		m = moves.get(it.get("item_code"))
		if qty <= 0 or not m:
			continue
		if qty > flt(m.issued) - flt(m.returned) + 0.0005:
			frappe.throw(_("Return qty for {0} exceeds the net issued qty {1}").format(m.item_code, m.issued - m.returned))
		rate = flt(m.issued_value) / flt(m.issued) if flt(m.issued) else 0
		se.append("items", {"item_code": m.item_code, "qty": qty, "t_warehouse": wh, "uom": m.uom,
		                    "stock_uom": m.uom, "conversion_factor": 1, "basic_rate": rate,
		                    "set_basic_rate_manually": 1, "allow_zero_valuation_rate": 0 if rate else 1,
		                    "expense_account": settings.consumption_account or None,
		                    "cost_center": doc.cost_center, "hall_booking": doc.name})
	if not se.items:
		frappe.throw(_("Enter at least one quantity to return"))
	se.set_missing_values()
	se.insert()
	se.submit()
	return se.name


@frappe.whitelist()
def get_kitchen_reconciliation(booking):
	doc = _get_booking(booking, "read")
	planned = {r["item_code"]: r for r in get_planned_materials(doc)}
	moves = {r.item_code: r for r in _stock_movements(doc.name)}
	settings = get_settings()
	stock = {}
	if settings.kitchen_warehouse:
		for b in frappe.get_all("Bin", filters={"warehouse": settings.kitchen_warehouse,
		                                        "item_code": ["in", list(set(planned) | set(moves)) or [""]]},
		                        fields=["item_code", "actual_qty"]):
			stock[b.item_code] = flt(b.actual_qty)
	rows = []
	for code in sorted(set(planned) | set(moves)):
		p, m = planned.get(code, {}), moves.get(code)
		issued = flt(m.issued) if m else 0
		returned = flt(m.returned) if m else 0
		consumed = issued - returned
		rows.append({
			"item_code": code,
			"item_name": p.get("item_name") or (m.item_name if m else code),
			"uom": p.get("uom") or (m.uom if m else ""),
			"dishes": p.get("dishes", ""),
			"planned": flt(p.get("qty")),
			"issued": issued,
			"returned": returned,
			"consumed": consumed,
			"variance": flt(consumed - flt(p.get("qty")), 3),
			"cost": flt((m.issued_value - m.returned_value) if m else 0, 2),
			"in_stock": stock.get(code, 0),
		})
	entries = frappe.get_all("Stock Entry", filters={"hall_booking": doc.name, "docstatus": ["<", 2]},
	                         fields=["name", "purpose", "docstatus", "posting_date", "total_outgoing_value",
	                                 "total_incoming_value"], order_by="creation")
	return {"rows": rows, "entries": entries, "guests": _billable_guests(doc, settings)}


# ---------------------------------------------------------------------------- vendors
@frappe.whitelist()
def make_vendor_invoice(booking, row_name):
	doc = _get_booking(booking, "read")
	frappe.has_permission("Purchase Invoice", "create", throw=True)
	row = next((s for s in doc.services if s.name == row_name), None)
	if not row or not cint(row.is_outsourced) or not row.supplier:
		frappe.throw(_("Select an outsourced service row with a vendor"))
	if row.purchase_invoice and frappe.db.get_value("Purchase Invoice", row.purchase_invoice, "docstatus") != 2:
		frappe.throw(_("Purchase Invoice {0} already exists for this service").format(row.purchase_invoice))
	pi = frappe.new_doc("Purchase Invoice")
	pi.update({"supplier": row.supplier, "company": doc.company, "posting_date": nowdate(),
	           "hall_booking": doc.name, "cost_center": doc.cost_center,
	           "remarks": _("{0} for {1} on {2}").format(row.item_name, doc.name, doc.event_date)})
	pi.append("items", {"item_code": row.item, "qty": row.qty, "rate": row.cost_rate,
	                    "cost_center": doc.cost_center, "hall_booking": doc.name,
	                    "expense_account": get_settings().expense_account or None})
	pi.set_missing_values()
	pi.insert()
	frappe.db.set_value("Hall Booking Service", row.name, "purchase_invoice", pi.name)
	return pi.name


# ---------------------------------------------------------------------------- profitability
@frappe.whitelist()
def get_profitability(booking):
	doc = _get_booking(booking, "read")
	gl = frappe.db.sql(
		"""
		select acc.root_type, gle.account, sum(gle.credit - gle.debit) as amount
		from `tabGL Entry` gle
		join `tabAccount` acc on acc.name = gle.account
		where gle.hall_booking = %s and gle.is_cancelled = 0 and acc.root_type in ('Income', 'Expense')
		group by acc.root_type, gle.account
		order by acc.root_type desc, amount desc
		""",
		doc.name,
		as_dict=True,
	)
	revenue = [r for r in gl if r.root_type == "Income"]
	costs = [dict(r, amount=-flt(r.amount)) for r in gl if r.root_type == "Expense"]
	total_rev = sum(flt(r.amount) for r in revenue)
	total_cost = sum(flt(r["amount"]) for r in costs)
	pending_vendor = sum(flt(s.cost_amount) for s in doc.services
	                     if cint(s.is_outsourced) and not (s.purchase_invoice and frappe.db.get_value(
		                     "Purchase Invoice", s.purchase_invoice, "docstatus") == 1))
	expected_rev = 0 if doc.sales_invoice or doc.booking_status in ("Cancelled", "Expired") else flt(doc.net_amount)
	guests = cint(doc.actual_guests) or cint(doc.guests)
	profit = total_rev - total_cost
	proj_rev = total_rev + expected_rev
	proj_profit = proj_rev - total_cost - pending_vendor
	return {
		"revenue": revenue, "costs": costs, "total_revenue": total_rev, "total_cost": total_cost,
		"profit": profit, "margin": (profit / total_rev * 100) if total_rev else 0,
		"pending_vendor_cost": pending_vendor, "expected_revenue": expected_rev,
		"projected_profit": proj_profit, "projected_margin": (proj_profit / proj_rev * 100) if proj_rev else 0,
		"guests": guests, "revenue_per_head": (proj_rev / guests) if guests else 0,
		"cost_per_head": ((total_cost + pending_vendor) / guests) if guests else 0,
		"billed": bool(doc.sales_invoice),
	}


# ---------------------------------------------------------------------------- sharing
@frappe.whitelist()
def get_whatsapp_message(booking):
	doc = _get_booking(booking, "read")
	tpl = get_settings().whatsapp_template or ""
	cur = lambda v: frappe.format_value(v, {"fieldtype": "Currency"})  # noqa: E731
	data = {
		"name": doc.name, "customer_name": doc.customer_name, "event_type": doc.event_type, "hall": doc.hall,
		"event_date": frappe.format_value(doc.event_date, {"fieldtype": "Date"}), "shift": doc.shift,
		"guests": doc.guests, "status": doc.booking_status, "grand_total": cur(doc.grand_total),
		"paid_amount": cur(flt(doc.paid_amount) - flt(doc.refunded_amount)),
		"outstanding_amount": cur(doc.outstanding_amount),
	}
	try:
		msg = tpl.format(**data)
	except (KeyError, IndexError, ValueError):
		msg = tpl
	phone = "".join(ch for ch in (doc.mobile_no or "") if ch.isdigit())
	if phone.startswith("0"):
		phone = "92" + phone[1:]
	return {"phone": phone, "message": msg}
