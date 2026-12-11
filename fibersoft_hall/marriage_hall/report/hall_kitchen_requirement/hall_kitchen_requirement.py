# Copyright (c) 2026, Fibersoft and contributors
"""Raw-material requirement for upcoming events (dish BOMs × guests) against kitchen stock, with shortage."""

import frappe
from frappe import _
from frappe.utils import flt

from fibersoft_hall.booking_actions import get_planned_materials, _stock_movements


def execute(filters=None):
	f = frappe._dict(filters or {})
	statuses = ["Confirmed", "In Progress"] + (["Tentative"] if f.include_tentative else [])
	cond = {"docstatus": ["<", 2], "booking_status": ["in", statuses],
	        "event_date": ["between", [f.from_date, f.to_date]]}
	if f.hall:
		cond["hall"] = f.hall
	need = {}
	for name in frappe.get_all("Hall Booking", filters=cond, pluck="name", order_by="event_date"):
		doc = frappe.get_doc("Hall Booking", name)
		issued = {m.item_code: flt(m.issued) - flt(m.returned) for m in _stock_movements(name)}
		for r in get_planned_materials(doc):
			pending = max(r["qty"] - issued.get(r["item_code"], 0), 0)
			if pending <= 0:
				continue
			row = need.setdefault(r["item_code"], {"item_code": r["item_code"], "item_name": r["item_name"], "uom": r["uom"],
			                                       "required": 0, "events": set()})
			row["required"] += pending
			row["events"].add(name)
	wh = f.warehouse or frappe.get_cached_doc("Hall Settings").kitchen_warehouse
	stock = {}
	if need and wh:
		for b in frappe.get_all("Bin", filters={"warehouse": wh, "item_code": ["in", list(need)]},
		                        fields=["item_code", "actual_qty", "ordered_qty", "valuation_rate"]):
			stock[b.item_code] = b
	data = []
	for code, r in sorted(need.items(), key=lambda x: x[1]["item_name"] or x[0]):
		b = stock.get(code) or frappe._dict()
		short = max(flt(r["required"]) - flt(b.actual_qty) - flt(b.ordered_qty), 0)
		rate = flt(b.valuation_rate) or flt(frappe.db.get_value("Item", code, "valuation_rate"))
		data.append({"item_code": code, "item_name": r["item_name"], "uom": r["uom"], "required": flt(r["required"], 3),
		             "in_stock": flt(b.actual_qty), "on_order": flt(b.ordered_qty), "shortage": flt(short, 3),
		             "events": len(r["events"]), "est_cost": flt(r["required"] * rate, 2), "shortage_cost": flt(short * rate, 2)})
	cols = [
		{"label": _("Item"), "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 130},
		{"label": _("Item Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 160},
		{"label": _("UOM"), "fieldname": "uom", "fieldtype": "Data", "width": 70},
		{"label": _("Required"), "fieldname": "required", "fieldtype": "Float", "width": 100},
		{"label": _("In Kitchen Stock"), "fieldname": "in_stock", "fieldtype": "Float", "width": 120},
		{"label": _("On Order"), "fieldname": "on_order", "fieldtype": "Float", "width": 90},
		{"label": _("Shortage"), "fieldname": "shortage", "fieldtype": "Float", "width": 100},
		{"label": _("Events"), "fieldname": "events", "fieldtype": "Int", "width": 70},
		{"label": _("Est. Cost"), "fieldname": "est_cost", "fieldtype": "Currency", "width": 115},
		{"label": _("Shortage Cost"), "fieldname": "shortage_cost", "fieldtype": "Currency", "width": 115},
	]
	summary = [
		{"value": len(data), "label": _("Materials"), "datatype": "Int", "indicator": "Blue"},
		{"value": len([d for d in data if d["shortage"] > 0]), "label": _("Short Items"), "datatype": "Int", "indicator": "Red"},
		{"value": sum(d["est_cost"] for d in data), "label": _("Estimated Food Cost"), "datatype": "Currency", "indicator": "Orange"},
		{"value": sum(d["shortage_cost"] for d in data), "label": _("To Purchase"), "datatype": "Currency", "indicator": "Red"},
	]
	return cols, data, None, None, summary


@frappe.whitelist()
def make_material_request(filters):
	"""Purchase Material Request for every short item, delivered to the kitchen store."""
	import json

	frappe.has_permission("Material Request", "create", throw=True)
	filters = json.loads(filters) if isinstance(filters, str) else filters
	_cols, data, *_rest = execute(filters)
	short = [d for d in data if d["shortage"] > 0]
	if not short:
		frappe.throw(_("No shortages for the selected events"))
	s = frappe.get_cached_doc("Hall Settings")
	mr = frappe.new_doc("Material Request")
	mr.material_request_type = "Purchase"
	mr.company = s.company
	from frappe.utils import getdate, nowdate

	need_by = max(getdate(filters.get("from_date")), getdate(nowdate()))
	mr.schedule_date = need_by
	mr.set_warehouse = filters.get("warehouse") or s.kitchen_warehouse
	for d in short:
		mr.append("items", {"item_code": d["item_code"], "qty": d["shortage"], "uom": d["uom"],
		                    "warehouse": mr.set_warehouse, "schedule_date": need_by})
	mr.insert()
	return mr.name
