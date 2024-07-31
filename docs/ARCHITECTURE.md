# Kilnly architecture

Kilnly is a single Python package with no runtime dependencies.
The CLI is a thin shell over domain modules; every rule that matters
(cone compatibility, state machines, balances, once-only charges)
lives in a domain module and is enforced inside a SQLite
transaction, so the CLI, tests and any future front-end share one
definition of correct.

## Layout

```
src/kilnly/
  errors.py        typed errors, stable codes, exit-code contract
  values.py        cones, money (integer cents), percents (tenths), dates
  schema.py        append-only migrations, table allowlist
  store.py         SQLite store: transactions, audit trail, lookups
  members.py       studio members and their status machine
  clays.py         clay bodies and cone coverage
  glazes.py        glaze recipes, scaling, compatibility
  pieces.py        ware lifecycle state machine
  kilns.py         kilns and service state
  schedules.py     ramp/hold firing schedules, energy estimates
  loads.py         kiln load packing, cone rules, firing fees
  firings.py       firing logs, witness cones, faults, kiln stats
  bookings.py      resources, bookings, open-studio passes
  shelves.py       shelf rentals, stored ware, occupancy
  commissions.py   custom orders, deposits, linked ware
  materials.py     stock ledger, glaze batch consumption
  billing.py       invoices, lines, payments, balances
  reclaim.py       reclaim clay batches and moisture gates
  maintenance.py   maintenance tasks and safety checks
  sales.py         consignment venues and retail sales
  digest.py        studio digest over a date window
  dataops.py       JSON export, backup, restore verification
  exhibitions.py   juried exhibitions/markets and entries
  tiles.py         glaze test tiles, assessment, approval reports
  pyro.py          pyrometer readings, curve deviation, cone packs
  furniture.py     kiln furniture, wash cycles, stack reports
  memberships.py   membership plans, freezes, prorated dues
  render.py        human-readable record rendering
  parser.py        argparse construction
  handlers_core.py CLI handlers returning (data, text)
  handlers_glazes.py glaze CLI handlers
  handlers_pieces.py piece CLI handlers
  handlers_kilns.py kiln and schedule CLI handlers
  handlers_loads.py load CLI handlers
  handlers_firings.py firing CLI handlers
  handlers_bookings.py resource/booking/pass CLI handlers
  handlers_shelves.py shelf/rental CLI handlers
  handlers_commissions.py commission CLI handlers
  handlers_materials.py material CLI handlers
  handlers_reclaim.py reclaim CLI handlers
  handlers_maintenance.py maintenance/safety CLI handlers
  handlers_sales.py venue/consignment/sale CLI handlers
  handlers_digest.py digest and data CLI handlers
  handlers_exhibitions.py exhibition/entry CLI handlers
  handlers_tiles.py test tile CLI handlers
  handlers_furniture.py kiln furniture CLI handlers
  handlers_memberships.py plan and membership CLI handlers
  buckets.py       glaze buckets, gravity, sieving, dips
  handlers_buckets.py bucket CLI handlers
  costing.py       ware cost sheets, pricing, margins
  handlers_costing.py costing CLI handlers
  giftcards.py     gift cards, redemption, liability
  safety.py        chemical register, cleaning log, ventilation gate
  receiving.py     deliveries, material lots, stocktake sessions
  handlers_receiving.py delivery/lot/stocktake CLI handlers
  handlers_giftcards.py gift-card CLI handlers
  external_firing.py outside potters' firing service jobs
  handlers_external.py external-firing CLI handlers
  shipping.py packing checklists, postage, tracking, claims
  handlers_shipping.py shipment CLI handlers
  repairs.py ware repair methods, curing, warranty
  handlers_repairs.py repair CLI handlers
  grading.py       finished-ware quality grading, sale gates
  handlers_grading.py quality CLI handlers
  energy.py        firing energy metering, variance, allocation
  handlers_energy.py energy CLI handlers
  ware_sets.py     matched ware sets, composition, whole-set sale
  handlers_sets.py set CLI handlers
  tools.py         tool lending library, fines, damage, maintenance
  handlers_tools.py tool CLI handlers
  wholesale.py     wholesale accounts, tiers, terms, returns
  handlers_wholesale.py wholesale CLI handlers
  waste.py         waste drums, inspections, disposal manifests
  handlers_waste.py waste CLI handlers
  classes.py       courses, sessions, enrollment, attendance
  handlers_classes.py class CLI handlers
  casting.py       plaster molds, slip batches, pours, defects
  handlers_casting.py mold/slip/casting CLI handlers
  layaway.py       installment plans, reservation guards, default
  handlers_layaway.py layaway CLI handlers
  residencies.py   residency terms, allowances, overage, deposits
  handlers_residencies.py residency CLI handlers
  labtests.py      clay batches, shrinkage/absorption bars, verdicts
  handlers_lab.py  lab CLI handlers
  credits.py       firing credit packs, ledger, redemption, refunds
  handlers_credits.py credits CLI handlers
  certifications.py operator certs, practice, renewal, coverage
  handlers_certs.py cert CLI handlers
  claims.py          damage claims, cause shares, settlement
  handlers_claims.py claim CLI handlers
  access.py          access fobs, zones, door log, occupancy
  handlers_access.py access CLI handlers
  returns.py         returns, exchanges, warranty, liability
  handlers_returns.py return CLI handlers
  mentorship.py      apprenticeship pairs, milestones, stipends
  handlers_mentorship.py mentorship CLI handlers
  parties.py         private parties, ratios, deposits, pickup
  handlers_parties.py party CLI handlers
  provenance.py      provenance records, certificates, chain of ownership
  handlers_provenance.py provenance CLI handlers
  volunteers.py      volunteer program, shifts, credit ledger, strikes
  handlers_volunteers.py volunteer and shift CLI handlers
  chemistry.py     glaze oxide profiles, UMF analysis, limit formulas
  handlers_chemistry.py chemistry CLI handlers
  elements.py      kiln element zones, resistance drift, load gating
  handlers_elements.py element CLI handlers
  firing_queue.py  firing queue priority, promotion, offers, expiry
  handlers_queue.py queue CLI handlers
  abandoned.py  abandoned ware cases, notices, claims, disposal
  handlers_abandoned.py abandoned CLI handlers
  auctions.py  ware auctions, proxy bidding, settlement
  handlers_auctions.py auction CLI handlers
  colour.py        CIELAB targets, CIEDE2000 readings, consistency
  handlers_colour.py colour CLI handlers
  blends.py        line/triaxial blend experiments, promotion
  handlers_blends.py blend CLI handlers
  bodyblends.py    clay body blends, batches, aging, draws
  handlers_bodyblends.py bodyblend CLI handlers
  dampboxes.py     damp boxes, humidity, placements, mould risk
  handlers_dampboxes.py dampbox CLI handlers
  catalogue.py     shoots, photos, listings, stale detection
  handlers_catalogue.py catalogue CLI handlers
  watch.py         firing watch shifts, check-ins, coverage
  handlers_watch.py watch CLI handlers
  relining.py      lining inspections, relining projects, curing
  handlers_relining.py relining CLI handlers
  decoration.py    decoration techniques, sessions, steps, value
  handlers_decoration.py decoration CLI handlers
  stoking.py       stoking, damper, reduction atmosphere log
  handlers_stoking.py stoking CLI handlers
  series.py        repeat production runs, tolerance verdicts, yield
  handlers_series.py series CLI handlers
  assembly.py      joining jobs, moisture rules, wrap drying, inspection
  handlers_assembly.py assembly CLI handlers
  calibration.py   thermocouples, offset verdicts, drift and due reports
  handlers_calibration.py thermocouple CLI handlers
  bats.py          ware bats, flatness verdicts, piece assignments
  handlers_bats.py bat CLI handlers
  fuel.py          propane tanks, deliveries, readings, burn rates
  handlers_fuel.py fuel CLI handlers
  decals.py        overglaze decals, motif stock, food safety
  handlers_decals.py decal CLI handlers
  raku.py          raku sessions, hot pulls, reduction bins
  handlers_raku.py raku CLI handlers
  wildclay.py      wild clay batches, processing, tests, approval
  handlers_wildclay.py wildclay CLI handlers
  extruder.py      extruder dies, runs, wear and defects
  handlers_extruder.py extruder CLI handlers
  slabroller.py    slab rollers, production runs and gap services
  handlers_slabroller.py slab roller CLI handlers
  ballmill.py      ball mills, milling runs and media wear
  handlers_ballmill.py ball mill CLI handlers
  ashwash.py           wood ash washing, pH cycles, yield and draws
  handlers_ashwash.py  ashwash CLI handlers
  terrasig.py          terra sigillata levigation, siphons and burnish tests
  handlers_terrasig.py terrasig CLI handlers
  sodafire.py          soda/salt vapour firing, introductions and corrosion
  handlers_sodafire.py sodafire CLI handlers
  spraybooth.py        glaze spray booth, sessions and filter loading
  handlers_spraybooth.py spraybooth CLI handlers
  wedging.py    wedging stations and sessions
  kilnwash.py    kiln wash batches and coats
  forms.py    handbuilding forms and drapes
  chucks.py    trimming chucks and sessions
  handlers_chucks.py chucks CLI handlers
  pitfire.py    pit firing sites and firings
  handlers_pitfire.py pitfire CLI handlers
  filterpress.py    filter presses and pressing cycles
  handlers_filterpress.py filterpress CLI handlers
  pugmill.py    pugmills and pugging runs
  handlers_pugmill.py pugmill CLI handlers
  blunger.py    blungers and slurry batches
  handlers_blunger.py blunger CLI handlers
  sieve.py      sieves and sieving runs
  handlers_sieve.py sieve CLI handlers
  claytrap.py      clay traps and inspections
  handlers_claytrap.py clay trap CLI handlers
  saggar.py      saggars and firings
  handlers_saggar.py saggar CLI handlers
  grog.py      grog batches and grading
  handlers_grog.py grog CLI handlers
  render_*.py      thematic renderers behind the render facade
  parser_*.py      thematic command registrars
  schema_migrations_*.py  append-only migration parts
  readonly.py      read-only command classification
  doctor.py        health, integrity and invariant checks
  periods.py       accounting period close and guards
  planner.py       kiln capacity planner and queue projection
  statements.py    member annual statement and tax summary
  faults.py        firing fault root-cause analysis with lift and sample guards
  render_reports.py analytical report renderers (planner, faults)
  retention.py     member retention cohorts, lifetime value and at-risk analysis
  grouped_rows     batched child-row fetch in store.py
  observability.py logging setup: levels, stderr, optional 0600 file
  cli.py           entry point, actor/db resolution, exit codes
```

## Invariants

- Money is integer USD cents; one-decimal percents are integer
  tenths. No floats are stored, and none are computed with where a
  fee or packing verdict depends on it: disc areas and cylinder
  volumes use Decimal pi (values.py), money rounding is half-up in
  one place, and decimal input is parsed exactly (float arguments
  convert through their shortest repr, never the binary expansion).
- Logging is stdlib `logging` under the `kilnly` namespace,
  configured once by observability.py: stderr always, optional
  0600 file, level from --verbose / KILNLY_LOG_LEVEL. Store.write
  logs every commit and rollback with action, entity and actor.
- Pyrometric cones are stored as label plus rank (022 coolest,
  14 hottest); comparisons always use rank.
- Every mutation runs under `BEGIN IMMEDIATE` and writes its audit
  row in the same transaction. An actor is required.
- Schema migrations are append-only: `MIGRATIONS[i]` upgrades
  version i to i+1, tracked with `PRAGMA user_version`. A database
  newer than the code is refused rather than guessed at.
- Invoice lines sourced from domain events are unique on
  `(source_type, source_id)`, so a charge can be invoiced once.
- The database file is created with mode 0600.

## Exit codes

0 answered, 1 negative answer about valid input (conflict, illegal
transition, incompatibility, overpayment), 2 unusable input or
environment (bad format, missing actor, unknown reference).
