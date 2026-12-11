# Copyright (c) 2026, Fibersoft and contributors

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate


class Hall(Document):
	def validate(self):
		if cint(self.max_capacity) and cint(self.max_capacity) < cint(self.seating_capacity):
			frappe.throw(_("Maximum capacity cannot be less than seating capacity"))
		if cint(self.is_combined):
			self.hall_type = "Combined Hall"
			if len(self.components) < 2:
				frappe.throw(_("A combined hall needs at least two component halls"))
			seen = set()
			for c in self.components:
				if c.hall == self.name:
					frappe.throw(_("A hall cannot be a component of itself"))
				if c.hall in seen:
					frappe.throw(_("Hall {0} is listed twice").format(c.hall))
				if frappe.db.get_value("Hall", c.hall, "is_combined"):
					frappe.throw(_("{0} is itself a combined hall; use its component halls instead").format(c.hall))
				seen.add(c.hall)
			if not cint(self.seating_capacity):
				self.seating_capacity = sum(cint(c.seating_capacity) for c in self.components)
		else:
			self.set("components", [])
		shifts = [r.shift for r in self.rates]
		if len(shifts) != len(set(shifts)):
			frappe.throw(_("Each shift can have only one rent row"))
		for b in self.blackouts:
			if getdate(b.to_date) < getdate(b.from_date):
				frappe.throw(_("Closure row {0}: To Date is before From Date").format(b.idx))
		if not self.hall_code:
			self.hall_code = "".join(w[0] for w in self.hall_name.split()[:3]).upper()

	def on_trash(self):
		if frappe.db.exists("Hall Booking", {"hall": self.name}):
			frappe.throw(_("Hall has bookings; mark it inactive instead of deleting"))
