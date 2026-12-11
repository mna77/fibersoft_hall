# Copyright (c) 2026, Fibersoft and contributors

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate

WEEKDAYS = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}


class HallSettings(Document):
	def validate(self):
		if self.payment_plan:
			total = sum(flt(p.percent) for p in self.payment_plan)
			if abs(total - 100) > 0.01:
				frappe.throw(_("Payment plan percentages must add up to 100% (now {0}%)").format(flt(total, 2)))
		days = [cint(s.days_before_event) for s in self.cancellation_slabs]
		if len(days) != len(set(days)):
			frappe.throw(_("Cancellation slabs must have different day limits"))
		for s in self.cancellation_slabs:
			if not 0 <= flt(s.refund_percent) <= 100:
				frappe.throw(_("Refund % must be between 0 and 100"))
		for d in (self.peak_days or "").replace(",", "\n").splitlines():
			if d.strip() and d.strip().lower() not in WEEKDAYS:
				frappe.throw(_("'{0}' is not a weekday name").format(d.strip()))
		for s in self.seasons:
			if getdate(s.to_date) < getdate(s.from_date):
				frappe.throw(_("Season {0}: To date is before From date").format(s.season_name))
		if flt(self.min_advance_percent) < 0 or flt(self.min_advance_percent) > 100:
			frappe.throw(_("Minimum advance must be between 0 and 100%"))

	def on_update(self):
		frappe.clear_document_cache("Hall Settings", "Hall Settings")


@frappe.whitelist()
def get_setup_status():
	s = frappe.get_cached_doc("Hall Settings")
	checks = [
		(_("Company"), bool(s.company)),
		(_("Billing items"), all([s.hall_rent_item, s.catering_item, s.damage_item, s.cancellation_item])),
		(_("Mode of payment"), bool(s.default_mode_of_payment)),
		(_("Security deposit account"), bool(s.security_deposit_account)),
		(_("Kitchen warehouse"), bool(s.kitchen_warehouse)),
		(_("Halls"), bool(frappe.db.count("Hall", {"is_active": 1}))),
		(_("Shifts"), bool(frappe.db.count("Hall Shift", {"is_active": 1}))),
		(_("Menu packages"), bool(frappe.db.count("Hall Menu Package", {"is_active": 1}))),
		(_("Hall Booking accounting dimension"),
		 bool(frappe.db.exists("Custom Field", {"dt": "Payment Entry", "fieldname": "hall_booking"}))),
	]
	return [{"label": c[0], "ok": c[1]} for c in checks]
