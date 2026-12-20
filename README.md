# shopify-order-doctor

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/aamirtechs/shopify-order-doctor/blob/main/LICENSE) [![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/aamirtechs/shopify-order-doctor/issues)

A zero-dependency Python CLI that audits a Shopify
orders CSV export offline. It understands the native
export shape, one order spread over one row per line
item with order-level fields on the first row only,
and catches the problems that hurt after the export
leaves Shopify: money that does not add up, paid
orders sitting unfulfilled, status contradictions,
and bad data that breaks accounting or a 3PL handover.

Shopify's admin shows orders one screen at a time.
It does not tell you that Subtotal plus Shipping plus
Taxes minus Discount disagrees with Total, that the
line items sum to less than the Subtotal, that a
refund is larger than the order, or that a paid order
has been unfulfilled for three weeks, the exact pile
that triggers payout reviews, chargebacks and
"where is my order" tickets. Spreadsheet checks can
find these, but somebody has to rebuild them every
week. This tool runs on your own machine, in CI, or
inside an agency script, with no account, no API key
and no network. Customer emails and addresses never
leave the file.

Pair it with shopify-product-doctor (fix the catalog
before import) and merchant-feed-doctor (preflight
the Google feed). This one audits what happened
after the sale.

## Install

Requires Python 3.9 or newer. No dependencies
beyond the standard library.

```bash
pip install shopify-order-doctor
```

Or run it straight from the source checkout:

```bash
python3 shopify_order_doctor.py samples/sample.csv --as-of 2026-12-12
```

## Usage

```bash
# Audit an orders export (exit 1 if any error is found)
python3 shopify_order_doctor.py orders.csv

# Age checks against a fixed date, for reproducible reports
python3 shopify_order_doctor.py orders.csv --as-of 2026-12-12

# CI gate: fail on warnings too
python3 shopify_order_doctor.py orders.csv --strict

# Machine-readable findings for a fixing spreadsheet
python3 shopify_order_doctor.py orders.csv --format csv --out findings.csv
python3 shopify_order_doctor.py orders.csv --json

# Compare this week's export against last week's, by order Name:
# lists added and removed orders and reports Financial Status,
# Fulfillment Status or Total changes with old and new values.
# The normal audit of the new file still runs.
python3 shopify_order_doctor.py orders.csv --diff last-week.csv
python3 shopify_order_doctor.py orders.csv --diff last-week.csv --json
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `csv_file` | required | Shopify orders CSV path |
| `--format text\|json\|csv` | `text` | Report format; csv is one finding per row |
| `--json` | off | Shortcut for `--format json` |
| `--diff OLD_CSV` | off | Compare against an older export by order Name; text and JSON gain an added / removed / changed section (JSON key `diff`), CSV gains `diff_added` / `diff_removed` / `diff_changed` rows. Diff results do not affect the exit code; a missing or invalid diff file exits 2 |
| `--check` | off | CI gate: exit 1 when any error is found |
| `--strict` | off | Exit 1 on warnings as well as errors |
| `--fail-on error\|warning\|never` | `error` | Fail level; `--strict` and `--check` override it |
| `--as-of YYYY-MM-DD` | today | Audit date for age checks |
| `--stale-days N` | `3` | Paid unfulfilled and partial fulfillment age limit |
| `--pending-days N` | `7` | Pending and authorized age limit |
| `--tolerance X` | `0.02` | Money comparison tolerance |
| `--high-value X` | off | Warn on unfulfilled, non-cancelled orders with Total at or above X in the order currency (no conversion) |
| `--verbose` | off | Show every finding, not just examples |
| `--max-examples N` | `3` | Example findings per check code in text mode |
| `--out FILE` | stdout | Write the report to a file |

Exit codes: 0 clean at the fail level, 1 findings at
or above the fail level, 2 file or usage error
(missing file, or missing Name, Financial Status,
Fulfillment Status, Total or Created at columns, so
the file is not a Shopify orders export).

## What it checks

Errors:

* `duplicate_order`: the same order Name starts again
  with its own Created at.
* `line_before_order`, `no_line_items`: line rows with
  no order, orders with nothing in them.
* `invalid_financial_status`,
  `invalid_fulfillment_status`,
  `invalid_line_fulfillment`: values Shopify never
  writes, usually a hand-edited export.
* `invalid_money`, `negative_money`, `missing_total`:
  currency symbols, thousands commas, comma decimals,
  negative amounts.
* `total_mismatch`: Subtotal + Shipping + Taxes -
  Discount Amount differs from Total by more than the
  tolerance.
* `line_sum_mismatch`: line item quantity times price
  does not sum to Subtotal.
* `refund_over_total`: Refunded Amount larger than
  Total.
* `paid_unfulfilled_stale`: paid (or partially paid)
  and unfulfilled more than `--stale-days` after
  creation. This is an error on purpose: it is the
  pile that pauses payouts.
* `cancelled_but_fulfilled`, `paid_before_created`,
  `fulfilled_before_created`,
  `cancelled_before_created`, `invalid_date`,
  `missing_created_at`.
* `invalid_currency`, `invalid_email`.
* `missing_line_name`, `missing_line_qty`,
  `invalid_line_qty` (including spreadsheet decimals
  like 2.00), `nonpositive_line_qty`,
  `invalid_line_price`, `negative_line_price`.

Warnings:

* `partial_fulfillment_stale`, `pending_payment_stale`,
  `authorized_not_captured` (authorizations expire).
* `paid_no_paid_at`, `fulfilled_no_fulfilled_at`,
  `refunded_no_amount`, `cancelled_paid_no_refund`.
* `discount_over_subtotal`, `discount_code_no_amount`,
  `zero_total_paid`.
* `paid_no_email`, `missing_currency`,
  `created_in_future`.
* `incomplete_shipping_address`, `no_shipping_method`
  for unfulfilled orders whose lines require shipping.
* `missing_line_sku`, `missing_line_price`,
  `line_fulfillment_mismatch`.
* `suspect_duplicate_orders`: same email, same total,
  same creation date under different order names, the
  double-checkout pattern.
* `test_order`: tagged test, exclude from revenue.
* `high_value_unfulfilled` (only with `--high-value X`):
  an unfulfilled, non-cancelled order whose Total is
  at or above X in its own currency. The warning names
  the amount and currency so the expensive pile gets
  worked first. Fulfilled and cancelled orders never
  warn.

The report also prints financial and fulfillment
status counts, order totals grouped by currency
(never summed across currencies), a health score
(100 minus (100 times errors plus 20 times warnings)
divided by orders, floored at 0), the top five fix
codes, and findings grouped by code with row number,
order name, message and fix hint.

## Example

`samples/sample.csv` is a seeded export: 8 rows,
7 orders, 8 line items, audited as of 2026-12-12.

```bash
python3 shopify_order_doctor.py samples/sample.csv --as-of 2026-12-12
echo $?
```

Real captured output:

```text
shopify-order-doctor 1.0.0
Rows: 8  Orders: 7  Line items: 8
Audit date: 2026-12-12  Stale limit: 3 days  Pending limit: 7 days
Health score: 0/100
Errors: 9  Warnings: 8

Financial status:
  authorized           1
  paid                 4
  pending              1
  refunded             1
Fulfillment status:
  fulfilled            3
  partial              1
  unfulfilled          3
Order totals by currency (never summed across):
  EUR             12.50  (1 orders)
  GBP             85.00  (1 orders)
  US              25.00  (1 orders)
  USD            127.38  (4 orders)
Fulfillment lag (hours, Created to Fulfilled):
  median -8.50  p90 3.10  (2 orders)
  slowest #1006        6.00 hours
  slowest #1004        -23.00 hours
  excluded (missing a date): 5

Top fixes:
  paid_unfulfilled_stale x1
  total_mismatch x1
  invalid_currency x1
  invalid_email x1
  paid_no_paid_at x1

Findings:
[ERROR] cancelled_but_fulfilled x1
  row 5 #1004: Order has a Cancelled at date but Fulfillment Status is fulfilled
    fix: Decide which is true; a cancelled order should not ship, a shipped order should not be cancelled.
[ERROR] fulfilled_before_created x1
  row 5 #1004: Fulfilled at is before Created at
    fix: Check for a timezone or import error in the dates.
[ERROR] invalid_currency x1
  row 3 #1002: Currency 'US' is not a three letter code
    fix: Use an ISO code like USD, EUR or GBP.
[ERROR] invalid_email x1
  row 3 #1002: Email 'not-an-email' does not look like an email address
    fix: Fix the address or the customer gets no updates.
[ERROR] invalid_line_qty x1
  row 4 #1003: Lineitem quantity '1.00' is not a whole number
    fix: Quantities are whole units; check for a spreadsheet decimal like 2.00.
[ERROR] invalid_money x1
  row 4 #1003: Subtotal value '10,50' is not a plain number (comma decimal)
    fix: Write amounts as plain decimals like 49.99, no currency symbol, thousands comma or comma decimal.
[ERROR] paid_unfulfilled_stale x1
  row 2 #1001: Paid order is still unfulfilled 22 days after creation (limit 3); this is the pile that triggers payout reviews and chargebacks
    fix: Ship it, add tracking if it already shipped, or message the customer with a date.
[ERROR] refund_over_total x1
  row 5 #1004: Refunded Amount 45.00 is larger than Total 30.00
    fix: A refund cannot exceed what was charged; check for a duplicated refund row.
[ERROR] total_mismatch x1
  row 3 #1002: Subtotal + Shipping + Taxes - Discount = 20.00 but Total is 25.00 (difference 5.00)
    fix: Find the edited or missing component before this file reaches accounting.
[WARNING] authorized_not_captured x1
  row 6 #1005: Payment was authorized 17 days ago and never captured (limit 7); authorizations expire
    fix: Capture the payment or void the authorization.
[WARNING] fulfilled_no_fulfilled_at x1
  row 3 #1002: Fulfillment Status is fulfilled but Fulfilled at is empty
    fix: Fill Fulfilled at so delivery promises can be measured.
[WARNING] line_fulfillment_mismatch x1
  row 3 #1002: Order is fulfilled but line 'Poster' is unfulfilled
    fix: Align the line status with the order status.
[WARNING] missing_line_sku x1
  row 3 #1002: Line item 'Poster' has no SKU
    fix: SKUs are how a 3PL matches the pick to stock.
[WARNING] paid_no_paid_at x1
  row 3 #1002: Financial Status is paid but Paid at is empty
    fix: Fill Paid at so payout reconciliation can match it.
[WARNING] partial_fulfillment_stale x1
  row 6 #1005: Order is partially fulfilled 17 days after creation (limit 3)
    fix: Ship the remaining items or tell the customer when they will go.
[WARNING] pending_payment_stale x1
  row 4 #1003: Payment has been pending 41 days (limit 7)
    fix: Chase the payment or cancel the order so stock is released.
[WARNING] suspect_duplicate_orders x1
  file #1006: Orders #1006, #1007 share email kim@example.com, total 19.20 and creation date 2026-12-11; possible double checkout
    fix: Ask the customer before shipping both.
```

Exit code: 1 (9 errors, 8 warnings, health 0/100).

`samples/clean.csv` (2 orders) reports health
100/100, 0 errors, 0 warnings, exit 0, including
under `--strict`. `samples/warnings-only.csv`
reports 0 errors and 4 warnings: exit 0 by default,
exit 1 under `--strict`.

## Judgment calls

* A new order starts when Name is set and either
  differs from the previous order or carries its own
  Created at. The second case is also the duplicate
  order error, because Shopify writes order-level
  fields once per order.
* Blank Fulfillment Status means unfulfilled, matching
  Shopify's export for orders with no fulfillment.
* Age limits compare whole days against `--as-of`:
  exactly at the limit passes, one day past fails.
  Defaults are 3 days for paid unfulfilled (a long
  weekend) and 7 for pending or authorized payments.
  Made-to-order shops should raise `--stale-days`.
* Money compares with a 0.02 tolerance by default so
  tax rounding does not cry wolf; the boundary is
  tested at exactly 0.02 (passes) and 0.03 (fails).
* The line sum check is skipped when any line price
  or quantity is unreadable, instead of reporting a
  second, misleading mismatch.
* Suspect duplicates need email, total and creation
  date to all match, so repeat customers buying the
  same item on different days never trip it.
* Currency totals are grouped, never converted or
  summed across currencies. An invalid currency code
  still gets its own group so the money stays visible.
* `--diff` compares orders by Name using the first
  record when a name appears twice. Statuses compare
  case-insensitively and Total compares as a parsed
  amount, so `27.0` against `27.00` is unchanged. Only
  Financial Status, Fulfillment Status and Total count
  as changes; an unparseable Total compares as its raw
  text. The old file is grouped with the same rules as
  the new one, but its own findings are not reported.
* `--high-value X` compares the order Total against X
  within the order currency only and never converts.
  Exactly at X warns; below X does not. Blank
  Fulfillment Status counts as unfulfilled, matching
  the convention above.

## Development

```bash
python3 -m unittest discover -s tests -v
```

132 tests, standard library only, covering money and
date parsing, total and line-sum boundaries, status
and date contradictions, age-limit boundaries,
high-value threshold boundaries, line grouping,
duplicate detection, diff added / removed /
changed / unchanged cases, and the CLI exit codes,
JSON, CSV and `--out` paths.

## License

MIT. Copyright (c) 2026 Amir Hussain.
