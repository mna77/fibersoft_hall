import frappe


def boot_session(bootinfo):
	if frappe.session.user == "Guest" or not frappe.db.exists("DocType", "Hall Settings"):
		return
	s = frappe.get_cached_doc("Hall Settings")
	bootinfo.fh_default_mop = s.default_mode_of_payment
	bootinfo.fh_expense_account = s.expense_account
