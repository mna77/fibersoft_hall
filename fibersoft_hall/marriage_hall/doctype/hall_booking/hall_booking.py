# Copyright (c) 2026, Fibersoft and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

from fibersoft_hall.utils import (
	describe_conflict,
	find_conflicts,
	get_related_halls,
	get_settings,
	get_shift_times,
	get_tax_rate,
	is_manager,
	lock_halls,
	slot_datetimes,
)

LOCKED_STATUSES = ("Billed", "Cancelled", "Expired")


class HallBooking(Document):
	# ------------------------------------------------------------------ lifecycle
	def onload(self):
		self.set_onload("is_manager", is_manager())

	def validate(self):
		settings = get_settings()
		if not self.company:
			self.company = settings.company
		if not self.cost_center:
			self.cost_center = (frappe.get_cached_value("Hall", self.hall, "cost_center")
			                    or settings.cost_center
			                    or frappe.get_cached_value("Company", self.company, "cost_center"))
		if not self.taxes_and_charges and settings.taxes_and_charges and self.is_new():
			self.taxes_and_charges = settings.taxes_and_charges
		self.validate_customer_details(settings)
		self.set_timings()
		self.validate_dates()
		self.validate_capacity()
		if self.docstatus == 0:
			self.booking_status = "Expired" if self.hold_expired() else "Tentative"
			if not self.hold_until:
				self.hold_until = add_days(self.booking_date or nowdate(), cint(settings.hold_days) or 3)
		self.calculate_totals(settings)
		self.validate_discount(settings)
		self.validate_availability()
		self.set_checklist(settings)
		self.update_payment_summary(save=False)

	def before_submit(self):
		self.booking_status = "Confirmed"
		self.validate_availability()
		paid = flt(self.paid_amount) - flt(self.refunded_amount)
		if paid + 0.01 < flt(self.advance_required) and not is_manager():
			frappe.throw(_("Minimum advance of {0} is required to confirm this booking (received {1}). "
			               "Receive the advance first, or ask a Hall Manager to confirm.").format(
				frappe.bold(frappe.format_value(self.advance_required, {"fieldtype": "Currency"})),
				frappe.format_value(paid, {"fieldtype": "Currency"})))
		if paid + 0.01 < flt(self.advance_required):
			self.add_comment("Info", _("Confirmed by {0} with advance below the required minimum.").format(
				frappe.session.user))
		self.confirmed_on = now_datetime()
		self.hold_until = None

	def on_submit(self):
		if self.inquiry:
			frappe.db.set_value("Hall Inquiry", self.inquiry, {"status": "Converted", "booking": self.name})

	def before_update_after_submit(self):
		if self.booking_status in LOCKED_STATUSES and self.has_pricing_change():
			frappe.throw(_("This booking is {0}; charges can no longer be changed.").format(self.booking_status))
		settings = get_settings()
		self.validate_capacity()
		self.calculate_totals(settings)
		self.validate_discount(settings)
		self.update_payment_summary(save=False)

	def on_cancel(self):
		self.db_set("booking_status", "Cancelled")

	def after_insert(self):
		if self.inquiry:
			frappe.db.set_value("Hall Inquiry", self.inquiry, {"booking": self.name, "status": "Quoted"})

	# ------------------------------------------------------------------ validations
	def validate_customer_details(self, settings):
		if self.cnic:
			digits = re.sub(r"\D", "", self.cnic)
			if len(digits) != 13:
				frappe.throw(_("CNIC must have 13 digits"))
			self.cnic = f"{digits[:5]}-{digits[5:12]}-{digits[12]}"
		elif cint(settings.require_cnic):
			frappe.throw(_("CNIC is mandatory"))
		if not self.mobile_no and self.customer:
			self.mobile_no = frappe.db.get_value("Customer", self.customer, "mobile_no")

	def set_timings(self):
		if not cint(self.custom_timing) or not (self.from_time and self.to_time):
			self.from_time, self.to_time = get_shift_times(self.shift)
		if str(self.from_time) == str(self.to_time):
			frappe.throw(_("Start and end time cannot be the same"))
		start, end = slot_datetimes(self.event_date, self.from_time, self.to_time)
		self.start_datetime, self.end_datetime = start, end

	def validate_dates(self):
		if self.docstatus == 0 and self.is_new() and getdate(self.event_date) < getdate(nowdate()) and not is_manager():
			frappe.throw(_("Event date cannot be in the past"))
		if not frappe.get_cached_value("Hall", self.hall, "is_active"):
			frappe.throw(_("Hall {0} is not active").format(self.hall))

	def validate_capacity(self):
		hall = frappe.get_cached_value("Hall", self.hall, ["seating_capacity", "max_capacity", "min_guests"], as_dict=True)
		if cint(self.guests) <= 0:
			frappe.throw(_("Booked guests must be greater than zero"))
		limit = cint(hall.max_capacity) or cint(hall.seating_capacity)
		if limit and cint(self.guests) > limit:
			if not is_manager():
				frappe.throw(_("{0} guests exceed the maximum capacity of {1} ({2}). A Hall Manager can override.").format(
					self.guests, self.hall, limit))
			frappe.msgprint(_("Guests exceed hall capacity ({0}) — approved by manager override.").format(limit),
			                indicator="orange", alert=True)
		elif cint(hall.seating_capacity) and cint(self.guests) > cint(hall.seating_capacity):
			frappe.msgprint(_("Guests exceed the seating capacity of {0}; extra seating arrangement needed.").format(
				hall.seating_capacity), indicator="orange", alert=True)
		if cint(hall.min_guests) and cint(self.guests) < cint(hall.min_guests):
			frappe.msgprint(_("Below the hall's minimum of {0} guests").format(hall.min_guests), indicator="orange",
			                alert=True)

	def validate_discount(self, settings):
		if not flt(self.gross_amount) or not flt(self.discount_amount):
			return
		pct = flt(self.discount_amount) / flt(self.gross_amount) * 100
		limit = flt(settings.discount_approval_limit)
		if limit and pct > limit + 0.001 and not is_manager():
			frappe.throw(_("Discount of {0}% exceeds your limit of {1}%. Ask a Hall Manager to approve.").format(
				flt(pct, 2), limit))

	def hold_expired(self):
		return bool(self.hold_until) and getdate(self.hold_until) < getdate(nowdate())

	def validate_availability(self):
		if self.booking_status in ("Cancelled", "Expired") or self.docstatus == 2:
			return
		lock_halls(get_related_halls(self.hall))
		conflicts, blackouts = find_conflicts(self.hall, self.start_datetime, self.end_datetime,
		                                      exclude=self.name if not self.is_new() else None, for_update=True)
		if blackouts:
			b = blackouts[0]
			frappe.throw(_("{0} is closed from {1} to {2}: {3}").format(
				b.hall, frappe.format_value(b.from_date, {"fieldtype": "Date"}),
				frappe.format_value(b.to_date, {"fieldtype": "Date"}), b.reason or ""),
				title=_("Hall Not Available"))
		if conflicts:
			buffer = cint(get_settings().buffer_minutes)
			msg = _("This slot clashes with:") + "<ul>" + "".join(
				f"<li>{frappe.utils.escape_html(describe_conflict(c))}</li>" for c in conflicts) + "</ul>"
			if buffer:
				msg += _("A changeover buffer of {0} minutes is applied between events.").format(buffer)
			frappe.throw(msg, title=_("Double Booking Prevented"))

	def has_pricing_change(self):
		before = self.get_doc_before_save()
		if not before:
			return False
		return any(flt(before.get(f)) != flt(self.get(f)) for f in
		           ("hall_rent", "package_rate", "guests", "discount_amount", "discount_percent", "grand_total"))

	# ------------------------------------------------------------------ pricing
	def calculate_totals(self, settings=None):
		settings = settings or get_settings()
		self.extra_rate_per_head = sum(flt(m.extra_rate_per_head) for m in self.menu_items if cint(m.is_extra))
		self.per_head_rate = flt(self.package_rate) + flt(self.extra_rate_per_head)
		self.food_amount = flt(self.per_head_rate * cint(self.guests), 2)

		services_amount = 0
		for s in self.services:
			s.amount = flt(flt(s.qty) * flt(s.rate), 2)
			s.cost_amount = flt(flt(s.qty) * flt(s.cost_rate), 2) if cint(s.is_outsourced) else 0
			services_amount += s.amount
		self.services_amount = services_amount

		damage = 0
		for d in self.inventory_items:
			d.qty_short = max(flt(d.qty_issued) - flt(d.qty_returned) - flt(d.qty_damaged), 0)
			d.damage_amount = flt((flt(d.qty_damaged) + flt(d.qty_short)) * flt(d.damage_rate), 2)
			damage += d.damage_amount
		self.damage_amount = damage

		self.gross_amount = flt(flt(self.hall_rent) + flt(self.food_amount) + flt(self.services_amount), 2)
		if flt(self.discount_percent):
			self.discount_amount = flt(self.gross_amount * flt(self.discount_percent) / 100, 2)
		self.discount_amount = min(flt(self.discount_amount), flt(self.gross_amount))
		self.net_amount = flt(self.gross_amount - flt(self.discount_amount), 2)
		pct, fixed = get_tax_rate(self.taxes_and_charges)
		self.tax_amount = flt(self.net_amount * pct / 100 + fixed, 2)
		self.grand_total = flt(self.net_amount + self.tax_amount, 2)
		self.advance_required = flt(self.grand_total * flt(settings.min_advance_percent) / 100, 2)
		if flt(self.security_deposit) and self.deposit_status == "Not Required":
			self.deposit_status = "Pending"

	def set_checklist(self, settings):
		if self.is_new() and not self.checklist:
			for t in settings.checklist or []:
				self.append("checklist", {"task": t.task, "stage": t.stage, "responsible": t.responsible})
		for row in self.checklist:
			if cint(row.done) and not row.done_by:
				row.done_by, row.done_on = frappe.session.user, now_datetime()
			elif not cint(row.done):
				row.done_by, row.done_on = None, None

	# ------------------------------------------------------------------ payments
	def build_payment_schedule(self, total):
		settings = get_settings()
		plan = settings.payment_plan or []
		rows = []
		booked_on = getdate(self.booking_date or nowdate())
		event = getdate(self.event_date)
		if not plan:
			rows.append({"description": _("Full Payment"), "due_date": event, "amount": total})
		else:
			running = 0
			for i, p in enumerate(plan):
				if p.due_basis == "On Booking":
					due = booked_on
				elif p.due_basis == "Days Before Event":
					due = max(add_days(event, -cint(p.days)), booked_on)
				elif p.due_basis == "Days After Event":
					due = add_days(event, cint(p.days))
				else:
					due = event
				amt = flt(total * flt(p.percent) / 100, 2)
				if i == len(plan) - 1:
					amt = flt(total - running, 2)
				running += amt
				rows.append({"description": p.description, "due_date": getdate(due), "amount": amt})
		self.set("payment_schedule", [])
		for r in rows:
			if flt(r["amount"]) > 0:
				self.append("payment_schedule", r)

	def update_payment_summary(self, save=True):
		t = get_payment_totals(self.name) if not self.is_new() else frappe._dict()
		self.paid_amount = flt(t.get("received"))
		self.refunded_amount = flt(t.get("refunded"))
		self.deposit_received = flt(t.get("deposit_received"))
		self.deposit_refunded = flt(t.get("deposit_refunded"))
		self.deposit_deducted = flt(t.get("deposit_deducted"))
		net_paid = self.paid_amount - self.refunded_amount

		billed = 0
		if self.sales_invoice:
			billed = flt(frappe.db.get_value("Sales Invoice", {"name": self.sales_invoice, "docstatus": 1},
			                                 "grand_total"))
		self.billed_amount = billed
		if self.booking_status == "Cancelled":
			total_due = billed
		elif self.booking_status == "Expired":
			total_due = 0
		else:
			total_due = billed or flt(self.grand_total)
		self.outstanding_amount = flt(total_due - net_paid, 2)

		if self.refunded_amount and net_paid <= 0.01:
			self.payment_status = "Refunded"
		elif net_paid <= 0.01:
			self.payment_status = "Unpaid"
		elif total_due and net_paid + 0.01 >= total_due:
			self.payment_status = "Fully Paid"
		elif net_paid + 0.01 >= flt(self.advance_required):
			self.payment_status = "Advance Received"
		else:
			self.payment_status = "Partly Paid"

		if not flt(self.security_deposit) and not self.deposit_received:
			self.deposit_status = "Not Required"
		elif self.deposit_received and (self.deposit_refunded + self.deposit_deducted) + 0.01 >= self.deposit_received:
			self.deposit_status = "Settled"
		elif self.deposit_received:
			self.deposit_status = "Held"
		else:
			self.deposit_status = "Pending"

		if self.booking_status not in ("Cancelled", "Expired", "Billed") and not cint(self.manual_schedule):
			self.build_payment_schedule(flt(self.grand_total))
		self.allocate_schedule(net_paid)

		if save:
			self.db_update()
			frappe.db.delete("Hall Booking Payment Term", {"parent": self.name, "parenttype": self.doctype})
			for row in self.payment_schedule:
				row.parent, row.parenttype, row.parentfield = self.name, self.doctype, "payment_schedule"
				row.db_insert()

	def allocate_schedule(self, net_paid):
		remaining = max(flt(net_paid), 0)
		today = getdate(nowdate())
		for row in sorted(self.payment_schedule, key=lambda r: getdate(r.due_date)):
			row.paid_amount = flt(min(remaining, flt(row.amount)), 2)
			remaining -= row.paid_amount
			if row.paid_amount + 0.01 >= flt(row.amount):
				row.status = "Paid"
			elif getdate(row.due_date) < today:
				row.status = "Overdue"
			elif row.paid_amount:
				row.status = "Partly Paid"
			else:
				row.status = "Unpaid"


# ---------------------------------------------------------------------------- module helpers
def get_payment_totals(booking):
	"""Money in/out for a booking from submitted Payment Entries and Journal Entries."""
	pe = frappe.db.sql(
		"""
		select
			sum(case when payment_type = 'Receive' then paid_amount else 0 end) as received,
			sum(case when payment_type = 'Pay' then paid_amount else 0 end) as refunded
		from `tabPayment Entry`
		where hall_booking = %s and docstatus = 1 and party_type = 'Customer'
		""",
		booking,
		as_dict=True,
	)[0]
	out = frappe._dict(received=flt(pe.received), refunded=flt(pe.refunded))

	settings = get_settings()
	if settings.security_deposit_account:
		dep = frappe.db.sql(
			"""
			select sum(jea.credit) as cr, sum(jea.debit) as dr
			from `tabJournal Entry Account` jea
			join `tabJournal Entry` je on je.name = jea.parent
			where je.docstatus = 1 and jea.hall_booking = %s and jea.account = %s
			""",
			(booking, settings.security_deposit_account),
			as_dict=True,
		)[0]
		deducted = 0
		if settings.damage_income_account:
			deducted = flt(frappe.db.sql(
				"""
				select sum(jea.credit - jea.debit)
				from `tabJournal Entry Account` jea
				join `tabJournal Entry` je on je.name = jea.parent
				where je.docstatus = 1 and jea.hall_booking = %s and jea.account = %s
					and exists (select 1 from `tabJournal Entry Account` d where d.parent = je.name
						and d.account = %s and d.debit > 0)
				""",
				(booking, settings.damage_income_account, settings.security_deposit_account),
			)[0][0])
		out.deposit_received = flt(dep.cr)
		out.deposit_deducted = deducted
		out.deposit_refunded = flt(dep.dr) - deducted
	return out


def refresh_booking(name):
	"""Recompute payment / deposit / billing summary on a booking (called from accounting hooks)."""
	if not name or not frappe.db.exists("Hall Booking", name):
		return
	doc = frappe.get_doc("Hall Booking", name)
	doc.update_payment_summary(save=True)
	doc.notify_update()
