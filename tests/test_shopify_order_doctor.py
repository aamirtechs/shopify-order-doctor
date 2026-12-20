import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import shopify_order_doctor as sod

COLS = ["Name", "Email", "Financial Status", "Paid at",
        "Fulfillment Status", "Fulfilled at", "Currency", "Subtotal",
        "Shipping", "Taxes", "Total", "Discount Code",
        "Discount Amount", "Shipping Method", "Created at",
        "Lineitem quantity", "Lineitem name", "Lineitem price",
        "Lineitem sku", "Lineitem requires shipping",
        "Lineitem fulfillment status", "Shipping Name",
        "Shipping Address1", "Shipping City", "Shipping Zip",
        "Shipping Country", "Cancelled at", "Refunded Amount", "Tags"]

BASE = {
    "Name": "#1", "Email": "a@example.com", "Financial Status": "paid",
    "Paid at": "2026-12-11 10:05:00 +0000",
    "Fulfillment Status": "fulfilled",
    "Fulfilled at": "2026-12-11 15:00:00 +0000", "Currency": "USD",
    "Subtotal": "20.00", "Shipping": "5.00", "Taxes": "2.00",
    "Total": "27.00", "Shipping Method": "Standard",
    "Created at": "2026-12-11 10:00:00 +0000",
    "Lineitem quantity": "2", "Lineitem name": "Mug",
    "Lineitem price": "10.00", "Lineitem sku": "MUG-1",
    "Lineitem requires shipping": "true",
    "Lineitem fulfillment status": "fulfilled",
    "Shipping Name": "Jane", "Shipping Address1": "1 Main St",
    "Shipping City": "Austin", "Shipping Zip": "78701",
    "Shipping Country": "US",
}

OPTS = {"as_of": date(2026, 12, 12), "stale_days": 3,
        "pending_days": 7, "tolerance": 0.02, "high_value": None,
        "verbose": True, "max_examples": 3}


def codes_for(rows, opts=None):
    records = []
    for i, row in enumerate(rows, start=2):
        rec = {"_row": i}
        for col in COLS:
            key = None
            for field, spellings in sod.FIELD_HEADERS.items():
                if col.lower() in spellings:
                    key = field
                    break
            if key:
                rec[key] = row.get(col, "")
        records.append(rec)
    orders, findings = sod.audit(records, COLS, opts or OPTS)
    return [f.code for f in findings], findings, orders


def one(**over):
    row = dict(BASE)
    row.update(over)
    return codes_for([row])[0]


def total_row(total, **over):
    # Unfulfilled row whose Total, Subtotal and line sum all agree:
    # Shipping 5.00 + Taxes 2.00, quantity 2.
    total_dec = Decimal(total)
    subtotal = total_dec - Decimal("7.00")
    row = dict(BASE)
    row.update({
        "Subtotal": format(subtotal, "f"),
        "Total": total,
        "Lineitem price": format(subtotal / 2, "f"),
        "Fulfillment Status": "unfulfilled",
        "Fulfilled at": "",
        "Lineitem fulfillment status": "unfulfilled",
    })
    row.update(over)
    return row


class TestParsing(unittest.TestCase):
    def test_money_plain(self):
        self.assertEqual(sod.parse_money("49.99"), (Decimal("49.99"), None))

    def test_money_blank(self):
        self.assertEqual(sod.parse_money(""), (None, None))

    def test_money_comma_decimal(self):
        self.assertEqual(sod.parse_money("10,50")[1], "comma_decimal")

    def test_money_thousands(self):
        self.assertEqual(sod.parse_money("1,234.56")[1],
                         "thousands_separator")

    def test_money_symbol(self):
        self.assertEqual(sod.parse_money("$9.99")[1], "currency_symbol")

    def test_money_negative_parses(self):
        self.assertEqual(sod.parse_money("-5.00")[0], Decimal("-5.00"))

    def test_datetime_iso_offset(self):
        dt = sod.parse_datetime("2026-12-11 10:00:00 +0000")
        self.assertEqual(dt.year, 2026)

    def test_datetime_z(self):
        self.assertIsNotNone(sod.parse_datetime("2026-12-11T10:00:00Z"))

    def test_datetime_date_only(self):
        self.assertIsNotNone(sod.parse_datetime("2026-12-11"))

    def test_datetime_garbage(self):
        self.assertIsNone(sod.parse_datetime("yesterday-ish"))

    def test_datetime_blank(self):
        self.assertIsNone(sod.parse_datetime(""))


class TestCleanAndMoney(unittest.TestCase):
    def test_base_is_clean(self):
        self.assertEqual(one(), [])

    def test_total_mismatch(self):
        self.assertIn("total_mismatch", one(Total="30.00"))

    def test_total_within_tolerance(self):
        self.assertNotIn("total_mismatch", one(Total="27.01"))

    def test_total_at_tolerance_edge(self):
        self.assertNotIn("total_mismatch", one(Total="27.02"))

    def test_total_past_tolerance(self):
        self.assertIn("total_mismatch", one(Total="27.03"))

    def test_discount_counts_in_total(self):
        codes = one(**{"Discount Code": "SAVE", "Discount Amount": "2.00",
                       "Total": "25.00"})
        self.assertNotIn("total_mismatch", codes)

    def test_discount_over_subtotal(self):
        codes = one(**{"Discount Amount": "25.00", "Total": "2.00"})
        self.assertIn("discount_over_subtotal", codes)

    def test_discount_code_no_amount(self):
        self.assertIn("discount_code_no_amount",
                      one(**{"Discount Code": "SAVE"}))

    def test_negative_total(self):
        self.assertIn("negative_money", one(Total="-1.00"))

    def test_invalid_money_comma(self):
        self.assertIn("invalid_money", one(Subtotal="20,00"))

    def test_missing_total(self):
        self.assertIn("missing_total", one(Total=""))

    def test_refund_over_total(self):
        self.assertIn("refund_over_total",
                      one(**{"Refunded Amount": "30.00"}))

    def test_refund_equal_total_ok(self):
        codes = one(**{"Financial Status": "refunded",
                       "Refunded Amount": "27.00"})
        self.assertNotIn("refund_over_total", codes)

    def test_refunded_no_amount(self):
        codes = one(**{"Financial Status": "refunded"})
        self.assertIn("refunded_no_amount", codes)

    def test_zero_total_paid(self):
        codes = one(Subtotal="0.00", Shipping="0.00", Taxes="0.00",
                    Total="0.00", **{"Lineitem price": "0.00"})
        self.assertIn("zero_total_paid", codes)

    def test_line_sum_mismatch(self):
        self.assertIn("line_sum_mismatch",
                      one(**{"Lineitem price": "9.00"}))

    def test_line_sum_matches(self):
        self.assertNotIn("line_sum_mismatch", one())


class TestStatusesAndDates(unittest.TestCase):
    def test_invalid_financial(self):
        self.assertIn("invalid_financial_status",
                      one(**{"Financial Status": "done"}))

    def test_invalid_fulfillment(self):
        self.assertIn("invalid_fulfillment_status",
                      one(**{"Fulfillment Status": "shipped"}))

    def test_blank_fulfillment_ok(self):
        codes = one(**{"Fulfillment Status": "",
                       "Lineitem fulfillment status": ""})
        self.assertNotIn("invalid_fulfillment_status", codes)

    def test_invalid_currency(self):
        self.assertIn("invalid_currency", one(Currency="US"))

    def test_lowercase_currency_invalid(self):
        self.assertIn("invalid_currency", one(Currency="usd"))

    def test_missing_currency(self):
        self.assertIn("missing_currency", one(Currency=""))

    def test_invalid_email(self):
        self.assertIn("invalid_email", one(Email="nope"))

    def test_paid_no_email(self):
        self.assertIn("paid_no_email", one(Email=""))

    def test_pending_no_email_ok(self):
        codes = one(Email="", **{"Financial Status": "pending",
                                 "Paid at": ""})
        self.assertNotIn("paid_no_email", codes)

    def test_invalid_date(self):
        self.assertIn("invalid_date", one(**{"Created at": "soon"}))

    def test_missing_created(self):
        self.assertIn("missing_created_at", one(**{"Created at": ""}))

    def test_paid_before_created(self):
        codes = one(**{"Paid at": "2026-12-10 10:00:00 +0000"})
        self.assertIn("paid_before_created", codes)

    def test_fulfilled_before_created(self):
        codes = one(**{"Fulfilled at": "2026-12-10 10:00:00 +0000"})
        self.assertIn("fulfilled_before_created", codes)

    def test_cancelled_before_created(self):
        codes = one(**{"Cancelled at": "2026-12-10 10:00:00 +0000",
                       "Fulfillment Status": "unfulfilled",
                       "Lineitem fulfillment status": "unfulfilled"})
        self.assertIn("cancelled_before_created", codes)

    def test_cancelled_but_fulfilled(self):
        codes = one(**{"Cancelled at": "2026-12-12 10:00:00 +0000"})
        self.assertIn("cancelled_but_fulfilled", codes)

    def test_cancelled_paid_no_refund(self):
        codes = one(**{"Cancelled at": "2026-12-12 10:00:00 +0000",
                       "Fulfillment Status": "unfulfilled",
                       "Lineitem fulfillment status": "unfulfilled"})
        self.assertIn("cancelled_paid_no_refund", codes)

    def test_paid_no_paid_at(self):
        self.assertIn("paid_no_paid_at", one(**{"Paid at": ""}))

    def test_fulfilled_no_fulfilled_at(self):
        self.assertIn("fulfilled_no_fulfilled_at",
                      one(**{"Fulfilled at": ""}))

    def test_created_in_future(self):
        codes = one(**{"Created at": "2026-12-20 10:00:00 +0000",
                       "Paid at": "2026-12-20 10:05:00 +0000",
                       "Fulfilled at": "2026-12-20 15:00:00 +0000"})
        self.assertIn("created_in_future", codes)


class TestAgeChecks(unittest.TestCase):
    def stale_order(self, created):
        return one(**{"Created at": created,
                      "Paid at": created,
                      "Fulfillment Status": "unfulfilled",
                      "Fulfilled at": "",
                      "Lineitem fulfillment status": "unfulfilled"})

    def test_paid_unfulfilled_stale(self):
        self.assertIn("paid_unfulfilled_stale",
                      self.stale_order("2026-12-01 10:00:00 +0000"))

    def test_paid_unfulfilled_at_limit_ok(self):
        # Created 2026-12-09, audit 2026-12-12: exactly 3 days.
        self.assertNotIn("paid_unfulfilled_stale",
                         self.stale_order("2026-12-09 10:00:00 +0000"))

    def test_paid_unfulfilled_past_limit(self):
        self.assertIn("paid_unfulfilled_stale",
                      self.stale_order("2026-12-08 10:00:00 +0000"))

    def test_cancelled_not_stale(self):
        codes = one(**{"Created at": "2026-11-01 10:00:00 +0000",
                       "Paid at": "2026-11-01 10:05:00 +0000",
                       "Fulfillment Status": "unfulfilled",
                       "Fulfilled at": "",
                       "Lineitem fulfillment status": "unfulfilled",
                       "Cancelled at": "2026-11-02 10:00:00 +0000",
                       "Refunded Amount": "27.00"})
        self.assertNotIn("paid_unfulfilled_stale", codes)

    def test_partial_stale(self):
        codes = one(**{"Created at": "2026-12-01 10:00:00 +0000",
                       "Paid at": "2026-12-01 10:05:00 +0000",
                       "Fulfillment Status": "partial",
                       "Fulfilled at": ""})
        self.assertIn("partial_fulfillment_stale", codes)

    def test_pending_stale(self):
        codes = one(**{"Financial Status": "pending", "Paid at": "",
                       "Created at": "2026-12-01 10:00:00 +0000",
                       "Fulfillment Status": "unfulfilled",
                       "Fulfilled at": "",
                       "Lineitem fulfillment status": "unfulfilled"})
        self.assertIn("pending_payment_stale", codes)

    def test_pending_at_limit_ok(self):
        codes = one(**{"Financial Status": "pending", "Paid at": "",
                       "Created at": "2026-12-05 10:00:00 +0000",
                       "Fulfillment Status": "unfulfilled",
                       "Fulfilled at": "",
                       "Lineitem fulfillment status": "unfulfilled"})
        self.assertNotIn("pending_payment_stale", codes)

    def test_authorized_not_captured(self):
        codes = one(**{"Financial Status": "authorized",
                       "Created at": "2026-12-01 10:00:00 +0000",
                       "Paid at": "2026-12-01 10:05:00 +0000"})
        self.assertIn("authorized_not_captured", codes)

    def test_custom_stale_days(self):
        opts = dict(OPTS, stale_days=30)
        row = dict(BASE)
        row.update({"Created at": "2026-12-01 10:00:00 +0000",
                    "Paid at": "2026-12-01 10:05:00 +0000",
                    "Fulfillment Status": "unfulfilled",
                    "Fulfilled at": "",
                    "Lineitem fulfillment status": "unfulfilled"})
        codes, _, _ = codes_for([row], opts)
        self.assertNotIn("paid_unfulfilled_stale", codes)


class TestHighValue(unittest.TestCase):
    def hv(self, row, threshold=500):
        opts = dict(OPTS, high_value=threshold)
        return codes_for([row], opts)

    def test_above_threshold_warns(self):
        codes, findings, _ = self.hv(total_row("600.00"))
        self.assertIn("high_value_unfulfilled", codes)
        finding = [f for f in findings
                   if f.code == "high_value_unfulfilled"][0]
        self.assertEqual(finding.severity, "warning")
        self.assertIn("600.00", finding.message)
        self.assertIn("USD", finding.message)

    def test_below_threshold_no_warn(self):
        codes, _, _ = self.hv(total_row("400.00"))
        self.assertNotIn("high_value_unfulfilled", codes)

    def test_exactly_at_threshold_warns(self):
        codes, _, _ = self.hv(total_row("500.00"))
        self.assertIn("high_value_unfulfilled", codes)

    def test_just_below_threshold_no_warn(self):
        codes, _, _ = self.hv(total_row("499.99"))
        self.assertNotIn("high_value_unfulfilled", codes)

    def test_fulfilled_never_warns(self):
        row = total_row("600.00",
                        **{"Fulfillment Status": "fulfilled",
                           "Fulfilled at": "2026-12-11 15:00:00 +0000",
                           "Lineitem fulfillment status": "fulfilled"})
        codes, _, _ = self.hv(row)
        self.assertNotIn("high_value_unfulfilled", codes)

    def test_cancelled_never_warns(self):
        row = total_row("600.00",
                        **{"Cancelled at": "2026-12-12 10:00:00 +0000",
                           "Refunded Amount": "600.00"})
        codes, _, _ = self.hv(row)
        self.assertNotIn("high_value_unfulfilled", codes)

    def test_partial_does_not_warn(self):
        row = total_row("600.00",
                        **{"Fulfillment Status": "partial",
                           "Lineitem fulfillment status": "partial"})
        codes, _, _ = self.hv(row)
        self.assertNotIn("high_value_unfulfilled", codes)

    def test_without_flag_no_warn(self):
        codes, _, _ = codes_for([total_row("600.00")])
        self.assertNotIn("high_value_unfulfilled", codes)
        codes, _, _ = self.hv(total_row("600.00"), threshold=None)
        self.assertNotIn("high_value_unfulfilled", codes)

    def test_blank_fulfillment_counts_as_unfulfilled(self):
        row = total_row("600.00",
                        **{"Fulfillment Status": "",
                           "Lineitem fulfillment status": ""})
        codes, _, _ = self.hv(row)
        self.assertIn("high_value_unfulfilled", codes)

    def test_other_currency_compared_without_conversion(self):
        codes, findings, _ = self.hv(total_row("600.00", Currency="EUR"))
        self.assertIn("high_value_unfulfilled", codes)
        finding = [f for f in findings
                   if f.code == "high_value_unfulfilled"][0]
        self.assertIn("EUR", finding.message)


class TestLinesAndGrouping(unittest.TestCase):
    def test_missing_line_name(self):
        self.assertIn("missing_line_name",
                      one(**{"Lineitem name": ""}))

    def test_missing_line_qty(self):
        self.assertIn("missing_line_qty",
                      one(**{"Lineitem quantity": ""}))

    def test_decimal_line_qty(self):
        self.assertIn("invalid_line_qty",
                      one(**{"Lineitem quantity": "2.00"}))

    def test_zero_line_qty(self):
        self.assertIn("nonpositive_line_qty",
                      one(**{"Lineitem quantity": "0"}))

    def test_negative_line_price(self):
        self.assertIn("negative_line_price",
                      one(**{"Lineitem price": "-10.00"}))

    def test_missing_line_price(self):
        self.assertIn("missing_line_price",
                      one(**{"Lineitem price": ""}))

    def test_missing_line_sku(self):
        self.assertIn("missing_line_sku", one(**{"Lineitem sku": ""}))

    def test_invalid_line_fulfillment(self):
        self.assertIn("invalid_line_fulfillment",
                      one(**{"Lineitem fulfillment status": "sent"}))

    def test_line_mismatch_order_fulfilled(self):
        codes = one(**{"Lineitem fulfillment status": "unfulfilled"})
        self.assertIn("line_fulfillment_mismatch", codes)

    def test_line_mismatch_order_unfulfilled(self):
        codes = one(**{"Fulfillment Status": "unfulfilled",
                       "Fulfilled at": ""})
        self.assertIn("line_fulfillment_mismatch", codes)

    def test_no_line_items(self):
        codes = one(**{"Lineitem name": "", "Lineitem quantity": "",
                       "Lineitem price": "", "Lineitem sku": ""})
        self.assertIn("no_line_items", codes)

    def test_second_line_row_grouped(self):
        first = dict(BASE)
        second = {c: "" for c in COLS}
        second.update({"Lineitem quantity": "1",
                       "Lineitem name": "Saucer",
                       "Lineitem price": "5.00",
                       "Lineitem sku": "SCR-1",
                       "Lineitem requires shipping": "true",
                       "Lineitem fulfillment status": "fulfilled"})
        first["Subtotal"] = "25.00"
        first["Total"] = "32.00"
        codes, _, orders = codes_for([first, second])
        self.assertEqual(len(orders), 1)
        self.assertEqual(len(orders[0]["lines"]), 2)
        self.assertEqual(codes, [])

    def test_duplicate_order(self):
        codes, _, orders = codes_for([dict(BASE), dict(BASE)])
        self.assertIn("duplicate_order", codes)
        self.assertEqual(len(orders), 2)

    def test_line_before_order(self):
        row = {c: "" for c in COLS}
        row.update({"Lineitem quantity": "1", "Lineitem name": "Mug",
                    "Lineitem price": "10.00"})
        codes, _, _ = codes_for([row])
        self.assertIn("line_before_order", codes)

    def test_suspect_duplicate_orders(self):
        a = dict(BASE)
        b = dict(BASE)
        b["Name"] = "#2"
        codes, _, _ = codes_for([a, b])
        self.assertIn("suspect_duplicate_orders", codes)

    def test_same_email_different_total_ok(self):
        a = dict(BASE)
        b = dict(BASE)
        b["Name"] = "#2"
        b["Total"] = "28.00"
        b["Subtotal"] = "21.00"
        b["Lineitem price"] = "10.50"
        codes, _, _ = codes_for([a, b])
        self.assertNotIn("suspect_duplicate_orders", codes)

    def test_incomplete_shipping_address(self):
        codes = one(**{"Fulfillment Status": "unfulfilled",
                       "Fulfilled at": "",
                       "Lineitem fulfillment status": "unfulfilled",
                       "Shipping Zip": "", "Shipping Country": ""})
        self.assertIn("incomplete_shipping_address", codes)

    def test_no_shipping_method(self):
        codes = one(**{"Fulfillment Status": "unfulfilled",
                       "Fulfilled at": "",
                       "Lineitem fulfillment status": "unfulfilled",
                       "Shipping Method": ""})
        self.assertIn("no_shipping_method", codes)

    def test_digital_order_no_address_needed(self):
        codes = one(**{"Lineitem requires shipping": "false",
                       "Shipping Name": "", "Shipping Address1": "",
                       "Shipping City": "", "Shipping Zip": "",
                       "Shipping Country": "", "Shipping Method": ""})
        self.assertNotIn("incomplete_shipping_address", codes)
        self.assertNotIn("no_shipping_method", codes)

    def test_test_order_tag(self):
        self.assertIn("test_order", one(Tags="test, wholesale"))


class TestCli(unittest.TestCase):
    def run_cli(self, rows, extra=None):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".csv", delete=False, newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLS)
            writer.writeheader()
            for row in rows:
                writer.writerow({c: row.get(c, "") for c in COLS})
            path = fh.name
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                code = sod.main([path, "--as-of", "2026-12-12"]
                                + (extra or []))
            return code, out.getvalue()
        finally:
            os.unlink(path)

    def test_clean_exit_zero(self):
        code, text = self.run_cli([BASE])
        self.assertEqual(code, 0)
        self.assertIn("Health score: 100/100", text)

    def test_error_exit_one(self):
        row = dict(BASE, Total="99.00")
        code, _ = self.run_cli([row])
        self.assertEqual(code, 1)

    def test_warning_exit_zero_default(self):
        row = dict(BASE, **{"Lineitem sku": ""})
        code, _ = self.run_cli([row])
        self.assertEqual(code, 0)

    def test_warning_strict_exit_one(self):
        row = dict(BASE, **{"Lineitem sku": ""})
        code, _ = self.run_cli([row], ["--strict"])
        self.assertEqual(code, 1)

    def test_fail_on_never(self):
        row = dict(BASE, Total="99.00")
        code, _ = self.run_cli([row], ["--fail-on", "never"])
        self.assertEqual(code, 0)

    def test_json_output(self):
        code, text = self.run_cli([BASE], ["--json"])
        data = json.loads(text)
        self.assertEqual(data["summary"]["orders"], 1)
        self.assertEqual(data["findings"], [])

    def test_csv_format(self):
        row = dict(BASE, Total="99.00")
        code, text = self.run_cli([row], ["--format", "csv"])
        self.assertIn("total_mismatch", text)
        self.assertTrue(text.startswith("severity,code"))

    def test_missing_file_exit_two(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = sod.main(["/nonexistent/orders.csv"])
        self.assertEqual(code, 2)

    def test_wrong_file_exit_two(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".csv", delete=False) as fh:
            fh.write("a,b\n1,2\n")
            path = fh.name
        try:
            with redirect_stderr(io.StringIO()):
                code = sod.main([path])
            self.assertEqual(code, 2)
        finally:
            os.unlink(path)

    def test_out_file(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".csv", delete=False, newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLS)
            writer.writeheader()
            writer.writerow({c: BASE.get(c, "") for c in COLS})
            path = fh.name
        out_path = path + ".txt"
        try:
            code = sod.main([path, "--as-of", "2026-12-12",
                             "--out", out_path])
            self.assertEqual(code, 0)
            with open(out_path) as fh:
                self.assertIn("shopify-order-doctor", fh.read())
        finally:
            os.unlink(path)
            os.unlink(out_path)

    def test_currency_totals_not_summed_across(self):
        a = dict(BASE)
        b = dict(BASE)
        b["Name"] = "#2"
        b["Currency"] = "EUR"
        b["Email"] = "b@example.com"
        code, text = self.run_cli([a, b], ["--json"])
        data = json.loads(text)
        self.assertEqual(data["summary"]["currency_totals"],
                         {"EUR": "27.00", "USD": "27.00"})

    def test_health_score_floor(self):
        rows = [dict(BASE, Total="99.00", Email="bad",
                     Currency="US", Name="#%d" % i)
                for i in range(5)]
        code, text = self.run_cli(rows, ["--json"])
        data = json.loads(text)
        self.assertGreaterEqual(data["summary"]["health_score"], 0)

    def test_high_value_cli_warns(self):
        code, text = self.run_cli([total_row("600.00")],
                                  ["--high-value", "500", "--json"])
        data = json.loads(text)
        codes = [f["code"] for f in data["findings"]]
        self.assertIn("high_value_unfulfilled", codes)
        self.assertEqual(code, 0)

    def test_high_value_cli_off_by_default(self):
        code, text = self.run_cli([total_row("600.00")])
        self.assertEqual(code, 0)
        self.assertNotIn("high_value_unfulfilled", text)

    def test_high_value_negative_rejected(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                sod.main(["orders.csv", "--high-value", "-1"])
        self.assertEqual(ctx.exception.code, 2)


class TestDiff(unittest.TestCase):
    def row(self, name="#1", **over):
        result = dict(BASE)
        result["Name"] = name
        result.update(over)
        return result

    def diff(self, old_rows, new_rows):
        old_orders = codes_for(old_rows)[2]
        new_orders = codes_for(new_rows)[2]
        return sod.diff_orders(old_orders, new_orders)

    def test_added_order(self):
        result = self.diff([self.row()], [self.row(), self.row("#2")])
        self.assertEqual(result["added"], ["#2"])
        self.assertEqual(result["removed"], [])
        self.assertEqual(result["changed"], [])
        self.assertEqual(result["unchanged"], ["#1"])

    def test_removed_order(self):
        result = self.diff([self.row(), self.row("#2")], [self.row()])
        self.assertEqual(result["added"], [])
        self.assertEqual(result["removed"], ["#2"])
        self.assertEqual(result["changed"], [])
        self.assertEqual(result["unchanged"], ["#1"])

    def test_unchanged_order(self):
        result = self.diff([self.row()], [self.row()])
        self.assertEqual(result["added"], [])
        self.assertEqual(result["removed"], [])
        self.assertEqual(result["changed"], [])
        self.assertEqual(result["unchanged"], ["#1"])

    def test_changed_financial_status_reports_old_and_new(self):
        old = [self.row(**{"Financial Status": "pending", "Paid at": ""})]
        new = [self.row()]
        result = self.diff(old, new)
        self.assertEqual(result["unchanged"], [])
        self.assertEqual(result["changed"], [
            {"name": "#1",
             "changes": {"financial_status": {"old": "pending",
                                               "new": "paid"}}}])

    def test_changed_fulfillment_status(self):
        old = [self.row(**{"Fulfillment Status": "unfulfilled",
                           "Fulfilled at": ""})]
        new = [self.row()]
        result = self.diff(old, new)
        self.assertEqual(result["changed"], [
            {"name": "#1",
             "changes": {"fulfillment_status": {"old": "unfulfilled",
                                                 "new": "fulfilled"}}}])

    def test_changed_blank_fulfillment_status(self):
        old = [self.row(**{"Fulfillment Status": "",
                           "Fulfilled at": ""})]
        new = [self.row()]
        result = self.diff(old, new)
        self.assertEqual(result["changed"][0]["changes"]
                         ["fulfillment_status"],
                         {"old": "", "new": "fulfilled"})

    def test_changed_total(self):
        result = self.diff([self.row()], [self.row(Total="28.00")])
        self.assertEqual(result["changed"], [
            {"name": "#1",
             "changes": {"total": {"old": "27.00", "new": "28.00"}}}])

    def test_changed_multiple_fields(self):
        old = [self.row(**{"Financial Status": "pending", "Paid at": "",
                           "Fulfillment Status": "unfulfilled",
                           "Fulfilled at": ""})]
        new = [self.row(Total="28.00")]
        result = self.diff(old, new)
        changes = result["changed"][0]["changes"]
        self.assertEqual(sorted(changes), ["financial_status",
                                            "fulfillment_status",
                                            "total"])

    def test_total_formatting_not_a_change(self):
        result = self.diff([self.row(Total="27.0")], [self.row()])
        self.assertEqual(result["changed"], [])
        self.assertEqual(result["unchanged"], ["#1"])

    def test_status_case_not_a_change(self):
        old = [self.row(**{"Financial Status": "Paid"})]
        result = self.diff(old, [self.row()])
        self.assertEqual(result["changed"], [])
        self.assertEqual(result["unchanged"], ["#1"])

    def test_multiline_order_counts_once(self):
        second_line = {c: "" for c in COLS}
        second_line.update({"Lineitem quantity": "1",
                            "Lineitem name": "Saucer",
                            "Lineitem price": "5.00",
                            "Lineitem sku": "SCR-1",
                            "Lineitem requires shipping": "true",
                            "Lineitem fulfillment status": "fulfilled"})
        new = [self.row(), second_line, self.row("#2")]
        result = self.diff([self.row()], new)
        self.assertEqual(result["added"], ["#2"])
        self.assertEqual(result["unchanged"], ["#1"])


class TestDiffCli(unittest.TestCase):
    def row(self, name="#1", **over):
        result = dict(BASE)
        result["Name"] = name
        result.update(over)
        return result

    def write_csv(self, rows, paths):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".csv", delete=False, newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLS)
            writer.writeheader()
            for row in rows:
                writer.writerow({c: row.get(c, "") for c in COLS})
            paths.append(fh.name)
            return fh.name

    def run_diff_cli(self, new_rows, old_rows, extra=None):
        paths = []
        new_path = self.write_csv(new_rows, paths)
        old_path = self.write_csv(old_rows, paths)
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                code = sod.main([new_path, "--as-of", "2026-12-12",
                                 "--diff", old_path] + (extra or []))
            return code, out.getvalue(), old_path
        finally:
            for path in paths:
                os.unlink(path)

    def test_json_gains_diff_block(self):
        old = [self.row(**{"Financial Status": "pending", "Paid at": ""}),
               self.row("#9")]
        new = [self.row(), self.row("#2")]
        code, text, old_path = self.run_diff_cli(new, old, ["--json"])
        data = json.loads(text)
        self.assertEqual(data["diff"]["old_file"], old_path)
        self.assertEqual(data["diff"]["added"], ["#2"])
        self.assertEqual(data["diff"]["removed"], ["#9"])
        self.assertEqual(data["diff"]["unchanged"], [])
        self.assertEqual(data["diff"]["changed"], [
            {"name": "#1",
             "changes": {"financial_status": {"old": "pending",
                                               "new": "paid"}}}])

    def test_text_lists_added_removed_changed(self):
        old = [self.row(**{"Fulfillment Status": "unfulfilled",
                           "Fulfilled at": ""}),
               self.row("#9")]
        new = [self.row(), self.row("#2", Email="b@example.com")]
        code, text, old_path = self.run_diff_cli(new, old)
        self.assertEqual(code, 0)
        self.assertIn("Diff against %s:" % old_path, text)
        self.assertIn("Added (1): #2", text)
        self.assertIn("Removed (1): #9", text)
        self.assertIn("#1: Fulfillment Status unfulfilled -> fulfilled",
                      text)
        self.assertIn("Health score: 100/100", text)

    def test_normal_audit_still_runs_with_diff(self):
        new = [self.row(Total="99.00")]
        code, text, _ = self.run_diff_cli(new, [self.row()], ["--json"])
        self.assertEqual(code, 1)
        data = json.loads(text)
        self.assertIn("total_mismatch",
                      [f["code"] for f in data["findings"]])
        self.assertEqual(data["diff"]["changed"], [
            {"name": "#1",
             "changes": {"total": {"old": "27.00", "new": "99.00"}}}])

    def test_no_diff_no_diff_block(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".csv", delete=False, newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLS)
            writer.writeheader()
            writer.writerow({c: BASE.get(c, "") for c in COLS})
            path = fh.name
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                code = sod.main([path, "--as-of", "2026-12-12", "--json"])
            data = json.loads(out.getvalue())
            self.assertNotIn("diff", data)
            out = io.StringIO()
            with redirect_stdout(out):
                code = sod.main([path, "--as-of", "2026-12-12"])
            self.assertNotIn("Diff against", out.getvalue())
        finally:
            os.unlink(path)

    def test_csv_format_includes_diff_rows(self):
        old = [self.row(**{"Financial Status": "pending", "Paid at": ""}),
               self.row("#9")]
        new = [self.row(), self.row("#2")]
        code, text, _ = self.run_diff_cli(new, old, ["--format", "csv"])
        self.assertIn("info,diff_added,0,#2", text)
        self.assertIn("info,diff_removed,0,#9", text)
        self.assertIn("info,diff_changed,0,#1,"
                      "Financial Status pending -> paid", text)

    def test_missing_diff_file_exit_two(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = sod.main([os.path.join(os.path.dirname(__file__),
                                          "..", "samples", "clean.csv"),
                             "--diff", "/nonexistent/old.csv"])
        self.assertEqual(code, 2)
        self.assertIn("/nonexistent/old.csv", err.getvalue())

    def test_invalid_diff_file_exit_two(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".csv", delete=False) as fh:
            fh.write("a,b\n1,2\n")
            path = fh.name
        samples = os.path.join(os.path.dirname(__file__), "..", "samples")
        try:
            with redirect_stderr(io.StringIO()):
                code = sod.main([os.path.join(samples, "clean.csv"),
                                 "--diff", path])
            self.assertEqual(code, 2)
        finally:
            os.unlink(path)

    def test_sample_against_clean_lists_added_and_removed(self):
        samples = os.path.join(os.path.dirname(__file__), "..", "samples")
        out = io.StringIO()
        with redirect_stdout(out):
            code = sod.main([os.path.join(samples, "sample.csv"),
                             "--as-of", "2026-12-12",
                             "--diff", os.path.join(samples, "clean.csv")])
        text = out.getvalue()
        self.assertEqual(code, 1)
        for name in ("#1001", "#1002", "#1003", "#1004", "#1005",
                     "#1006", "#1007"):
            self.assertIn(name, text)
        self.assertIn("Added (7):", text)
        self.assertIn("Removed (2): #2001, #2002", text)
        self.assertIn("Changed (0):", text)


class TestFulfillmentLag(unittest.TestCase):
    def lag_row(self, name, created_hours, fulfilled_hours, **over):
        row = dict(BASE, Name=name)
        created = datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(hours=created_hours)
        fulfilled = datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(hours=fulfilled_hours)
        row["Created at"] = created.strftime("%Y-%m-%d %H:%M:%S +0000")
        row["Fulfilled at"] = fulfilled.strftime("%Y-%m-%d %H:%M:%S +0000")
        row.update(over)
        return row

    def stats_for(self, rows):
        records = []
        for i, row in enumerate(rows, start=2):
            rec = {"_row": i}
            for col in COLS:
                for field, spellings in sod.FIELD_HEADERS.items():
                    if col.lower() in spellings:
                        rec[field] = row.get(col, "")
                        break
            records.append(rec)
        orders, findings = sod.audit(records, COLS, OPTS)
        return sod.summarize(orders, findings,
                             records)["fulfillment_lag_hours"]

    def test_known_lags_exact_median_and_p90(self):
        rows = [self.lag_row("#%d" % i, 0, lag)
                for i, lag in enumerate([1, 2, 3, 4, 10], start=1)]
        stats = self.stats_for(rows)
        self.assertEqual(stats["median"], 3.0)
        self.assertEqual(stats["p90"], 7.6)
        self.assertEqual(stats["orders_with_both_dates"], 5)
        self.assertEqual(stats["orders_excluded_missing_dates"], 0)

    def test_even_count_median(self):
        rows = [self.lag_row("#%d" % i, 0, lag)
                for i, lag in enumerate([1, 2, 3, 10], start=1)]
        stats = self.stats_for(rows)
        self.assertEqual(stats["median"], 2.5)
        self.assertEqual(stats["p90"], 7.9)

    def test_odd_count_median(self):
        rows = [self.lag_row("#%d" % i, 0, lag)
                for i, lag in enumerate([5, 1, 9], start=1)]
        stats = self.stats_for(rows)
        self.assertEqual(stats["median"], 5.0)
        self.assertEqual(stats["p90"], 8.2)

    def test_empty_case(self):
        stats = self.stats_for([])
        self.assertIsNone(stats["median"])
        self.assertIsNone(stats["p90"])
        self.assertEqual(stats["orders_with_both_dates"], 0)
        self.assertEqual(stats["orders_excluded_missing_dates"], 0)
        self.assertEqual(stats["slowest_orders"], [])

    def test_missing_fulfilled_at_excluded_not_zero(self):
        rows = [self.lag_row("#1", 0, 4),
                dict(BASE, Name="#2", **{"Fulfilled at": ""})]
        stats = self.stats_for(rows)
        self.assertEqual(stats["median"], 4.0)
        self.assertEqual(stats["orders_with_both_dates"], 1)
        self.assertEqual(stats["orders_excluded_missing_dates"], 1)
        self.assertEqual(len(stats["slowest_orders"]), 1)

    def test_missing_created_at_excluded(self):
        row = self.lag_row("#1", 0, 4, **{"Created at": ""})
        stats = self.stats_for([row])
        self.assertEqual(stats["orders_excluded_missing_dates"], 1)
        self.assertIsNone(stats["median"])

    def test_slowest_five_limited_and_ordered(self):
        rows = [self.lag_row("#%d" % i, 0, i * 10)
                for i in range(1, 8)]
        stats = self.stats_for(rows)
        slowest = stats["slowest_orders"]
        self.assertEqual(len(slowest), 5)
        self.assertEqual(slowest[0]["order"], "#7")
        self.assertEqual(slowest[0]["lag_hours"], 70.0)
        self.assertEqual([s["lag_hours"] for s in slowest],
                         [70.0, 60.0, 50.0, 40.0, 30.0])

    def test_json_block(self):
        rows = [self.lag_row("#1", 0, 4)]
        records = []
        for i, row in enumerate(rows, start=2):
            rec = {"_row": i}
            for col in COLS:
                for field, spellings in sod.FIELD_HEADERS.items():
                    if col.lower() in spellings:
                        rec[field] = row.get(col, "")
                        break
            records.append(rec)
        orders, findings = sod.audit(records, COLS, OPTS)
        summary = sod.summarize(orders, findings, records)
        self.assertIn("fulfillment_lag_hours", summary)
        self.assertEqual(summary["fulfillment_lag_hours"]["median"], 4.0)

    def test_text_render_shows_block(self):
        rows = [self.lag_row("#1", 0, 4)]
        records = []
        for i, row in enumerate(rows, start=2):
            rec = {"_row": i}
            for col in COLS:
                for field, spellings in sod.FIELD_HEADERS.items():
                    if col.lower() in spellings:
                        rec[field] = row.get(col, "")
                        break
            records.append(rec)
        orders, findings = sod.audit(records, COLS, OPTS)
        summary = sod.summarize(orders, findings, records)
        text = sod.render_text(summary, findings, OPTS)
        self.assertIn("median 4.00", text)
        self.assertIn("p90 4.00", text)

    def test_negative_lags_excluded_from_stats_and_counted(self):
        rows = [
            self.lag_row("#1", 0, 2),
            self.lag_row("#2", 0, 4),
            self.lag_row("#3", 0, 6),
            self.lag_row("#4", 10, 5),
            self.lag_row("#5", 4, 1),
        ]
        stats = self.stats_for(rows)
        self.assertEqual(stats["median"], 4.0)
        self.assertEqual(stats["p90"], 5.6)
        self.assertEqual(stats["orders_with_both_dates"], 3)
        self.assertEqual(stats["orders_excluded_missing_dates"], 0)
        self.assertEqual(stats["orders_excluded_negative_lag"], 2)
        self.assertEqual([s["order"] for s in stats["slowest_orders"]],
                         ["#3", "#2", "#1"])
        records = []
        for i, row in enumerate(rows, start=2):
            rec = {"_row": i}
            for col in COLS:
                for field, spellings in sod.FIELD_HEADERS.items():
                    if col.lower() in spellings:
                        rec[field] = row.get(col, "")
                        break
            records.append(rec)
        orders, findings = sod.audit(records, COLS, OPTS)
        summary = sod.summarize(orders, findings, records)
        text = sod.render_text(summary, findings, OPTS)
        self.assertIn("excluded (negative lag): 2", text)

    def test_only_negative_lags_gives_none_stats(self):
        stats = self.stats_for([self.lag_row("#1", 5, 2)])
        self.assertIsNone(stats["median"])
        self.assertIsNone(stats["p90"])
        self.assertEqual(stats["orders_with_both_dates"], 0)
        self.assertEqual(stats["orders_excluded_negative_lag"], 1)
        self.assertEqual(stats["slowest_orders"], [])

    def test_zero_lag_included(self):
        stats = self.stats_for([self.lag_row("#1", 4, 4)])
        self.assertEqual(stats["median"], 0.0)
        self.assertEqual(stats["p90"], 0.0)
        self.assertEqual(stats["orders_with_both_dates"], 1)
        self.assertEqual(stats["orders_excluded_negative_lag"], 0)


if __name__ == "__main__":
    unittest.main()
