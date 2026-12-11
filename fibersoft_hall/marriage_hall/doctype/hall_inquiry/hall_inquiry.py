# Copyright (c) 2026, Fibersoft and contributors

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.utils import cint, flt, getdate, nowdate

from fibersoft_hall.utils import get_hall_rent, get_settings


class HallInquiry(Document):
	def validate(self):
		if self.event_date and getdate(self.event_date) < getdate(nowdate()) and self.is_new():
			frappe.throw(_("Preferred date cannot be in the past"))
		latest = None
		for f in self.follow_ups:
			if not latest or getdate(f.date) >= getdate(latest.date):
				latest = f
		if latest and latest.next_follow_up:
			self.next_follow_up = latest.next_follow_up
		if self.follow_ups and self.status == "Open":
			self.status = "Follow Up"
		if self.status == "Lost" and not self.lost_reason:
			frappe.throw(_("Select a lost reason"))
		if self.status in ("Converted", "Lost"):
			self.next_follow_up = None
		self.estimated_amount = self.get_estimate()
		if not self.customer:
			self.customer = find_customer(self.mobile_no)

	def get_estimate(self):
		total = 0
		if self.preferred_hall and self.shift and self.event_date:
			total += flt(get_hall_rent(self.preferred_hall, self.shift, self.event_date)["rent"])
		if self.menu_package and cint(self.expected_guests):
			rate = frappe.db.get_value("Hall Menu Package", self.menu_package, "per_head_rate")
			total += flt(rate) * cint(self.expected_guests)
		return total


def find_customer(mobile):
	if not mobile:
		return None
	digits = "".join(ch for ch in mobile if ch.isdigit())[-10:]
	if len(digits) < 7:
		return None
	return frappe.db.get_value("Customer", {"mobile_no": ["like", f"%{digits}"]}, "name")


def ensure_customer(inquiry):
	if inquiry.customer:
		return inquiry.customer
	existing = find_customer(inquiry.mobile_no)
	if existing:
		return existing
	s = get_settings()
	cust = frappe.get_doc({
		"doctype": "Customer",
		"customer_name": inquiry.customer_name,
		"customer_type": "Individual",
		"customer_group": s.default_customer_group or frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
		"territory": s.default_territory or frappe.db.get_value("Territory", {"is_group": 0}, "name"),
		"mobile_no": inquiry.mobile_no,
		"email_id": inquiry.email_id,
	})
	cust.insert()
	return cust.name


@frappe.whitelist()
def make_booking(source_name, target_doc=None):
	src = frappe.get_doc("Hall Inquiry", source_name)
	src.check_permission("write")
	if src.status in ("Converted", "Lost"):
		frappe.throw(_("Inquiry is already {0}").format(src.status))
	customer = ensure_customer(src)
	if src.customer != customer:
		src.db_set("customer", customer)

	def post_process(source, target):
		target.customer = customer
		target.customer_name = source.customer_name
		target.inquiry = source.name
		target.guests = cint(source.expected_guests)
		if source.shift:
			target.from_time, target.to_time = frappe.db.get_value("Hall Shift", source.shift, ["from_time", "to_time"])
		if source.preferred_hall and source.shift and source.event_date:
			r = get_hall_rent(source.preferred_hall, source.shift, source.event_date)
			target.hall_rent, target.rent_basis = r["rent"], r["basis"]
		pkg = source.menu_package or (source.event_type and frappe.db.get_value(
			"Hall Event Type", source.event_type, "default_menu_package"))
		if pkg:
			p = frappe.get_doc("Hall Menu Package", pkg)
			target.menu_package, target.package_rate = p.name, p.per_head_rate
			for i in p.items:
				target.append("menu_items", {"item": i.item, "item_name": i.item_name, "course": i.course,
				                             "qty_per_head": i.qty_per_head, "uom": i.uom})
		target.company = get_settings().company

	return get_mapped_doc("Hall Inquiry", source_name, {
		"Hall Inquiry": {
			"doctype": "Hall Booking",
			"field_map": {"preferred_hall": "hall", "mobile_no": "mobile_no", "email_id": "email_id",
			              "event_type": "event_type", "event_date": "event_date", "shift": "shift",
			              "requirements": "special_instructions"},
			"field_no_map": ["status", "naming_series"],
		}
	}, target_doc, post_process)


@frappe.whitelist()
def add_follow_up(inquiry, remarks, mode=None, next_follow_up=None, status=None):
	doc = frappe.get_doc("Hall Inquiry", inquiry)
	doc.check_permission("write")
	doc.append("follow_ups", {"date": nowdate(), "mode": mode, "remarks": remarks,
	                          "next_follow_up": next_follow_up, "followed_by": frappe.session.user})
	if status:
		doc.status = status
	doc.save()
	for todo in frappe.get_all("ToDo", filters={"reference_type": "Hall Inquiry", "reference_name": inquiry,
	                                             "status": "Open"}, pluck="name"):
		frappe.db.set_value("ToDo", todo, "status", "Closed")
	return doc.status


@frappe.whitelist()
def mark_lost(inquiry, reason, remarks=None):
	doc = frappe.get_doc("Hall Inquiry", inquiry)
	doc.check_permission("write")
	doc.status, doc.lost_reason, doc.lost_remarks = "Lost", reason, remarks
	doc.save()
	return doc.status
