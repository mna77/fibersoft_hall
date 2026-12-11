"""Daily scheduled jobs."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from fibersoft_hall.utils import get_settings


def expire_tentative_bookings():
	"""Release slots held by tentative bookings whose hold date has passed."""
	for name in frappe.get_all("Hall Booking", filters={"docstatus": 0, "booking_status": "Tentative",
	                                                     "hold_until": ["<", nowdate()]}, pluck="name"):
		frappe.db.set_value("Hall Booking", name, "booking_status", "Expired", update_modified=False)
		frappe.get_doc("Hall Booking", name).add_comment("Info", _("Tentative hold expired; slot released."))
	frappe.db.commit()


def refresh_payment_schedules():
	"""Mark overdue instalments on active bookings."""
	from fibersoft_hall.marriage_hall.doctype.hall_booking.hall_booking import refresh_booking

	names = frappe.get_all("Hall Booking", filters={"docstatus": ["<", 2],
	                       "booking_status": ["in", ["Tentative", "Confirmed", "In Progress", "Completed", "Billed"]],
	                       "outstanding_amount": [">", 0]}, pluck="name")
	for name in names:
		try:
			refresh_booking(name)
		except Exception:
			frappe.log_error(title=f"Hall Booking refresh failed: {name}")
	frappe.db.commit()


def _notify(user, subject, booking, email=False):
	if not user or user in ("Administrator", "Guest"):
		user = "Administrator"
	frappe.get_doc({"doctype": "Notification Log", "for_user": user, "type": "Alert", "subject": subject,
	                "document_type": "Hall Booking", "document_name": booking}).insert(ignore_permissions=True)
	if email:
		email_id = frappe.db.get_value("User", user, "email")
		if email_id:
			frappe.sendmail(recipients=[email_id], subject=subject, message=subject,
			                reference_doctype="Hall Booking", reference_name=booking)


def send_event_reminders():
	s = get_settings()
	days = cint(s.reminder_days) or 3
	target = add_days(nowdate(), days)
	managers = [u for u in frappe.get_all("Has Role", filters={"role": "Hall Manager", "parenttype": "User"},
	                                      pluck="parent") if u not in ("Administrator", "Guest")]
	for b in frappe.get_all("Hall Booking", filters={"docstatus": 1, "booking_status": "Confirmed",
	                        "event_date": ["between", [nowdate(), target]]},
	                        fields=["name", "customer_name", "event_date", "hall", "shift", "outstanding_amount", "owner"]):
		subject = _("Upcoming event {0}: {1} at {2} on {3} ({4})").format(
			b.name, b.customer_name, b.hall, frappe.format_value(b.event_date, {"fieldtype": "Date"}), b.shift)
		if flt(b.outstanding_amount) > 0:
			subject += _(" — balance due {0}").format(frappe.format_value(b.outstanding_amount, {"fieldtype": "Currency"}))
		for user in set([b.owner] + managers):
			_notify(user, subject, b.name, cint(s.notify_email))
	for t in frappe.db.sql(
		"""select p.name, p.customer_name, t.description, t.amount - t.paid_amount as due, p.owner
		from `tabHall Booking Payment Term` t join `tabHall Booking` p on p.name = t.parent
		where p.docstatus < 2 and p.booking_status not in ('Cancelled', 'Expired')
			and t.status in ('Unpaid', 'Partly Paid', 'Overdue') and t.due_date = %s""", nowdate(), as_dict=True):
		_notify(t.owner, _("Payment due today on {0} ({1}): {2} — {3}").format(
			t.name, t.customer_name, t.description, frappe.format_value(t.due, {"fieldtype": "Currency"})), t.name,
			cint(s.notify_email))
	frappe.db.commit()


def create_follow_up_todos():
	for inq in frappe.get_all("Hall Inquiry", filters={"status": ["in", ["Open", "Follow Up", "Quoted"]],
	                          "next_follow_up": ["<=", nowdate()]},
	                          fields=["name", "customer_name", "mobile_no", "assigned_to", "next_follow_up"]):
		if frappe.db.exists("ToDo", {"reference_type": "Hall Inquiry", "reference_name": inq.name, "status": "Open"}):
			continue
		frappe.get_doc({"doctype": "ToDo", "allocated_to": inq.assigned_to or "Administrator",
		                "reference_type": "Hall Inquiry", "reference_name": inq.name, "date": inq.next_follow_up,
		                "description": _("Follow up {0} ({1})").format(inq.customer_name, inq.mobile_no),
		                "priority": "High" if getdate(inq.next_follow_up) < getdate(nowdate()) else "Medium"}
		               ).insert(ignore_permissions=True)
	frappe.db.commit()
