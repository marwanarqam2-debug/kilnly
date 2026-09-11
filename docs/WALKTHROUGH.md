# Walkthrough: the money path end to end

This walks one charge through Kilnly: member → draft invoice →
line → issue → part payment → balance → paid → period close →
audit. Every command below was run against a fresh database; dates
and the schema version will differ on your machine, the shapes will
not. Money is integer USD cents internally; amounts on the command
line are dollars (`25.00`).

```sh
python3 -m kilnly --db studio.db init
export KILNLY_DB=studio.db KILNLY_ACTOR=front-desk
```

`KILNLY_ACTOR` is required for every mutation: it is attribution for
the audit trail, not authentication (see `SECURITY.md`).

## 1. A member and an accounting period

```sh
python3 -m kilnly member add M1 --name "Maya Potter" --kind teacher
# #1 M1 | Maya Potter | teacher | active | joined 2026-12-25

python3 -m kilnly period add 2026-11 --starts 2026-11-01 --ends 2026-11-30
# #1 2026-11 | 2026-11-01..2026-11-30 | 30 days | open
```

## 2. Draft invoice, then a line

An invoice starts as a draft with a zero total. Lines are added
while it is a draft; a manual line is free text plus an amount.

```sh
python3 -m kilnly invoice create M1
# invoice #1 | M1 | draft | total $0.00 | paid $0.00 | balance $0.00

python3 -m kilnly invoice add-line 1 --description "Shelf rental" --amount 25.00
# invoice #1 | M1 | draft | total $25.00 | paid $0.00 | balance $25.00
#   Shelf rental (manual): $25.00
```

Most lines in a real studio are not manual: chargeable events
(firing fees, bookings, membership charges, commission deposits…)
create *sourced* lines carrying `(source_type, source_id)`. A
database `UNIQUE(source_type, source_id)` constraint makes each
event invoicable exactly once — retrying the command that charges
it cannot double-bill, it returns the existing line.

## 3. Issue, part-pay, check the balance

Issuing freezes the line set and sets a due date. Payments move
the invoice `issued → part_paid → paid`; overpayment is refused
with exit code 1.

```sh
python3 -m kilnly invoice issue 1
# invoice #1 | M1 | issued | total $25.00 | paid $0.00 | balance $25.00 | issued 2026-12-25 due 2027-01-08

python3 -m kilnly invoice pay 1 --amount 10.00 --method card
# invoice #1 | M1 | part_paid | total $25.00 | paid $10.00 | balance $15.00 | ...
#   payment 2026-12-25 card: $10.00

python3 -m kilnly invoice balance M1
# M1: 1 open invoice(s), balance $15.00

python3 -m kilnly invoice pay 1 --amount 15.00 --method card
# invoice #1 | M1 | paid | total $25.00 | paid $25.00 | balance $0.00 | ...
```

`invoice aging` gives the arrears statement per member and
`invoice forecast` projects cashflow by week against liabilities
(gift-card and firing-credit balances included).

## 4. Close the period

A period cannot close before it has ended. Closing freezes a
snapshot (invoiced, collected, retail, gift-card liability,
receivables); `period report` later compares live totals against
that snapshot and names any variance. In this walkthrough the
invoice above is dated after the November period, so the snapshot
is legitimately zero — activity is counted in the period its date
falls in, not the period open when you type the command.

```sh
python3 -m kilnly period close 2026-11
# #1 2026-11 | 2026-11-01..2026-11-30 | 30 days | closed | closed 2026-12-25 by front-desk
# snapshot #1 captured ...: invoiced $0.00 | collected $0.00 | ...

python3 -m kilnly period report 2026-11
# live: invoiced $0.00 | collected $0.00 | ...
# variance: none; live totals match the snapshot
```

## 5. The audit trail

Every mutation above wrote an audit row in the same transaction as
the change, so the trail can never claim a change that rolled back
(or miss one that committed):

```sh
python3 -m kilnly audit --limit 5
# #8 ... front-desk period.close accounting_period {}
# #7 ... front-desk invoice.pay invoice #1 {"amount_cents": 1500, "method": "card"}
# #6 ... front-desk invoice.pay invoice #1 {"amount_cents": 1000, "method": "card"}
# #5 ... front-desk invoice.issue invoice #1 {}
# #4 ... front-desk invoice.add_line invoice #1 {"source_id": null, "source_type": "manual"}
```

Add `--json` before any command for machine-readable output, and
run `python3 -m kilnly doctor` to check cross-entity invariants
(orphaned lines, balance drift, broken references) over the whole
database.
