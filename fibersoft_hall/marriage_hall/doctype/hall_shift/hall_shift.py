# Copyright (c) 2026, Fibersoft and contributors

import frappe
from frappe import _
from frappe.model.document import Document


class HallShift(Document):
	def validate(self):
		if str(self.from_time) == str(self.to_time):
			frappe.throw(_("Start and end time cannot be the same"))
