app_name = "fibersoft_hall"
app_title = "Fibersoft Hall Manager"
app_publisher = "Fibersoft"
app_description = "Marriage Hall Management: inquiries, bookings, visual planner, payments, kitchen stock and event profitability"
app_email = "info@fibersoft.online"
app_license = "mit"
required_apps = ["erpnext"]

app_include_css = ["/assets/fibersoft_hall/css/fibersoft_hall.css"]
app_include_js = ["/assets/fibersoft_hall/js/fibersoft_hall.js"]

doctype_js = {
	"Payment Entry": "public/js/payment_entry.js",
	"Sales Invoice": "public/js/sales_invoice.js",
}

doctype_calendar_js = {"Hall Booking": "marriage_hall/doctype/hall_booking/hall_booking_calendar.js"}

boot_session = "fibersoft_hall.boot.boot_session"

after_install = "fibersoft_hall.install.after_install"
after_migrate = "fibersoft_hall.install.after_migrate"

doc_events = {
	"Payment Entry": {
		"validate": "fibersoft_hall.events.payment_entry_validate",
		"on_submit": "fibersoft_hall.events.refresh_linked_booking",
		"on_cancel": "fibersoft_hall.events.refresh_linked_booking",
	},
	"Sales Invoice": {
		"on_submit": "fibersoft_hall.events.sales_invoice_on_submit",
		"on_cancel": "fibersoft_hall.events.sales_invoice_on_cancel",
	},
	"Journal Entry": {
		"on_submit": "fibersoft_hall.events.refresh_linked_booking",
		"on_cancel": "fibersoft_hall.events.refresh_linked_booking",
	},
}

scheduler_events = {
	"daily": [
		"fibersoft_hall.tasks.expire_tentative_bookings",
		"fibersoft_hall.tasks.refresh_payment_schedules",
		"fibersoft_hall.tasks.send_event_reminders",
		"fibersoft_hall.tasks.create_follow_up_todos",
	],
}

global_search_doctypes = {
	"Default": [
		{"doctype": "Hall Booking", "index": 0},
		{"doctype": "Hall Inquiry", "index": 1},
	]
}
