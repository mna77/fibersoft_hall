"""Realistic end-to-end business scenarios (multiple halls, overlaps, advances, deposits, cancellations,
refunds, kitchen stock, billing, reports). They CREATE DEMO DATA, so they only run on a test site:

    bench --site <test-site> set-config allow_tests true
    bench --site <test-site> execute fibersoft_hall.scenarios.run_all
"""

import frappe


def run_all():
	if not frappe.conf.allow_tests:
		frappe.throw("Scenarios create demo data. Enable them on a TEST site with: bench --site <site> set-config allow_tests true")
	from fibersoft_hall.scenarios import scenario, scenario2

	frappe.set_user("Administrator")
	scenario.run()
	scenario2.run()
