from frappe import _


def get_data():
	return {
		"fieldname": "hall_booking",
		"non_standard_fieldnames": {},
		"transactions": [
			{"label": _("Payments"), "items": ["Payment Entry"]},
			{"label": _("Billing"), "items": ["Sales Invoice", "Purchase Invoice"]},
			{"label": _("Kitchen"), "items": ["Stock Entry"]},
		],
	}
