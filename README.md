# quote-book

A home painter's itemised quote, extras and final-bill check. Write the quote
as line items (quantity x rate), list what is not included, and agree it with
the customer on a date. After that, anything extra goes in as a separate extra
and counts only once an approval date is recorded. At the end, type the
amount you are about to bill and the book says whether it matches the agreed
quote plus approved extras. It prints a plain quote sheet to hand over.

Zero dependencies. Python 3.9+. Single file. Data lives in one JSON store
written with atomic replace.

## The itch

Razorpay's [Fix My Itch](https://razorpay.com/m/fix-my-itch/) initiative
lists (Home Services category, itch score 68.5, verified on the live page on
2026-12-07):

> How do home painters quote prices without hidden costs?

That list is AI-curated from crowdsourced problems; inclusion is not proof of
market demand. This repo is one small take on one entry. It cannot make a
quote honest. It gives a painter who wants to be clear a place where the
agreed price, the exclusions and every approved extra are written with dates.

## What exists already

A dated look at the landscape (2026-12-07): painting quotation tools are
common. A web search that day surfaced GullySystem, Rebota, ManyHand,
WorkQuote, Hit-Online, NANDIX, ClicZeo and TradeKhata, plus small
open-source estimators on GitHub such as PrecisionEstimator and
instant-painting-quote-tool. Several of those calculate area and coats,
which this repo does not. This repo makes no uniqueness claim. It differs
only in scope: free, offline, one file, no account, and it tracks the
change from quote to final bill rather than the estimate itself.

## Install

Python 3.9 or newer. No dependencies, nothing to install:

```
curl -O https://raw.githubusercontent.com/mehul82099/quote-book/main/quote_book.py
python3 quote_book.py --help
```

## Commands

| Command | What it does |
|---|---|
| `init` | create the store |
| `quote CUSTOMER --site S --date D` | start a quote |
| `item QUOTE NAME --qty N --unit U --rate R [--includes TEXT]` | add a line, amount = qty x rate |
| `exclude QUOTE TEXT` | write down something not included |
| `agree QUOTE --on DATE` | freeze items and exclusions |
| `extra QUOTE NAME --amount A [--approved-on DATE]` | add an extra after agreement; it counts only with an approval date |
| `approve QUOTE N --on DATE` | record the approval date of extra N |
| `paid QUOTE AMT --on DATE` | record a payment received |
| `summary QUOTE` | quote total, approved extras, extras waiting, expected bill, balance |
| `final QUOTE --billed AMT` | compare the amount you plan to bill with the agreed quote plus approved extras |
| `sheet QUOTE` | print a plain quote sheet |
| `list` | all quotes |

Rules, all explicit: after `agree`, items and exclusions cannot change, so a
new job goes in as an extra. An extra with no approval date is listed but not
counted in the expected bill. A line amount is quantity x rate, rounded half
up to the paisa. Dates must not run backwards (agreement before the quote
date, approval before agreement). Every date is passed in explicitly; the
tool never reads the clock.

## A run

Quoted arguments are shown as typed in a shell; the output is verbatim from a
real run.

```
$ python3 quote_book.py init
created quote-book store: quote-book.json
$ python3 quote_book.py quote Mehta --site "2BHK Andheri" --date 2026-12-01
started quote #1 for Mehta (2BHK Andheri)
$ python3 quote_book.py item 1 "Living room, 2 coats" --qty 450 --unit sqft --rate 18 --includes "putty, primer"
quote #1 item: Living room, 2 coats, 450 sqft x Rs 18.00 = Rs 8100.00
$ python3 quote_book.py item 1 Ceiling --qty 120.5 --unit sqft --rate 12.50
quote #1 item: Ceiling, 120.5 sqft x Rs 12.50 = Rs 1506.25
$ python3 quote_book.py exclude 1 scaffolding
quote #1 not included: scaffolding
$ python3 quote_book.py agree 1 --on 2026-12-02
quote #1 agreed on 2026-12-02 at Rs 9606.25
$ python3 quote_book.py sheet 1
QUOTE #1
Customer: Mehta
Site: 2BHK Andheri
Date: 2026-12-01
- Living room, 2 coats: 450 sqft x Rs 18.00 = Rs 8100.00 (includes: putty, primer)
- Ceiling: 120.5 sqft x Rs 12.50 = Rs 1506.25
Total: Rs 9606.25
Not included:
- scaffolding
Anything extra is added only with your approval, with a date.
Agreed on: 2026-12-02
$ python3 quote_book.py extra 1 "Damp wall repair" --amount 2,000
quote #1 extra 1: Damp wall repair, Rs 2000.00, NOT approved yet
$ python3 quote_book.py summary 1
quote #1: Mehta, 2BHK Andheri
agreed: 2026-12-02
quote total: Rs 9606.25
approved extras: Rs 0.00
extras waiting for approval: Rs 2000.00
expected final bill: Rs 9606.25
received: Rs 0.00
balance: Rs 9606.25
$ python3 quote_book.py final 1 --billed 11606.25
expected from quote and approved extras: Rs 9606.25
you plan to bill: Rs 11606.25
ABOVE what was agreed and approved by Rs 2000.00
note: Rs 2000.00 of extras have no approval date and are not counted
$ python3 quote_book.py approve 1 1 --on 2026-12-06
quote #1 extra 1 approved on 2026-12-06
$ python3 quote_book.py final 1 --billed 11606.25
expected from quote and approved extras: Rs 11606.25
you plan to bill: Rs 11606.25
matches
$ python3 quote_book.py item 1 Door --qty 1 --unit nos --rate 500
error: quote #1 was agreed on 2026-12-02; add an extra instead
```

The last command exits with code 2.

## Limits

- It records what you type. It does not measure walls, check rates against
  the market, or know what a job should cost.
- It is not a contract and gives no legal advice. An approval date is the
  date you typed, not proof the customer agreed.
- It does not talk to customers. `sheet` only prints text for you to hand
  over or send.
- Amounts are in rupees, kept as integer paise. No GST, no invoices, no
  currency conversion.
- Single user, one local file. No sync, no backups, no encryption. Customer
  names are stored in plain text in the JSON file.
- Durability is limited to this: the store is written to a temp file and
  swapped in with an atomic replace, so a failed write leaves the old store
  in place. This is tested. Nothing more is claimed.

## Tests

```
python -m unittest -v
```

35 tests, standard library only, no clock or timezone dependence. CI runs on
ubuntu-24.04 and windows-latest with Python 3.9 and 3.13.

## License

MIT. See LICENSE.
