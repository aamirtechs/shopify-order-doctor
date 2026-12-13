# Good first issues

Seeded issues for new contributors. File each one on GitHub with
the `good first issue` and `help wanted` labels.

## 1. Add a Matrixify orders alias set

Title: Add Matrixify column aliases to the header map

Description: Matrixify order exports use their own
column names, for example `Name`, `Email`,
`Financial Status` and `Line: Type`, `Line: Title`,
`Line: Quantity`, `Line: Price`, `Line: SKU`. Add a
Matrixify alias set to `FIELD_HEADERS` so a Matrixify
export audits without renaming columns first, and
skip non-product line types (shipping lines, discount
lines) when summing line items, since those rows are
not pickable items.

Difficulty: Easy

Acceptance criteria: a Matrixify-style fixture audits
with no missing-column error; shipping and discount
lines do not break the line sum check; the clean,
warnings-only and sample files report exactly as
before; README and CHANGELOG note the alias set;
tests cover the fixture and the skipped line types.

## 2. Add fulfillment lag statistics

Title: Report order-to-fulfillment time median and tail

Description: For fulfilled orders with both Created
at and Fulfilled at, compute the fulfillment lag in
hours and report the median, the 90th percentile and
the slowest five orders in text and JSON. Averages
hide the tail that generates "where is my order"
tickets; the median and the tail are the numbers a
3PL review actually needs. Orders missing either
date are excluded and counted separately.

Difficulty: Easy

Acceptance criteria: a fixture with known lags
reports the exact median and 90th percentile; orders
without Fulfilled at are excluded, not treated as
zero; JSON gains a `fulfillment_lag_hours` block;
existing sample outputs gain the new block without
changing any finding; tests cover even and odd
counts and the empty case.

## 3. Add a second-file diff mode

Title: Add a diff mode comparing two order exports

Description: Add a `--diff OLD.csv` flag that
compares two exports by order Name and reports
orders added, orders removed, and orders whose
Financial Status, Fulfillment Status or Total
changed. Weekly exports then answer "what moved"
without a spreadsheet VLOOKUP session. The normal
audit of the new file still runs.

Difficulty: Medium

Acceptance criteria: diffing the sample against the
clean file lists the added and removed order names;
a status change on a shared order is reported with
old and new values; JSON gains a `diff` block;
running without `--diff` is byte-identical to today;
tests cover added, removed, changed and unchanged.

## 4. Warn on high-value unfulfilled orders

Title: Add a --high-value threshold for unfulfilled orders

Description: A stuck 20 dollar order and a stuck
2,000 dollar order are not the same problem. Add a
`--high-value X` flag (off by default) that warns
when an unfulfilled, non-cancelled order total is at
or above X, naming the amount and currency, so the
expensive pile gets worked first. Compare within the
order currency only; do not convert.

Difficulty: Easy

Acceptance criteria: with `--high-value 500` a
600 USD unfulfilled order warns and a 400 USD one
does not; fulfilled and cancelled orders never warn;
without the flag output is unchanged; README flag
table and CHANGELOG updated; tests cover the
boundary at exactly X.
