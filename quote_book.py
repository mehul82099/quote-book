#!/usr/bin/env python3
"""quote-book: a home painter's itemised quote, extras and final-bill check.

Write the quote as line items (quantity x rate), list what is NOT included,
and agree it with the customer on a date. After that, anything extra goes in
as a separate extra and counts only once the customer's approval date is
recorded. At the end, type the amount you are about to bill and the book
says whether it matches the agreed quote plus approved extras.

It records what you type. It does not measure walls, know market rates, give
legal advice, or talk to customers.

Zero dependencies. Python 3.9+. Single file. Data lives in one JSON store
written with atomic replace (temp file + os.replace).

Arithmetic: line amount = quantity x rate, rounded half up to the paisa.
"""

import argparse
import datetime
import decimal
import json
import os
import re
import sys
import tempfile

STORE_VERSION = 1
RE_NUM = re.compile(r"^\d+(\.\d+)?$")
D = decimal.Decimal


class StoreError(Exception):
    pass


def parse_date(text):
    try:
        return datetime.date.fromisoformat(text)
    except (ValueError, TypeError):
        raise argparse.ArgumentTypeError(
            "date must be YYYY-MM-DD (got %r)" % text)


def parse_qty(text):
    t = text.strip().replace(",", "")
    if not RE_NUM.match(t) or D(t) <= 0 or len(t.split(".")[-1]) > 3 and "." in t:
        raise argparse.ArgumentTypeError(
            "quantity must be a positive number, up to 3 decimals: %r" % text)
    return t


def parse_paise(text):
    t = text.strip().replace(",", "")
    if not re.match(r"^\d+(\.\d{1,2})?$", t):
        raise argparse.ArgumentTypeError("bad amount: %r" % text)
    return int((D(t) * 100).to_integral_value())


def parse_positive_paise(text):
    v = parse_paise(text)
    if v <= 0:
        raise argparse.ArgumentTypeError("amount must be more than zero")
    return v


def line_amount(qty, rate_paise):
    v = D(qty) * D(rate_paise)
    return int(v.quantize(D(1), rounding=decimal.ROUND_HALF_UP))


def fmt(paise):
    return "Rs %d.%02d" % (paise // 100, paise % 100)


def empty_store():
    return {"version": STORE_VERSION, "next_id": 1, "quotes": []}


def load(path):
    if not os.path.exists(path):
        raise StoreError("no store at %s (run init first)" % path)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise StoreError("cannot read store %s: %s" % (path, e))
    if (not isinstance(data, dict) or data.get("version") != STORE_VERSION
            or not isinstance(data.get("quotes"), list)):
        raise StoreError("store %s is not a quote-book store" % path)
    return data


def save(path, data):
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".qb-", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def find_quote(data, qid):
    for q in data["quotes"]:
        if q["id"] == qid:
            return q
    raise StoreError("no quote #%d" % qid)


def quote_total(q):
    return sum(i["amount"] for i in q["items"])


def approved_extras(q):
    return sum(e["amount"] for e in q["extras"] if e["approved_on"])


def pending_extras(q):
    return sum(e["amount"] for e in q["extras"] if not e["approved_on"])


def expected(q):
    return quote_total(q) + approved_extras(q)


def paid(q):
    return sum(p["amount"] for p in q["payments"])


def cmd_init(args, out):
    if os.path.exists(args.store):
        raise StoreError("store already exists: %s" % args.store)
    save(args.store, empty_store())
    out.write("created quote-book store: %s\n" % args.store)


def cmd_quote(args, out):
    data = load(args.store)
    q = {"id": data["next_id"], "customer": args.customer, "site": args.site,
         "date": args.date.isoformat(), "items": [], "excludes": [],
         "agreed_on": None, "extras": [], "payments": []}
    data["next_id"] += 1
    data["quotes"].append(q)
    save(args.store, data)
    out.write("started quote #%d for %s (%s)\n" % (q["id"], q["customer"], q["site"]))


def cmd_item(args, out):
    data = load(args.store)
    q = find_quote(data, args.quote)
    if q["agreed_on"]:
        raise StoreError("quote #%d was agreed on %s; add an extra instead" % (
            q["id"], q["agreed_on"]))
    amt = line_amount(args.qty, args.rate)
    q["items"].append({"name": args.name, "qty": args.qty, "unit": args.unit,
                       "rate": args.rate, "amount": amt,
                       "includes": args.includes or ""})
    save(args.store, data)
    out.write("quote #%d item: %s, %s %s x %s = %s\n" % (
        q["id"], args.name, args.qty, args.unit, fmt(args.rate), fmt(amt)))


def cmd_exclude(args, out):
    data = load(args.store)
    q = find_quote(data, args.quote)
    if q["agreed_on"]:
        raise StoreError("quote #%d was agreed on %s; exclusions are frozen" % (
            q["id"], q["agreed_on"]))
    q["excludes"].append(args.text)
    save(args.store, data)
    out.write("quote #%d not included: %s\n" % (q["id"], args.text))


def cmd_agree(args, out):
    data = load(args.store)
    q = find_quote(data, args.quote)
    if q["agreed_on"]:
        raise StoreError("quote #%d already agreed on %s" % (q["id"], q["agreed_on"]))
    if not q["items"]:
        raise StoreError("quote #%d has no items" % q["id"])
    if args.on < datetime.date.fromisoformat(q["date"]):
        raise StoreError("agreement date is before the quote date %s" % q["date"])
    q["agreed_on"] = args.on.isoformat()
    save(args.store, data)
    out.write("quote #%d agreed on %s at %s\n" % (q["id"], args.on.isoformat(), fmt(quote_total(q))))


def cmd_extra(args, out):
    data = load(args.store)
    q = find_quote(data, args.quote)
    if not q["agreed_on"]:
        raise StoreError("quote #%d is not agreed yet; add it as an item" % q["id"])
    if args.approved_on and args.approved_on < datetime.date.fromisoformat(q["agreed_on"]):
        raise StoreError("approval date is before the agreement date %s" % q["agreed_on"])
    q["extras"].append({"n": len(q["extras"]) + 1, "name": args.name,
                        "amount": args.amount,
                        "approved_on": args.approved_on.isoformat() if args.approved_on else None})
    save(args.store, data)
    state = ("approved on " + args.approved_on.isoformat()) if args.approved_on else "NOT approved yet"
    out.write("quote #%d extra %d: %s, %s, %s\n" % (q["id"], len(q["extras"]), args.name, fmt(args.amount), state))


def cmd_approve(args, out):
    data = load(args.store)
    q = find_quote(data, args.quote)
    ex = [e for e in q["extras"] if e["n"] == args.n]
    if not ex:
        raise StoreError("quote #%d has no extra %d" % (q["id"], args.n))
    e = ex[0]
    if e["approved_on"]:
        raise StoreError("extra %d already approved on %s" % (e["n"], e["approved_on"]))
    if args.on < datetime.date.fromisoformat(q["agreed_on"]):
        raise StoreError("approval date is before the agreement date %s" % q["agreed_on"])
    e["approved_on"] = args.on.isoformat()
    save(args.store, data)
    out.write("quote #%d extra %d approved on %s\n" % (q["id"], e["n"], args.on.isoformat()))


def cmd_paid(args, out):
    data = load(args.store)
    q = find_quote(data, args.quote)
    q["payments"].append({"on": args.on.isoformat(), "amount": args.amount})
    save(args.store, data)
    out.write("quote #%d: received %s on %s\n" % (q["id"], fmt(args.amount), args.on.isoformat()))


def cmd_summary(args, out):
    data = load(args.store)
    q = find_quote(data, args.quote)
    out.write("quote #%d: %s, %s\n" % (q["id"], q["customer"], q["site"]))
    out.write("agreed: %s\n" % (q["agreed_on"] or "not yet"))
    out.write("quote total: %s\n" % fmt(quote_total(q)))
    out.write("approved extras: %s\n" % fmt(approved_extras(q)))
    out.write("extras waiting for approval: %s\n" % fmt(pending_extras(q)))
    out.write("expected final bill: %s\n" % fmt(expected(q)))
    out.write("received: %s\n" % fmt(paid(q)))
    bal = expected(q) - paid(q)
    if bal >= 0:
        out.write("balance: %s\n" % fmt(bal))
    else:
        out.write("received is %s more than the expected final bill\n" % fmt(-bal))


def cmd_final(args, out):
    data = load(args.store)
    q = find_quote(data, args.quote)
    exp = expected(q)
    out.write("expected from quote and approved extras: %s\n" % fmt(exp))
    out.write("you plan to bill: %s\n" % fmt(args.billed))
    if args.billed == exp:
        out.write("matches\n")
    elif args.billed > exp:
        out.write("ABOVE what was agreed and approved by %s\n" % fmt(args.billed - exp))
    else:
        out.write("below what was agreed and approved by %s\n" % fmt(exp - args.billed))
    if pending_extras(q):
        out.write("note: %s of extras have no approval date and are not counted\n" % fmt(pending_extras(q)))


def cmd_sheet(args, out):
    data = load(args.store)
    q = find_quote(data, args.quote)
    out.write("QUOTE #%d\n" % q["id"])
    out.write("Customer: %s\n" % q["customer"])
    out.write("Site: %s\n" % q["site"])
    out.write("Date: %s\n" % q["date"])
    for i in q["items"]:
        line = "- %s: %s %s x %s = %s" % (i["name"], i["qty"], i["unit"], fmt(i["rate"]), fmt(i["amount"]))
        if i["includes"]:
            line += " (includes: %s)" % i["includes"]
        out.write(line + "\n")
    out.write("Total: %s\n" % fmt(quote_total(q)))
    if q["excludes"]:
        out.write("Not included:\n")
        for t in q["excludes"]:
            out.write("- %s\n" % t)
    out.write("Anything extra is added only with your approval, with a date.\n")
    out.write("Agreed on: %s\n" % (q["agreed_on"] or "not yet"))


def cmd_list(args, out):
    data = load(args.store)
    if not data["quotes"]:
        out.write("no quotes\n")
    for q in data["quotes"]:
        out.write("#%d %s | %s | %s | %s | %d item(s) | %d extra(s)\n" % (
            q["id"], q["date"], q["customer"], q["site"], fmt(quote_total(q)),
            len(q["items"]), len(q["extras"])))


def build_parser():
    p = argparse.ArgumentParser(
        prog="quote_book.py",
        description="A painter's itemised quote, extras and final-bill check.")
    p.add_argument("--store", default="quote-book.json")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init").set_defaults(fn=cmd_init)
    a = sub.add_parser("quote")
    a.add_argument("customer")
    a.add_argument("--site", required=True)
    a.add_argument("--date", type=parse_date, required=True)
    a.set_defaults(fn=cmd_quote)
    i = sub.add_parser("item")
    i.add_argument("quote", type=int)
    i.add_argument("name")
    i.add_argument("--qty", type=parse_qty, required=True)
    i.add_argument("--unit", required=True)
    i.add_argument("--rate", type=parse_positive_paise, required=True)
    i.add_argument("--includes")
    i.set_defaults(fn=cmd_item)
    x = sub.add_parser("exclude")
    x.add_argument("quote", type=int)
    x.add_argument("text")
    x.set_defaults(fn=cmd_exclude)
    g = sub.add_parser("agree")
    g.add_argument("quote", type=int)
    g.add_argument("--on", type=parse_date, required=True)
    g.set_defaults(fn=cmd_agree)
    e = sub.add_parser("extra")
    e.add_argument("quote", type=int)
    e.add_argument("name")
    e.add_argument("--amount", type=parse_positive_paise, required=True)
    e.add_argument("--approved-on", type=parse_date)
    e.set_defaults(fn=cmd_extra)
    ap = sub.add_parser("approve")
    ap.add_argument("quote", type=int)
    ap.add_argument("n", type=int)
    ap.add_argument("--on", type=parse_date, required=True)
    ap.set_defaults(fn=cmd_approve)
    pd = sub.add_parser("paid")
    pd.add_argument("quote", type=int)
    pd.add_argument("amount", type=parse_positive_paise)
    pd.add_argument("--on", type=parse_date, required=True)
    pd.set_defaults(fn=cmd_paid)
    s = sub.add_parser("summary")
    s.add_argument("quote", type=int)
    s.set_defaults(fn=cmd_summary)
    f = sub.add_parser("final")
    f.add_argument("quote", type=int)
    f.add_argument("--billed", type=parse_paise, required=True)
    f.set_defaults(fn=cmd_final)
    sh = sub.add_parser("sheet")
    sh.add_argument("quote", type=int)
    sh.set_defaults(fn=cmd_sheet)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    return p


def main(argv=None, out=None):
    out = out or sys.stdout
    args = build_parser().parse_args(argv)
    try:
        args.fn(args, out)
    except StoreError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
