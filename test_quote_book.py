"""Tests for quote_book. Run: python -m unittest -v

Every date is explicit; nothing here reads the local clock or timezone.
"""

import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import quote_book as qb

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "quote_book.py")


def rd(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="quote-book-test-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.store = os.path.join(self.dir, "book.json")

    def run_cli(self, *argv):
        return subprocess.run(
            [sys.executable, CLI, "--store", self.store] + list(argv),
            capture_output=True, text=True)

    def ok(self, *argv):
        r = self.run_cli(*argv)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def draft(self):
        self.ok("init")
        self.ok("quote", "Mehta", "--site", "2BHK Andheri", "--date", "2026-12-01")
        self.ok("item", "1", "Living room, 2 coats", "--qty", "450", "--unit", "sqft",
                "--rate", "18", "--includes", "putty, primer")
        self.ok("item", "1", "Ceiling", "--qty", "120.5", "--unit", "sqft", "--rate", "12.50")
        self.ok("exclude", "1", "scaffolding")

    def agreed(self):
        self.draft()
        self.ok("agree", "1", "--on", "2026-12-02")


class ParseTests(unittest.TestCase):
    def test_date(self):
        self.assertEqual(qb.parse_date("2026-12-07"), datetime.date(2026, 12, 7))
        for bad in ("07-12-2026", "2026-13-01", "", "2026-02-30"):
            with self.assertRaises(argparse.ArgumentTypeError):
                qb.parse_date(bad)

    def test_qty(self):
        self.assertEqual(qb.parse_qty("1,200"), "1200")
        self.assertEqual(qb.parse_qty("0.5"), "0.5")
        for bad in ("0", "-3", "abc", "", "1.2345", "0.0"):
            with self.assertRaises(argparse.ArgumentTypeError):
                qb.parse_qty(bad)

    def test_paise(self):
        self.assertEqual(qb.parse_paise("12.50"), 1250)
        self.assertEqual(qb.parse_paise("1,000"), 100000)
        self.assertEqual(qb.parse_paise("0"), 0)
        for bad in ("-1", "1.234", "x", ""):
            with self.assertRaises(argparse.ArgumentTypeError):
                qb.parse_paise(bad)

    def test_positive_paise(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            qb.parse_positive_paise("0")

    def test_line_amount_exact(self):
        self.assertEqual(qb.line_amount("450", 1800), 810000)

    def test_line_amount_decimal_qty(self):
        self.assertEqual(qb.line_amount("120.5", 1250), 150625)

    def test_line_amount_rounds_half_up(self):
        self.assertEqual(qb.line_amount("0.5", 1), 1)
        self.assertEqual(qb.line_amount("0.4", 1), 0)
        self.assertEqual(qb.line_amount("1.005", 100), 101)

    def test_fmt(self):
        self.assertEqual(qb.fmt(150625), "Rs 1506.25")
        self.assertEqual(qb.fmt(5), "Rs 0.05")


class CliTests(Base):
    def test_init_twice(self):
        self.ok("init")
        r = self.run_cli("init")
        self.assertEqual(r.returncode, 2)
        self.assertIn("already exists", r.stderr)

    def test_missing_store(self):
        r = self.run_cli("list")
        self.assertEqual(r.returncode, 2)
        self.assertIn("run init first", r.stderr)

    def test_items_total_and_list(self):
        self.draft()
        self.assertIn("#1 2026-12-01 | Mehta | 2BHK Andheri | Rs 9606.25 | 2 item(s) | 0 extra(s)",
                      self.ok("list"))

    def test_item_line_output(self):
        self.ok("init")
        self.ok("quote", "A", "--site", "S", "--date", "2026-12-01")
        out = self.ok("item", "1", "Wall", "--qty", "10", "--unit", "sqft", "--rate", "7.5")
        self.assertIn("Wall, 10 sqft x Rs 7.50 = Rs 75.00", out)

    def test_zero_rate_rejected(self):
        self.ok("init")
        self.ok("quote", "A", "--site", "S", "--date", "2026-12-01")
        self.assertEqual(self.run_cli("item", "1", "W", "--qty", "1", "--unit", "u", "--rate", "0").returncode, 2)

    def test_unknown_quote(self):
        self.draft()
        r = self.run_cli("summary", "9")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no quote #9", r.stderr)

    def test_agree_needs_items(self):
        self.ok("init")
        self.ok("quote", "A", "--site", "S", "--date", "2026-12-01")
        r = self.run_cli("agree", "1", "--on", "2026-12-02")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no items", r.stderr)

    def test_agree_before_quote_date_rejected(self):
        self.draft()
        r = self.run_cli("agree", "1", "--on", "2026-11-30")
        self.assertEqual(r.returncode, 2)
        self.assertIsNone(json.loads(rd(self.store))["quotes"][0]["agreed_on"])

    def test_agree_twice_rejected(self):
        self.agreed()
        self.assertEqual(self.run_cli("agree", "1", "--on", "2026-12-03").returncode, 2)

    def test_items_frozen_after_agreement(self):
        self.agreed()
        r = self.run_cli("item", "1", "Door", "--qty", "1", "--unit", "nos", "--rate", "500")
        self.assertEqual(r.returncode, 2)
        self.assertIn("add an extra instead", r.stderr)
        self.assertEqual(self.run_cli("exclude", "1", "x").returncode, 2)

    def test_extra_needs_agreement(self):
        self.draft()
        r = self.run_cli("extra", "1", "Wall repair", "--amount", "2000")
        self.assertEqual(r.returncode, 2)
        self.assertIn("not agreed yet", r.stderr)

    def test_extra_unapproved_not_counted(self):
        self.agreed()
        self.ok("extra", "1", "Wall repair", "--amount", "2,000")
        out = self.ok("summary", "1")
        self.assertIn("approved extras: Rs 0.00", out)
        self.assertIn("extras waiting for approval: Rs 2000.00", out)
        self.assertIn("expected final bill: Rs 9606.25", out)

    def test_extra_approved_counts(self):
        self.agreed()
        self.ok("extra", "1", "Wall repair", "--amount", "2000", "--approved-on", "2026-12-05")
        self.assertIn("expected final bill: Rs 11606.25", self.ok("summary", "1"))

    def test_approve_later(self):
        self.agreed()
        self.ok("extra", "1", "Wall repair", "--amount", "2000")
        self.ok("approve", "1", "1", "--on", "2026-12-06")
        self.assertIn("approved extras: Rs 2000.00", self.ok("summary", "1"))

    def test_approve_twice_and_unknown(self):
        self.agreed()
        self.ok("extra", "1", "Wall repair", "--amount", "2000", "--approved-on", "2026-12-05")
        self.assertIn("already approved", self.run_cli("approve", "1", "1", "--on", "2026-12-06").stderr)
        self.assertIn("no extra 4", self.run_cli("approve", "1", "4", "--on", "2026-12-06").stderr)

    def test_approval_before_agreement_rejected(self):
        self.agreed()
        r = self.run_cli("extra", "1", "X", "--amount", "10", "--approved-on", "2026-12-01")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(json.loads(rd(self.store))["quotes"][0]["extras"], [])

    def test_final_matches(self):
        self.agreed()
        out = self.ok("final", "1", "--billed", "9606.25")
        self.assertIn("matches", out)

    def test_final_above(self):
        self.agreed()
        self.ok("extra", "1", "Wall repair", "--amount", "2000")
        out = self.ok("final", "1", "--billed", "11606.25")
        self.assertIn("ABOVE what was agreed and approved by Rs 2000.00", out)
        self.assertIn("Rs 2000.00 of extras have no approval date and are not counted", out)

    def test_final_below(self):
        self.agreed()
        self.assertIn("below what was agreed and approved by Rs 6.25", self.ok("final", "1", "--billed", "9600"))

    def test_paid_and_balance(self):
        self.agreed()
        self.ok("paid", "1", "5000", "--on", "2026-12-03")
        out = self.ok("summary", "1")
        self.assertIn("received: Rs 5000.00", out)
        self.assertIn("balance: Rs 4606.25", out)

    def test_overpaid_message(self):
        self.agreed()
        self.ok("paid", "1", "10000", "--on", "2026-12-03")
        self.assertIn("received is Rs 393.75 more than the expected final bill", self.ok("summary", "1"))

    def test_sheet(self):
        self.agreed()
        out = self.ok("sheet", "1")
        for s in ("QUOTE #1", "Customer: Mehta", "Site: 2BHK Andheri",
                  "- Living room, 2 coats: 450 sqft x Rs 18.00 = Rs 8100.00 (includes: putty, primer)",
                  "- Ceiling: 120.5 sqft x Rs 12.50 = Rs 1506.25", "Total: Rs 9606.25",
                  "Not included:", "- scaffolding", "Agreed on: 2026-12-02"):
            self.assertIn(s, out)

    def test_bad_date_exit_2(self):
        self.agreed()
        self.assertEqual(self.run_cli("approve", "1", "1", "--on", "02-12-2026").returncode, 2)

    def test_corrupt_store(self):
        with open(self.store, "w") as f:
            f.write("{nope")
        r = self.run_cli("list")
        self.assertEqual(r.returncode, 2)
        self.assertIn("cannot read store", r.stderr)

    def test_wrong_store_shape(self):
        with open(self.store, "w") as f:
            json.dump({"version": 9, "quotes": []}, f)
        self.assertEqual(self.run_cli("list").returncode, 2)

    def test_no_temp_files_left(self):
        self.agreed()
        self.assertEqual(sorted(os.listdir(self.dir)), ["book.json"])

    def test_failed_save_keeps_old_store(self):
        self.agreed()
        before = rd(self.store)
        real = os.replace

        def boom(a, b):
            raise OSError("disk full")
        qb.os.replace = boom
        try:
            with self.assertRaises(OSError):
                qb.save(self.store, qb.empty_store())
        finally:
            qb.os.replace = real
        self.assertEqual(rd(self.store), before)
        self.assertEqual(sorted(os.listdir(self.dir)), ["book.json"])


if __name__ == "__main__":
    unittest.main()
