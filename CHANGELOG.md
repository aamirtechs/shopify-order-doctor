# Changelog

## Unreleased

* `--diff OLD.csv` compares the new export against an
  older one by order Name: orders added and removed
  are listed, and shared orders whose Financial
  Status, Fulfillment Status or Total changed are
  reported with old and new values. Text output gains
  a diff section, JSON gains a `diff` block with
  `old_file`, `added`, `removed`, `changed` (per-field
  `old` / `new`) and `unchanged`, and CSV gains
  `diff_added`, `diff_removed` and `diff_changed`
  rows. The normal audit of the new file still runs
  and still decides the exit code; running without
  `--diff` is unchanged.
* Report: fulfillment lag statistics. For orders with
  both Created at and Fulfilled at, the report shows
  the median and 90th percentile lag in hours plus the
  slowest five orders, in text and in the JSON
  `fulfillment_lag_hours` block. Orders missing either
  date, or with Fulfilled at before Created at
  (negative lag), are excluded and counted
  separately, never treated as zero.
* Added `--high-value X` (off by default). When set,
  an unfulfilled, non-cancelled order whose Total is
  at or above X warns as `high_value_unfulfilled`,
  naming the amount and currency. The threshold is
  compared within the order currency only and amounts
  are never converted. Fulfilled and cancelled orders
  never warn, and output without the flag is
  unchanged. Tests cover the boundary at exactly X.

## 1.0.0 - 2026-12-12

Initial release.

* Offline audit of one Shopify orders CSV export in
  the native shape: one order over one row per line
  item, order-level fields on the first row. Header
  matching is case-insensitive. A file missing Name,
  Financial Status, Fulfillment Status, Total or
  Created at is rejected with exit 2.
* Errors: duplicate order name with its own Created
  at, line rows before any order, orders with no line
  items, invalid financial, fulfillment and line
  fulfillment statuses, invalid or negative money,
  missing total, total mismatch (Subtotal + Shipping
  + Taxes - Discount Amount against Total), line sum
  mismatch (quantity times price against Subtotal),
  refund over total, paid unfulfilled past the stale
  limit, cancelled but fulfilled, paid, fulfilled or
  cancelled before created, invalid or missing dates,
  invalid currency, invalid email, missing line name
  or quantity, decimal or non-positive line quantity,
  invalid or negative line price.
* Warnings: partial fulfillment, pending payment and
  authorized-not-captured past their limits, paid
  with no Paid at, fulfilled with no Fulfilled at,
  refunded with no amount, cancelled paid with no
  refund, discount over subtotal, discount code with
  no amount, zero total paid, paid with no email,
  missing currency, created in future, incomplete
  shipping address, no shipping method, missing line
  SKU or price, line fulfillment mismatch, suspect
  duplicate orders (same email, total and creation
  date), test-tagged orders.
* Report: rows, orders, line items, audit date and
  limits, health score (100 minus (100 times errors
  plus 20 times warnings) divided by orders, floored
  at 0), financial and fulfillment status counts,
  order totals by currency (never summed across),
  top five fix codes, findings grouped by code with
  row, order, message and fix hint.
* Flags: `--format text|json|csv`, `--json`,
  `--check`, `--strict`, `--fail-on
  error|warning|never`, `--as-of`, `--stale-days`
  (default 3), `--pending-days` (default 7),
  `--tolerance` (default 0.02), `--verbose`,
  `--max-examples`, `--out`. Exit codes 0 clean at
  the fail level, 1 findings at or above it, 2 file
  or usage error.
* Samples: `samples/clean.csv` (2 orders, health
  100, exit 0), `samples/warnings-only.csv` (0
  errors, 4 warnings), `samples/sample.csv` (8 rows,
  7 orders, 9 errors, 8 warnings at --as-of
  2026-12-12).
* Judgment calls: a repeated order name with its own
  Created at starts a new order record and errors as
  a duplicate; blank Fulfillment Status means
  unfulfilled; age limits pass exactly at the limit
  and fail one day past; money tolerance defaults to
  0.02; the line sum check is skipped when a line
  price or quantity is unreadable; suspect duplicates
  need email, total and creation date to all match;
  currency totals are grouped, never converted.
* Zero dependencies, Python 3.9 or newer. 88 tests.
