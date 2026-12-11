# Fibersoft Hall Manager

Marriage Hall Management for **Fibersoft ERP (v15 & v16)**. It covers the whole business, from the first
customer inquiry through booking confirmation, event day execution, final billing and payment collection to
kitchen stock reconciliation and event-wise profitability.

App name: `fibersoft_hall` · Module: **Marriage Hall** · Workspace: **Marriage Hall**

---

## 1. Business workflow

```
Inquiry ──► Availability check ──► Tentative Booking (slot held N days) ──► Advance received ──► CONFIRMED
   │              (alternatives:                │                                              │
   │         other halls / shifts / dates)      └─ hold expires → slot released automatically   │
   ▼                                                                                          ▼
Follow-ups / Lost reason                               Instalments · Security deposit · Services · Vendors
                                                                                               │
                         Event day: Start Event → Kitchen issue (BOM × guests) → Checklist → Complete (actual guests)
                                                                                               │
                         Return unused material · Crockery/damage count · Deposit settlement (damage deduction)
                                                                                               │
                                       FINAL BILL (Sales Invoice, advances auto-adjusted) → BILLED → Fully Paid
                                                                                               │
                                                     Event Profitability (from the general ledger)

Cancellation at any stage → policy refund (days-before-event slabs) → charges invoiced, refund paid, slot freed
```

## 2. Highlights

| Area | What it does |
|---|---|
| **Double-booking prevention** | Overlap check on exact start/end datetimes (shifts past midnight handled), configurable changeover buffer, combined halls (booking *Hall A + B* blocks both, and vice versa), hall closure dates, tentative holds that expire. Database row-locks plus a locking read make it safe when two users book the same slot at the same second (tested with parallel processes). |
| **Smart availability** | Live green/red panel on the booking form with one-click alternatives: other free halls that fit the guests, other free shifts, nearest free dates. "Find Free Slot" by date + guests shows rent for each option. |
| **Visual Hall Planner** | Grid of halls × shifts × days (week / 2 weeks / month), peak days highlighted, blocked cells shown for combined halls, closures hatched. Click a free cell to book; click a booking for details/WhatsApp; **drag a booking to another cell to reschedule** (availability re-checked). Agenda view and print. |
| **Pricing** | Shift-wise hall rent, peak-weekday rent, seasonal uplift/discount %, menu package per head + extra dishes per head, services from price list, % or amount discount with manager approval limit, tax template estimate. |
| **Payments** | Receive Payment (Payment Entry tagged to the booking, prints receipt), automatic payment schedule from a plan (e.g. 25% on booking / 50% 15 days before / 25% on event day) with Paid/Overdue tracking, minimum advance to confirm (manager override logged). |
| **Security deposit** | Received to a liability account; settled after the event with damage deduction booked as income and the rest refunded. |
| **Cancellations & refunds** | Policy slabs by days before event. Forfeited amount → cancellation-charges invoice settled from the advance; refund → Payment Entry; deposit returned; slot freed. Managers can override the refund amount. |
| **Event execution** | Start/Complete event, actual guests, customer rating & feedback, checklist with who/when, crockery & equipment issue/return with damage charges. |
| **Kitchen stock** | Dish BOMs exploded per head → *Kitchen Issue* Stock Entry; *Return Unused Material* at issue valuation; planned vs issued vs returned vs consumed reconciliation with variance and cost. *Kitchen Requirement* report aggregates upcoming events against stock and creates a purchase Material Request for shortages. |
| **Final billing** | Sales Invoice with hall rent, catering on max(booked, actual) guests (configurable), services, unrecovered damages, discount, taxes, and **only this booking's** advances allocated. |
| **Profitability** | A **"Hall Booking" accounting dimension** tags every invoice, payment, journal, stock entry and purchase invoice, so profit per event comes straight from the general ledger: revenue − food cost − vendor cost − other expenses, plus projected profit and per-head figures. |
| **Dashboard** | 10 multi-function KPI cards (each clickable, with trend vs previous period), 12-month trend, event-type / hall / shift / inquiry-source charts (switchable chart types), 6-week occupancy heat strip, upcoming events, dues with WhatsApp reminder, follow-ups due, recent payments. Light theme, print button. |
| **CRM** | Inquiry with source, follow-up log, returning-customer detection by mobile, auto ToDos for due follow-ups, lost reasons, one-click booking (customer created automatically), conversion analysis. |

## 3. Architecture

### DocTypes

| DocType | Type | Purpose |
|---|---|---|
| Hall Settings | Single | Company, rules (buffer, hold days, min advance, discount limit, CNIC), peak days & seasons, billing items & accounts, kitchen warehouses, payment plan, cancellation policy, checklist template, terms, WhatsApp template |
| Hall | Master | Capacity, type, colour, cost centre, shift rates (normal/peak), amenities, closure dates, **combined hall** components |
| Hall Shift | Master | Lunch / Hi-Tea / Dinner / Full Day with times (past-midnight supported) |
| Hall Event Type | Master | Mehndi, Barat, Walima… with colour, default shift & menu |
| Hall Menu Package | Master | Per-head rate, minimum guests, dishes by course with qty/head; live cost-per-head and margin from BOMs |
| Hall Inquiry | Transaction | Lead → follow-ups → booking / lost |
| Hall Booking | Submittable | The booking (draft = tentative hold, submit = confirm) |

Child tables: Hall Component, Hall Shift Rate, Hall Amenity, Hall Blackout, Hall Menu Package Item, Hall Season,
Hall Payment Plan Term, Hall Cancellation Slab, Hall Checklist Template, Hall Inquiry Follow Up, Hall Booking Menu,
Hall Booking Service, Hall Booking Payment Term, Hall Booking Checklist, Hall Booking Inventory.

### Booking status

`Tentative` (draft, slot held until *Hold Until*) → `Confirmed` (submitted) → `In Progress` → `Completed` → `Billed`.
Side exits: `Expired` (hold lapsed, nightly job) and `Cancelled` (cancellation with refund).

### Standard documents used (no duplicate accounting)

| Action | Document created | Accounts |
|---|---|---|
| Receive payment / advance | Payment Entry (Receive) | Cash/Bank ← Customer receivable (advance) |
| Security deposit | Journal Entry | Cash ← Hall Security Deposits (liability) |
| Settle deposit | Journal Entry | Deposit liability → Cash refund + Hall Damage Recovery (income) |
| Event expense | Journal Entry | Event Direct Expenses ← Cash |
| Outsourced service | Purchase Invoice (draft) | Vendor bill tagged to booking |
| Kitchen issue / return | Stock Entry (Material Issue / Receipt) | Event Food Consumption |
| Final bill | Sales Invoice (draft for review) | Income, taxes; advances adjusted |
| Cancellation | Sales Invoice (charges, submitted) + Payment Entry (Pay) | Forfeit → income, refund → cash |

All of them carry the `hall_booking` dimension, which also appears on GL Entries.

### Code map

```
fibersoft_hall/
  hooks.py              doc events, scheduler, calendar view, boot info
  install.py            roles, accounting dimension, one-click setup (items, accounts, warehouses, defaults)
  utils.py              slot timing, availability & double-booking engine, rent pricing, lookups
  booking_actions.py    payments, deposit, cancellation/refund, reschedule, event, billing, kitchen, vendors, profit
  planner.py            planner grid, calendar events and dashboard data (all live queries)
  events.py             Payment Entry / Sales Invoice / Journal Entry hooks → refresh booking
  tasks.py              daily: expire holds, overdue instalments, event & payment reminders, follow-up ToDos
  marriage_hall/
    doctype/…           22 DocTypes with controllers and form scripts
    page/hall_planner   visual planner      page/hall_dashboard   dashboard
    report/…            6 script reports    print_format/…        4 print formats
    workspace/…         Marriage Hall workspace
  scenarios/            end-to-end business scenario tests
  public/               shared JS helpers and light-theme CSS
```

### Roles

| Role | Can do |
|---|---|
| Hall Manager | Everything: confirm without advance, discounts above limit, over-capacity, cancel confirmed bookings, override refunds, refund excess |
| Hall Booking Officer | Inquiries, bookings, receive payments & deposits, confirm when the advance is in, reschedule, extend holds |
| Hall Accountant | Read bookings, final bills, reports |
| Kitchen Supervisor | Read bookings, update execution fields (checklist, equipment), kitchen issue/return (with stock roles) |

Booking staff do not need accounting roles: once the app has verified their permission on the booking it posts
the Payment Entry / Journal Entry itself and records the real user as the document owner.

## 4. Reports

| Report | Use |
|---|---|
| Hall Booking Register | All bookings with charges, paid and balance; hall chart; summary cards |
| Hall Booking Outstanding | Balances by event proximity, overdue instalments, WhatsApp reminders for ticked rows |
| Hall Occupancy | Month-wise occupancy % per hall (colour-coded), revenue per slot |
| Hall Event Profitability | GL-based revenue, food, vendor and other cost, profit, margin, profit per head, unbilled |
| Hall Inquiry Analysis | Conversion by source, event type, handler, month, lost reason, hall; pipeline and won value |
| Hall Kitchen Requirement | Raw material needed for upcoming events vs kitchen stock; one-click purchase request |

Print formats: **Hall Booking Contract**, **Hall Function Sheet** (kitchen/operations), **Hall Payment Receipt**
(Payment Entry), **Hall Final Bill** (Sales Invoice).

## 5. Installation (your Cloudclusters server)

```bash
cd /cloudclusters/erpnext/frappe-bench
bench get-app https://github.com/mna77/fibersoft_hall          # or: bench get-app /path/to/fibersoft_hall
bench --site default install-app fibersoft_hall
bench --site default migrate
bench build --app fibersoft_hall
supervisorctl restart all
```

The installer creates the four roles and the *Hall Booking* accounting dimension, then runs the one-click setup
for the default company.

### First-time setup (10 minutes)

1. **Hall Settings** → check the *Setup checklist* card; click **Run One-Click Setup** if anything is red.
   It creates billing items, accounts (*Hall Security Deposits*, *Hall Damage Recovery*, *Event Food Consumption*,
   *Event Direct Expenses*), warehouses (*Kitchen Store*, *Hall Crockery Store*), shifts, event types,
   a 25/50/25 payment plan, a 90/60/30/15-day refund policy, the event checklist and booking terms.
   Review and adjust every default to your policy.
2. Create your **Halls** with shift rates (normal and peak-day rent). Add a combined hall if two halls can be joined.
3. Create **Menu Packages**. For kitchen planning, give each dish a default **BOM** (e.g. quantity = 100 heads).
4. Set peak weekdays and seasons, minimum advance %, buffer minutes and the WhatsApp message template.
5. Assign roles to your staff.

## 6. Testing

`fibersoft_hall/scenarios` contains realistic end-to-end scenarios. On a **test site**:

```bash
bench --site test-site set-config allow_tests true
bench --site test-site execute fibersoft_hall.scenarios.run_all
```

They cover 4 halls including a combined hall, closures, inquiry conversion, every overlap case (same slot,
combined vs component both ways, Full Day vs Dinner, custom times inside the buffer), expired holds, capacity
and discount approvals, advance-before-confirm, schedules, deposits with damage deduction, vendor bills, kitchen
issue/return reconciliation, actual-guest billing with advance allocation, full collection, GL profitability,
policy-based cancellation with refund, rebooking a freed slot, rescheduling, all six reports, dashboard and
planner APIs, all print formats, scheduler jobs and role permissions. Result on a v15 site:
**101 / 101 checks passed**, plus a parallel two-process race test showing that only one of two simultaneous
bookings for the same slot is saved.

## 7. Notes

* Tested on v15. Written against APIs present in both v15 and v16 (dependency range `>=15,<17`), but not yet
  run on a v16 site: run the scenarios on a v16 test site before going live there.
* The browser UI (forms, planner, dashboard) was syntax-checked but not clicked through in a browser during
  development; do a short UI smoke test on a staging site first.
* Multi-currency customers are not handled (bookings are in company currency).
* The final bill is created as a **draft** so the accountant can review it before submitting; submitting it
  marks the booking *Billed*, and cancelling it reverts the booking.
