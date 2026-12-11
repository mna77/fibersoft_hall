# Copyright (c) 2026, Fibersoft and contributors

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class HallMenuPackage(Document):
	def validate(self):
		if flt(self.per_head_rate) <= 0:
			frappe.throw(_("Rate per head must be greater than zero"))
		items = [i.item for i in self.items]
		if len(items) != len(set(items)):
			frappe.throw(_("A dish is listed twice in the package"))


@frappe.whitelist()
def get_cost_analysis(package):
	"""Estimated food cost per head from dish BOMs (or item valuation) vs. selling rate."""
	doc = frappe.get_doc("Hall Menu Package", package)
	doc.check_permission("read")
	rows, total = [], 0
	for i in doc.items:
		bom = frappe.db.get_value("BOM", {"item": i.item, "is_default": 1, "is_active": 1, "docstatus": 1},
		                          ["name", "quantity"], as_dict=True)
		if bom:
			bom_cost = sum(flt(b.stock_qty) * (current_rate(b.item_code) or flt(b.rate))
			               for b in frappe.get_all("BOM Item", filters={"parent": bom.name, "parenttype": "BOM"},
			                                       fields=["item_code", "stock_qty", "rate"]))
			unit = bom_cost / (flt(bom.quantity) or 1)
			source = _("{0} at current stock rates").format(bom.name)
		else:
			unit = current_rate(i.item)
			source = _("Item valuation") if unit else _("No cost")
		cost = unit * flt(i.qty_per_head)
		total += cost
		rows.append({"item": i.item, "item_name": i.item_name, "course": i.course, "qty": i.qty_per_head,
		             "unit_cost": unit, "cost": cost, "source": source})
	margin = flt(doc.per_head_rate) - total
	return {"rows": rows, "food_cost": total, "rate": flt(doc.per_head_rate), "margin": margin,
	        "margin_percent": (margin / flt(doc.per_head_rate) * 100) if flt(doc.per_head_rate) else 0}


def current_rate(item):
	"""Latest valuation: kitchen store bin → any bin → item master."""
	wh = frappe.get_cached_doc("Hall Settings").kitchen_warehouse
	rate = flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": wh}, "valuation_rate")) if wh else 0
	if not rate:
		rate = flt(frappe.db.get_value("Bin", {"item_code": item, "valuation_rate": [">", 0]}, "valuation_rate"))
	return rate or flt(frappe.db.get_value("Item", item, "valuation_rate"))
