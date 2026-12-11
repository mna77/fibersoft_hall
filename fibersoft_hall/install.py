"""Installation and one-click setup: roles, accounting dimension, items, accounts, warehouses,
shifts, event types and default policies."""

import frappe
from frappe import _
from frappe.utils import cint

ROLES = ["Hall Manager", "Hall Booking Officer", "Hall Accountant", "Kitchen Supervisor"]

SERVICE_ITEMS = [
	("HALL-RENT", "Hall Rent", 0, "Hall Services"),
	("HALL-CATERING", "Catering Charges (Per Head)", 0, "Hall Services"),
	("HALL-DAMAGE", "Damage & Missing Items Charges", 0, "Hall Services"),
	("HALL-CANCEL", "Booking Cancellation Charges", 0, "Hall Services"),
	("SVC-STAGE", "Stage Decoration", 45000, "Hall Services"),
	("SVC-FLORAL", "Fresh Floral Decoration", 35000, "Hall Services"),
	("SVC-LIGHTS", "Special Lighting & Fairy Lights", 20000, "Hall Services"),
	("SVC-DJ", "DJ & Sound System", 25000, "Hall Services"),
	("SVC-PHOTO", "Photography & Videography", 60000, "Hall Services"),
	("SVC-DRONE", "Drone Coverage", 15000, "Hall Services"),
	("SVC-GEN", "Generator Backup (Per Event)", 12000, "Hall Services"),
	("SVC-VALET", "Valet Parking", 10000, "Hall Services"),
	("SVC-BRIDAL", "Bridal Room", 8000, "Hall Services"),
	("SVC-ENTRY", "Couple Entry Effects (Smoke/Fireworks)", 18000, "Hall Services"),
	("SVC-XHOUR", "Extra Hour", 15000, "Hall Services"),
]

SHIFTS = [
	("Lunch", "12:00:00", "16:00:00", "#F59E0B", 1),
	("Hi-Tea", "16:30:00", "18:30:00", "#EC4899", 2),
	("Dinner", "19:00:00", "23:00:00", "#6366F1", 3),
	("Full Day", "11:00:00", "23:00:00", "#10B981", 4),
]

EVENT_TYPES = [
	("Mehndi", "#F59E0B"), ("Barat", "#EF4444"), ("Walima", "#10B981"), ("Nikah", "#14B8A6"),
	("Engagement", "#EC4899"), ("Birthday", "#8B5CF6"), ("Aqiqa", "#0EA5E9"), ("Corporate Event", "#64748B"),
	("Other", "#9CA3AF"),
]

CHECKLIST = [
	("Hall cleaned and tables set", "Before Event", "Hall Supervisor"),
	("Stage and decoration complete", "Before Event", "Decor Team"),
	("Sound system and lights tested", "Before Event", "Technician"),
	("Generator fuelled and tested", "Before Event", "Technician"),
	("Kitchen ready, food tasting done", "Before Event", "Head Chef"),
	("Parking and security staff on duty", "During Event", "Security"),
	("Food served on time", "During Event", "Head Waiter"),
	("Crockery and equipment counted back", "After Event", "Store Keeper"),
	("Hall inspected for damages", "After Event", "Hall Supervisor"),
]

TERMS = """<ol>
<li>A booking is confirmed only after the minimum advance is received.</li>
<li>Tentative bookings are held until the hold date shown and then released automatically.</li>
<li>Cancellation refunds follow the refund policy printed on this contract.</li>
<li>Guests above the booked number are charged at the per-head rate; the booked number is the minimum charge.</li>
<li>Any damage to hall property is recovered from the security deposit or billed.</li>
<li>Outside food and fireworks inside the hall are not allowed without management approval.</li>
<li>The hall must be vacated by the end time of the booked shift; extra time is charged per hour.</li>
</ol>"""


def after_install():
	create_roles()
	create_accounting_dimension()
	company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
	if company:
		try:
			setup_defaults(company)
		except Exception:
			frappe.log_error(title="Fibersoft Hall: automatic setup failed")


def after_migrate():
	create_roles()
	create_accounting_dimension()


def create_roles():
	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)


def create_accounting_dimension():
	"""'Hall Booking' accounting dimension → every invoice, payment, journal and stock entry can carry it,
	and every GL entry is tagged, giving exact event-wise profitability."""
	from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import (
		make_dimension_in_accounting_doctypes,
	)

	name = frappe.db.get_value("Accounting Dimension", {"document_type": "Hall Booking"}, "name")
	if not name:
		dim = frappe.new_doc("Accounting Dimension")
		dim.document_type = "Hall Booking"
		dim.label = "Hall Booking"
		dim.flags.ignore_permissions = True
		dim.insert()
		name = dim.name
	dim = frappe.get_doc("Accounting Dimension", name)
	missing = not frappe.db.exists("Custom Field", {"dt": "Payment Entry", "fieldname": dim.fieldname})
	if missing:
		make_dimension_in_accounting_doctypes(doc=dim)
		frappe.clear_cache()


# ---------------------------------------------------------------------------- one-click setup
@frappe.whitelist()
def setup_defaults(company=None):
	"""Create everything the app needs for a company. Safe to run repeatedly."""
	frappe.only_for(("System Manager", "Hall Manager"))
	create_roles()
	create_accounting_dimension()
	settings = frappe.get_single("Hall Settings")
	company = company or settings.company or frappe.defaults.get_global_default("company")
	if not company:
		frappe.throw(_("Create a Company first"))
	abbr = frappe.get_cached_value("Company", company, "abbr")
	comp = frappe.get_cached_doc("Company", company)

	group = _ensure_item_group("Hall Services")
	for code, name, rate, _grp in SERVICE_ITEMS:
		_ensure_item(code, name, group, rate)

	liab = _find_group(company, "Liability", ["Current Liabilities"])
	inc = _find_group(company, "Income", ["Indirect Income", "Direct Income"])
	exp = _find_group(company, "Expense", ["Direct Expenses", "Stock Expenses"])
	dep_acc = _ensure_account(company, "Hall Security Deposits", liab, "Liability")
	dmg_acc = _ensure_account(company, "Hall Damage Recovery", inc, "Income")
	food_acc = _ensure_account(company, "Event Food Consumption", exp, "Expense")
	evt_acc = _ensure_account(company, "Event Direct Expenses", exp, "Expense")

	kitchen = _ensure_warehouse(company, "Kitchen Store")
	crockery = _ensure_warehouse(company, "Hall Crockery Store")

	if frappe.db.exists("Mode of Payment", "Cash") and comp.default_cash_account:
		mop = frappe.get_doc("Mode of Payment", "Cash")
		if not any(a.company == company for a in mop.accounts):
			mop.append("accounts", {"company": company, "default_account": comp.default_cash_account})
			mop.save(ignore_permissions=True)

	for name, ft, tt, color, order in SHIFTS:
		if not frappe.db.exists("Hall Shift", name):
			frappe.get_doc({"doctype": "Hall Shift", "shift_name": name, "from_time": ft, "to_time": tt,
			                "color": color, "sort_order": order, "is_active": 1}).insert(ignore_permissions=True)
	for name, color in EVENT_TYPES:
		if not frappe.db.exists("Hall Event Type", name):
			frappe.get_doc({"doctype": "Hall Event Type", "event_type_name": name, "color": color,
			                "default_shift": "Dinner"}).insert(ignore_permissions=True)

	s = settings
	s.company = company
	s.default_customer_group = s.default_customer_group or _leaf("Customer Group", "Individual")
	s.default_territory = s.default_territory or _leaf("Territory", "Pakistan") or _leaf("Territory", None)
	s.cost_center = s.cost_center or comp.cost_center
	s.hall_rent_item = s.hall_rent_item or "HALL-RENT"
	s.catering_item = s.catering_item or "HALL-CATERING"
	s.damage_item = s.damage_item or "HALL-DAMAGE"
	s.cancellation_item = s.cancellation_item or "HALL-CANCEL"
	s.default_mode_of_payment = s.default_mode_of_payment or ("Cash" if frappe.db.exists("Mode of Payment", "Cash") else None)
	s.security_deposit_account = s.security_deposit_account or dep_acc
	s.damage_income_account = s.damage_income_account or dmg_acc
	s.consumption_account = s.consumption_account or food_acc
	s.expense_account = s.expense_account or evt_acc
	s.kitchen_warehouse = s.kitchen_warehouse or kitchen
	s.crockery_warehouse = s.crockery_warehouse or crockery
	if not cint(s.buffer_minutes):
		s.buffer_minutes = 30
	if not s.payment_plan:
		s.append("payment_plan", {"description": "Advance at booking", "percent": 25, "due_basis": "On Booking"})
		s.append("payment_plan", {"description": "Second instalment", "percent": 50, "due_basis": "Days Before Event", "days": 15})
		s.append("payment_plan", {"description": "Balance on event day", "percent": 25, "due_basis": "On Event Day"})
	if not s.cancellation_slabs:
		for days, pct in ((90, 90), (60, 75), (30, 50), (15, 25)):
			s.append("cancellation_slabs", {"days_before_event": days, "refund_percent": pct})
	if not s.checklist:
		for task, stage, resp in CHECKLIST:
			s.append("checklist", {"task": task, "stage": stage, "responsible": resp})
	if not s.booking_terms:
		s.booking_terms = TERMS
	s.flags.ignore_permissions = True
	s.save()
	frappe.db.commit()
	return {"company": company, "abbr": abbr}


def _leaf(doctype, preferred):
	if preferred and frappe.db.exists(doctype, {"name": preferred, "is_group": 0}):
		return preferred
	return frappe.db.get_value(doctype, {"is_group": 0}, "name")


def _ensure_item_group(name):
	if not frappe.db.exists("Item Group", name):
		parent = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["in", ["", None]]}, "name") \
			or "All Item Groups"
		frappe.get_doc({"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent,
		                "is_group": 0}).insert(ignore_permissions=True)
	return name


def _ensure_item(code, name, group, rate):
	if not frappe.db.exists("Item", code):
		frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": name, "item_group": group,
		                "stock_uom": "Nos", "is_stock_item": 0, "is_sales_item": 1, "is_purchase_item": 1,
		                "include_item_in_manufacturing": 0, "description": name}).insert(ignore_permissions=True)
	if rate:
		pl = frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
		if frappe.db.exists("Price List", pl) and not frappe.db.exists("Item Price", {"item_code": code, "price_list": pl}):
			frappe.get_doc({"doctype": "Item Price", "item_code": code, "price_list": pl,
			                "price_list_rate": rate}).insert(ignore_permissions=True)


def _find_group(company, root_type, names):
	for n in names:
		acc = frappe.db.get_value("Account", {"company": company, "account_name": n, "is_group": 1}, "name")
		if acc:
			return acc
	return frappe.db.get_value("Account", {"company": company, "root_type": root_type, "is_group": 1},
	                           "name", order_by="lft desc")


def _ensure_account(company, name, parent, root_type):
	acc = frappe.db.get_value("Account", {"company": company, "account_name": name}, "name")
	if acc or not parent:
		return acc
	doc = frappe.get_doc({"doctype": "Account", "account_name": name, "parent_account": parent, "company": company,
	                      "is_group": 0, "root_type": root_type})
	doc.insert(ignore_permissions=True)
	return doc.name


def _ensure_warehouse(company, name):
	wh = frappe.db.get_value("Warehouse", {"company": company, "warehouse_name": name}, "name")
	if wh:
		return wh
	parent = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1}, "name", order_by="lft asc")
	doc = frappe.get_doc({"doctype": "Warehouse", "warehouse_name": name, "company": company,
	                      "parent_warehouse": parent})
	doc.insert(ignore_permissions=True)
	return doc.name
