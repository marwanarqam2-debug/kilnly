# Changelog

All notable changes to Kilnly are recorded here. Versions follow
semantic versioning; schema migrations are append-only, so any
older database upgrades in place.

## [Unreleased]

## [0.1.0] - 2023-12-24

### Added

- Project scaffold: stdlib-only Python package, SQLite store with
  append-only migrations, `BEGIN IMMEDIATE` mutation transactions,
  required-actor audit trail, 0600 database files, typed errors with
  stable codes and the 0/1/2 exit-code contract, `--json` output.
- Members with kind (member/student/teacher/guest) and an
  active/suspended/left status machine.
- Clay bodies with cone range, shrinkage, absorption, grog, colour
  and price per kilogram; cone-coverage listing and wet-size
  planning from shrinkage.
- Invoicing core: draft/issued/part-paid/paid/void lifecycle,
  computed totals, overpayment refusal, once-only sourced lines.
