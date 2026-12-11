"""Document event hooks on standard accounting documents."""

import frappe

from fibersoft_hall.marriage_hall.doctype.hall_booking.hall_booking import refresh_booking


def _bookings_of(doc):
	names = set()
	if doc.get("hall_booking"):
		names.add(doc.hall_booking)
	for table in ("accounts", "items"):
		for row in doc.get(table) or []:
			if row.get("hall_booking"):
				names.add(row.hall_booking)
	return names


def payment_entry_validate(doc, method=None):
	"""A payment made against a hall invoice inherits the booking dimension."""
	if doc.get("hall_booking"):
		return
	for ref in doc.get("references") or []:
		if ref.reference_doctype == "Sales Invoice":
			booking = frappe.db.get_value("Sales Invoice", ref.reference_name, "hall_booking")
			if booking:
				doc.hall_booking = booking
				return


def refresh_linked_booking(doc, method=None):
	for name in _bookings_of(doc):
		refresh_booking(name)


def sales_invoice_on_submit(doc, method=None):
	booking = doc.get("hall_booking")
	if not booking or not frappe.db.exists("Hall Booking", booking):
		return
	status = frappe.db.get_value("Hall Booking", booking, "booking_status")
	values = {"sales_invoice": doc.name}
	if status in ("Confirmed", "In Progress", "Completed"):
		values["booking_status"] = "Billed"
	frappe.db.set_value("Hall Booking", booking, values)
	refresh_booking(booking)


def sales_invoice_on_cancel(doc, method=None):
	booking = doc.get("hall_booking")
	if not booking or not frappe.db.exists("Hall Booking", booking):
		return
	b = frappe.db.get_value("Hall Booking", booking, ["sales_invoice", "booking_status", "completed_on"], as_dict=True)
	if b.sales_invoice == doc.name:
		values = {"sales_invoice": None}
		if b.booking_status == "Billed":
			values["booking_status"] = "Completed" if b.completed_on else "Confirmed"
		frappe.db.set_value("Hall Booking", booking, values)
	refresh_booking(booking)
