# Kilnly

Pottery studio and kiln firing operations, as a dependency-free
Python CLI backed by SQLite.

Kilnly tracks the things a working studio actually argues about:
which clay body matures at which cone, whether a glaze fits the
clay under it, how long a thick piece must dry before it can be
bisqued, what fits on a kiln shelf, who booked the wheel, and who
still owes for shelf space. Money is integer USD cents, percentages
are exact tenths, every mutation is attributed to an actor in an
audit trail, and chargeable events can be invoiced exactly once.

## Quick start

```sh
python3 -m kilnly --db studio.db init
export KILNLY_DB=studio.db KILNLY_ACTOR=front-desk

python3 -m kilnly member add M1 --name "Maya Potter" --kind teacher
python3 -m kilnly clay add STONE6 --name "Speckled stoneware" \
    --cone-min 5 --cone-max 6 --shrinkage 12.5 --absorption 1.5 \
    --grog 5 --color buff --price-per-kg 2.40
python3 -m kilnly clay list --cone 6
python3 -m kilnly invoice create M1
python3 -m kilnly invoice add-line 1 --description "Shelf rental" --amount 25.00
python3 -m kilnly invoice issue 1
python3 -m kilnly invoice pay 1 --amount 25.00 --method card
python3 -m kilnly audit --limit 10
```

Add `--json` before the command for machine-readable output.

For a worked end-to-end example (member → invoice → sourced
line → payment → period close → audit), see
[docs/WALKTHROUGH.md](docs/WALKTHROUGH.md).

Or run it in Docker, with the database on a named volume:

```sh
docker build -t kilnly .
docker run --rm -v kilnly-data:/data kilnly init
docker run --rm -v kilnly-data:/data -e KILNLY_ACTOR=front-desk \
    kilnly member add M1 --name "Maya Potter" --kind teacher
```

## Configuration and logging

Environment variables (command-line flags win): `KILNLY_DB`,
`KILNLY_ACTOR`, `KILNLY_LOG_LEVEL` (`DEBUG`/`INFO`/`WARNING`/
`ERROR`/`CRITICAL`, default `WARNING`; `--verbose` forces `INFO`)
and `KILNLY_LOG_FILE` (append log records to a file created `0600`,
like the database). Logs go to stderr, never stdout, so `--json`
output stays machine-readable; every committed or rolled-back
mutation is logged with its action, entity and actor.

Money is integer USD cents, percentages are integer tenths, and
geometry that feeds packing or firing fees (disc areas, cylinder
volumes) is computed with `Decimal` pi — no binary-float rounding
anywhere a fee or a shelf-fit verdict depends on it.

## Exit codes

- `0` — the request was answered
- `1` — a negative answer about valid input (duplicate code, illegal
  state transition, incompatible combination, overpayment)
- `2` — unusable input or environment (bad format, missing actor,
  unknown reference)

## Features

### Studio and materials

- **Members**: register by shelf-tag code with kind
  (member/student/teacher/guest) and a status machine
  (active/suspended/left); only active members can book or commission.
- **Glazes**: draft recipes whose ingredients must sum to exactly
  100.0% before activation, batch scaling to the gram, and
  compatibility checks against clay bodies and across layers.
- **Clay bodies**: cone range, shrinkage, absorption, grog, colour
  and price per kilogram, with cone-coverage queries and wet-size
  planning from shrinkage.

- **Ware pieces**: lifecycle from thrown to sold (or broken /
  reclaimed), trimming window, drying time by wall thickness,
  food-safety enforced at glazing, full event history per piece.

- **Kilns and schedules**: fuel, capacity, max cone, shelves and
  service due dates; ramp/hold firing schedules with computed
  duration, cone-peak validation and energy estimates.
- **Kiln loads**: pack ware onto shelves for one firing with stage,
  drying, cone-compatibility and shelf-area rules, a packing report,
  and per-piece firing fees invoiced to owners exactly once.
- **Firing logs**: run a ready load, record the witness cone and
  observed peak, advance the ware on completion, log faults per
  piece (a ruined fault breaks the piece), and re-fire loads whose
  firing failed or was aborted.
- **Materials stock**: an append-only movement ledger for clay and
  glaze ingredients that cannot go negative, weighted-average costs,
  hazard safety acknowledgements, glaze batches mixed from real
  stock, and a reorder report.
- **Commissions**: custom orders with a deposit gate before work
  starts, ware linked to the order, readiness tied to finished
  pieces, and delivery gated on the balance being paid.
- **Shelf rentals**: storage shelves rented by the day at a pro-rata
  monthly rate, overlap and per-member limits, ware stored on the
  shelf up to capacity, renewal, early-ending refunds, and
  occupancy/overdue reports.
- **Resources, bookings and passes**: wheels and benches with hourly
  rates, two-way booking conflict detection inside studio hours,
  availability reports, and prepaid open-studio passes with expiry.

- **Reclaim clay**: batches of trimmings, failed greenware and slop
  recycled through slaking, plaster drying and wedging, gated on
  measured moisture, with draws tracked per member and money saved
  against fresh clay.

- **Maintenance and safety**: preventive/repair/inspection tasks
  whose downtime takes kilns, wheels and shelves out of service and
  returns them on completion, recurrences spawned from completion,
  and safety checks whose failures open repair tasks automatically.

- **Glaze test tiles**: one clay, counted coats, a target cone in
  the glaze/clay overlap and a firing atmosphere, assessed only
  after firing with colour, surface, defect severities, a
  food-safety verdict and a rating; compare a glaze across clays
  and cones, find its best passing tile, list untested glazes and
  defect rates, and get an approval recommendation from the tiles.
- **Exhibitions and markets**: juried events with entry deadlines,
  fees and capacity; makers enter finished pieces, the jury
  accepts/rejects/waitlists (a full event waitlists, a withdrawal
  promotes the waitlist), entry fees are invoiced once on
  acceptance, and an accepted or checked-in piece cannot be sold,
  consigned or entered into an overlapping event. Check-in/out,
  awards and an acceptance/fees report included.
- **Sales and consignment**: retail sales with capped discounts and
  the studio's cut, thirty-day refunds, and gallery/market
  consignment with commission splits, once-only settlement
  invoicing, rotation and payout reports.

- **Memberships and dues**: monthly plans with included minutes,
  discounts and guest passes; one live membership per member,
  bounded freezes, dues prorated by live unfrozen days and
  invoiced once per period, arrears and entitlement reports.
- **Kiln furniture**: shelves, posts, stilts, cookies and saggars
  tracked by condition and kiln-wash cycle; assignment to load
  shelves refuses cracked, warped, glaze-dripped or wash-overdue
  gear for glaze firings, and a stack report checks the load
  against chamber height.
- **Pyrometer log and cone packs**: temperature readings per zone
  during a firing, checked for physical plausibility, replayed
  against the schedule's prescribed curve (deviation, stalls,
  hot/cold/uneven verdicts); witness cone packs on each shelf with
  guide/target/guard cones and a uniformity report across shelves.
- **Studio digest and data safety**: one report over a date window
  (ware by state, firings and faults, retail/consignment/commission
  revenue, booking utilisation, outstanding invoices) plus what
  needs attention (overdue maintenance and safety, low stock,
  expiring rentals and passes); JSON export of every table and
  SQLite-API backups, both written 0600, and restore verification
  that refuses corrupt or newer-schema files.

- **Glaze buckets**: the wet glaze standing in the studio — mixed batches of an active glaze with volume, target and measured specific gravity, sieve intervals, water/flocculant adjustments that must move gravity the way physics allows, top-ups that blend gravity by volume, dips that draw volume by piece surface and coats and refuse overdue, off-gravity, contaminated or incompatible buckets, and an attention list.

- **Ware costing and pricing**: cost sheets built from the records already kept — clay by recorded weight and body price plus wastage, glaze by actually dipped volume (or surface estimate) at a cost per litre, firing fees actually charged in loads, labour minutes at an hourly rate, and a noted 'other' line — with overhead, markup and a suggested price rounded to a clean price point. Final sheets are immutable snapshots that can set an unsold piece's shelf price; reports list underpriced finished ware and margins on sold ware against cost.

- **Deliveries, lots and stocktake**: supplier deliveries drafted with lot lines and received in one transaction (damaged grams never stocked, expired-on-arrival refused), material lots whose remaining grams replay first-in-first-out from the ledger with expiry reporting and pinned write-offs, stocktake sessions counting many materials with reasoned variances posted on close, and a reorder report that treats expired-lot grams as unusable.
- **Waitlist and cancellation policy**: queue for a taken wheel or bench with a visible position; cancelling prices the notice (free at two days, up to the full fee inside four hours), waivable only with a note and invoiced exactly once, and the freed slot promotes the first waiting member who can actually take it, in the same transaction.
- **Chemical register and silica controls**: glaze chemicals registered by hazard with storage rules (toxic/corrosive in the chemical store, nothing flammable in the kiln room), required PPE, holding limits against real material stock and safety-data-sheet expiry; a wet-cleaning log that refuses dry sweeping where silica dust settles; and a ventilation gate that blocks firing while the kiln-room check is failed or overdue, gathered into a safety attention report.
- **Gift cards and studio credit**: cards issued for a fixed amount with an expiry, optionally invoiced to the purchasing member exactly once; redemption pays a real issued invoice (never above card or invoice balance) and records the payment as `gift_card`; refunds credit back up to the issued amount, voiding is refused once a card is partly spent, expiry is an explicit sweep releasing liability, and a liability report shows outstanding and soon-expiring card money. Every movement is an append-only event with the balance after it.

- **External firing service**: outside potters' ware assessed at
  intake (unknown clay, damp ware and undeclared glaze food-safety
  held; known cone/food-safety incompatibilities refused), priced
  by shelf footprint, cone and rush, queued rush-first, packed onto
  real kiln loads sharing shelf space or fired standalone, with a
  pickup window, daily storage fees past it, damage compensation
  linked to the firing log, and once-only member invoicing or
  counter settlement before collection.

- **Packing and shipping**: sold/commission ware shipped with a
  fragility-derived packing checklist checked off by name, postage
  from billable (scale vs dimensional) weight by service and zone,
  insurance capped at the sale price, once-only shipping invoicing
  with dispatch gated on settlement, tracking scans, signed
  delivery, returns restocking ware, and damage claims capped at
  the insured value.

- **Ware repair and restoration**: kintsugi, epoxy, refire and
  reglaze with a method-compatibility matrix (structure vs glaze
  faults, declared clay cone for kiln methods, food-safety waiver
  for resin seams on food ware), quotes with a once-only deposit
  gate before bench work, material usage, curing by method, a
  quality-check rework loop, a 180-day warranty with free claim
  rework, and abandonment of uncollected repairs.

- **Finished-ware quality grading**: inspections score every flaw
  (kind, severity, location) and grade ware first, second, third or
  reject; seconds/thirds are marked down 25%/50% on the shelf and
  cannot be priced back up at sale or consignment, rejects do not
  sell at all, food-contact glaze faults demote food ware, and
  refireable faults go back to glazed at the restored base price.
  Uninspected, seconds, flaw-by-glaze/clay and summary reports.

- **Firing energy metering**: finished firings are metered from the
  kiln's cumulative meter (kWh/gas/wood in milli-units, continuity
  enforced, replaced meters noted), priced at a tariff and compared
  with the schedule estimate — variance past 15% flags, and creeping
  over-estimate warns of ageing elements. Cost allocates over the
  load by firing-fee share in exact cents and invoices owners once.

- **Matched ware sets**: dinner services and tea sets with a target
  composition by form; only the maker's finished ware matching the
  set's clay and glaze joins (rejects and consigned ware refused),
  a live set's pieces cannot sell alone, and a complete set sells
  whole at a capped bundle discount allocated in exact cents as
  ordinary retail sales — or breaks up with a note.

- **Tool lending library**: shared tools (banding wheels, bats,
  ribs, calipers, extruder dies) checked out to members with due
  dates, bounded renewals, overdue fines capped at replacement
  value, damage charges by condition lost, lost-tool replacement,
  maintenance and service intervals blocking checkout, and charges
  invoiced exactly once.

- **Wholesale accounts**: trade buyers (cafes, retailers) with
  volume-tier discounts, order minimums, credit limits and
  net-terms invoicing; confirmed orders reserve finished ware
  against retail, consignment and sets, graded rejects never go
  wholesale and seconds go at their graded price, unsold ware
  returns for credit inside sixty days, and statements and maker
  payouts track what is owed.

- **Glaze waste and disposal compliance**: hazard-classed drums
  (lead/cadmium/toxic glaze sludge, corrosive, silica slurry) with
  derived fill levels, accumulation deadlines, source-checked
  additions, inspection quarantine, sealed-drum pickup manifests
  with a licensed hauler and hazard segregation, a chemical-store
  safety gate on collection, disposal certificates, and disposal
  cost allocated by fill volume to the members who made the waste.

- **Classes and workshops**: courses by level with an instructor,
  capacity, price and declared sessions; sessions cannot overlap
  the course, double-book the instructor or clash on room.
  Enrollment enforces level prerequisites (or a waiver), waitlists
  with promotion on cancellation, invoices the fee exactly once
  when a seat is taken, and refunds by notice before the first
  session. Attendance (late counts half) gates completion at 75%,
  with roster, fill, instructor-schedule and revenue reports.

- **Slip casting and plaster molds**: molds with part count,
  reconditioning interval, lifetime pour limit and drying rest
  between pours; slip batches with measured specific gravity that
  must sit in the form's band to pour. Wall thickness derives
  from dwell, drain and demold timing is enforced, demolding
  creates or links the ware piece, and casting defects report as
  rates per mold and per slip batch.

- **Layaway and installment plans**: finished ware reserved for a
  member with a 20%-plus deposit and 2-12 exact-cent monthly
  installments, invoiced once and mirrored payment by payment.
  The reservation blocks retail, consignment, sets and wholesale;
  late fees are capped and assessed once, default forfeits the
  deposit and releases the piece, and the final payment sells it
  through the ordinary retail path.

- **Studio residencies**: resident artists on monthly terms with a deposit of at least one month's fee, included shelf units, wheel minutes and firing credit per period, and overage billed when the period closes. One live residency per member under a studio capacity cap (paused spots still count), pausing shifts the period and term instead of billing unused time, damage is charged against the deposit as it happens, ending early refunds the unused fee slice plus deposit minus damage (damage beyond the deposit invoices once), and terms complete or renew within a thirty-day grace. Renewal-due, occupancy and summary reports included.

- **Clay lab tests**: clay arrives in batches that stay pending until a test bar proves them — wet/dry/fired lengths give drying, firing and total shrinkage, soaked weight gives absorption, and the verdict checks total shrinkage against the clay's spec within tolerance, absorption against spec plus tolerance, and the firing cone against the clay's range. A failing bar quarantines its batch (even recalling an accepted one), a passing retest returns it to pending, acceptance needs the latest bar to pass, rejection is final, and ware can only be thrown from an accepted batch of the right clay. Trend/drift per clay, pending-decision and flagged-clay reports included.

- **Firing credit packs**: prepaid credit bought at a discount capped at 30% of face value, invoiced exactly once and spendable only once that invoice is paid. Redemption draws packs oldest-expiry first and pays the member's own issued invoices — including a load's firing fees directly — through the billing core as a firing_credit payment, with every movement in a ledger the balance is always summed from. Packs expire (unspendable past their date even before the sweep), unused credit refunds at a policy haircut when membership ends, and low-balance, expiring and liability reports are included.

- **Kiln operator certifications**: who may light which kiln — per-fuel certificates (electric/gas/wood, higher fuel covering lower) with a cone ceiling and trainee/operator/instructor levels, assessment fees invoiced once, practice-hour or assessment-gated renewal inside a ninety-day grace, suspension and revocation with reasons, and enforcement at firing start: a named member operator must hold a live certificate for the kiln's fuel and the schedule's cone, trainees only under a supervising instructor. Coverage reports flag fuels with kilns but no operators.

- **Firing damage claims**: when the kiln eats somebody's work — a claim needs a broken piece or a major/ruined fault, names the firing and fault only when the records agree, and closes thirty days after the damage. Assessment caps at the declared value (defaulting to shelf price) and the payout follows the cause: studio/kiln faults in full, glaze/unknown shared, member fault denied outright, minus a capped deductible. Settlement is studio credit on a gift card derived from the claim code or recorded cash, with open-exposure and ageing reports.

- **Studio access fobs**: one live fob per member granted per zone (studio, glaze room, kiln room, chemical store) with policy hours — the kiln room needs a live operator certificate and stays open around the clock to holders, the chemical store never opens outside staffed hours. Every tap logs allowed or denied with the reason, member/membership state checks at the door, anti-passback keeps occupancy honest, lost fobs die immediately with a once-only replacement fee, and deposits invoice once and refund or forfeit with a reason on return.

- **Returns, exchanges and warranty**: sold ware returns within 30 days for refund or exchange and within a year for latent defects (crazing, dunting, glaze peeling), one live return per sale, condition assessment routing pieces back resalable, as seconds, or broken. Restocking fees waive for defects, refunds never exceed the amount paid and go to the original method, a gift card, or studio credit; exchanges re-check every availability rule and settle the difference once, and warranty claims end in repair, replacement or full refund.

- **Apprenticeship and mentorship**: one-to-one terms pairing an apprentice with a qualified mentor (teacher, instructor certificate, or two years a member) under a capacity cap, monthly fees invoiced once per period with a mentor stipend share accrued against them. Core and elective skill milestones are signed only by the pair's mentor with safety prerequisites, mentor hours are weekly-capped, reviews fall due monthly, completion needs every core skill plus minimum hours, and early exit refunds the unused fee slice.

- **Private parties**: group events by format capacity, instructor ratios, room-conflict and turnaround rules, deposit/balance invoicing, cancellation ladder, reschedule fees and piece pickup tracking.

- **Provenance**: certificates of authenticity with snapshot records, edition uniqueness, gapless ownership chain, loans, appraisals, condition events, reissue/revocation and verification.

- **Volunteers**: skills and certificate-gated roles, shift slots and weekly caps, credit ledger with expiry and gift-card redemption, strikes and suspension.

- **Glaze chemistry**: oxide profiles for raw materials and Seger/Unity Molecular Formula analysis of recipes — flux unity, silica:alumina ratio, expansion estimate, limit-formula verdicts per firing band, recorded snapshots, comparison and what-if substitution.

- **Kiln element health**: per-zone resistance drift against baseline with ok/watch/replace-due/critical bands, automatic maintenance tasks, replacement prediction, zone-balance checks, and load/firing gating when a zone is critical or failed.

- **Firing queue**: per-kind queues with a published priority score (membership tier, member kind, wait, paid rush), wait estimates from real shelf capacity, promotion into planned loads with skip reasons, head-of-queue offers with deadlines and strikes, and expiry sweeping.

- **Abandoned ware**: idle-ware cases with staged notices, a final-notice deadline extension, capped storage invoiced once on owner claim with release gated on payment, and disposal (reclaim/donate/studio sale/destroy) gated on deadline and two notices; candidate scan and summary included.

- **Ware auctions**: proxy maximum bidding with a published increment ladder, reserve jump, buy-now, anti-sniping extensions, once-only hammer invoicing with settlement gated on payment, commission split, winner default and second-chance offers to the runner-up.

- **Colour lab**: CIELAB targets and spectrophotometer readings with CIEDE2000 verdicts, per-glaze consistency and drift, three-reading approval, and unknown-colour matching against active targets.

- **Blend experiments**: line and triaxial glaze grids with exact point recipes and gram splits, fired-point assessment, and once-only promotion of winners into draft glazes.

- **Clay body blends**: house-body recipes with weighted properties and shared-cone activation, aged production batches with exact splits, and member draws against remaining weight.

- **Damp boxes**: humidity-banded slow drying with slot capacity, purpose day limits, mould-risk readings, care log, and overdue placement reports.

- **Catalogue**: photo shoots and shot-type photographs with resolution verdicts, checklist-gated per-channel listings, price events, and stale-listing detection.

- **Firing watch**: rostered attendance shifts with check-ins, alarm observations, live-firing handover notes, coverage gaps, and overdue check-in detection.

- **Kiln relining**: lining inspections with computed verdicts from cracked/spalled bricks and mortar loss, due reports, evidence-gated full relines, cure periods and cure firings, and cost-versus-budget completion that returns the kiln to service.

- **Surface decoration**: technique sessions gated by ware stage (leather-hard carving, bisque wax resist, overglaze decal/lustre with refire-cone and food-safety rules), coat-capped steps, and value-added, history and workload reports.

- **Stoking and atmosphere**: wood/gas crew logbook with fuel-weighted stokes, damper/burner settings, temperature-gated salt/soda, paired reduction periods, and stoke-rhythm and stall reporting.

- **Repeat production series**: runs of one form to a fired size and tolerance, wet size derived from clay shrinkage, maker/clay/form-matched wet pieces measured into pass/undersize/oversize/mixed verdicts, completion gated on passing count, yield and deviation-drift reports.

- **Joining and assembly**: handles/spouts/lids joined only at leather-hard in the same clay body, moisture-gap rules by method (slip-only within 1.0%, nothing over 3.0%), thickness-derived slow drying under wrap, crack-length inspection outcomes, and failure-rate-by-part/method reporting.

- **Thermocouple calibration**: one live sensor per kiln zone, reference-method calibrations with offset verdicts (pass/adjust/replace), corrected readings refused for failing sensors, due/never-calibrated lists and offset-drift reporting.

- **Ware bats**: flatness inspections with pass/watch/warped/damaged verdicts, one-piece assignments with foot-margin and canvas form rules, held-too-long and inspection-overdue attention, and a per-material report.

- **Propane fuel**: tanks bound to gas kilns, deliveries that cannot overfill, readings with consumption and leak checks, hydro-test tracking, and a burn-rate report with days of supply and cost per kilogram.

- **Overglaze decals**: motif stock and firing bands per design, applications only on glaze-fired ware with non-food-safe designs refused on food ware, plus low-stock attention and a success-rate report.

- **Raku sessions**: gas/wood kiln sessions with lead plus separate safety officer, PPE gate, technique-gated piece entry with food ware refused, hot pulls near target, reduction bins, crackle ratings, attention and technique success report.

- **Wild clay**: dug batches under permission, weighed soak/levigate/sieve/dry/wedge processing with yield, cone test bars, contaminant screen gate, approval and draw-down, attention and yield report.

- **Slab rollers**: bed-fit slab production with pass-bite rules, gap-check maintenance gating, defect and trim-waste reporting.

- **Ball mills**: glaze milling with jar-fill cascade rules, iron-contamination refusal, residue verdicts and media wear.

- **Wood ash washing** (`ashwash`): ash batches by species with a caustic PPE gate, soak-and-decant cycles whose pH must fall, ready only after three cycles at pH 8.5 or below, dried-yield weighing, member draws and cone melt tests.

- **Terra sigillata** (`terrasig`): levigated sig batches checked for mix ratio and deflocculant dose, top-then-middle siphons after real settling time, ready only inside the SG 1.10-1.25 window, member draws and burnish-test sheen records.

- **Soda vapour firing** (`sodafire`): soda/salt sessions in gas or wood kilns only (electric refused), wadding and ventilation gates, charge checked per litre of chamber, introductions logged by method/temperature/port, surface results per piece and corrosion inspection before the kiln fires again.

- **Glaze spray booth** (`spraybooth`): booths with fan/filter registration, spraying sessions checked for gun pressure window, glaze gravity band and respirator, filter hours loaded by session minutes with a change-due lockout, and overspray reclaim tracked against glaze used.

- **Kiln wash**: recipe batches with alumina floor, shelf coats with drying and cone rules, flaking inspections and report.

- **Forms**: hump/slump/drape forms with slab-thickness, dwell and shrinkage rules, service gate and success report.

- **Chucks**: trimming chucks with rim-fit windows, leather-hard band, foot and shavings rules, service gate and success report.

- **Pitfire**: pit/trench/barrel sites with clearance, load, weather and temperature rules, cleaning gate and success report.

- **Filter presses**: register by plates, plate size, pressure ceiling and cloth; cycles judged by solids band, cake moisture, mass balance and recovery, with a cloth service gate and success-rate report.

- **Pugmills**: register by barrel, motor, de-airing chamber and throughput rating; runs judged by moisture window and shift, mass balance, vacuum and air-pocket honesty, with a kilogram service gate and success-rate report.

- **Blungers**: register by tank, blade, motor and solids ceiling; batches judged by computed solids, specific-gravity consistency, deflocculant dose, mixing time and sieve residue, with a service gate and success-rate report.

- **Sieves**: register by mesh, diameter, material and frame; runs judged by computed residue, throughput ceiling and kind mesh floors, with a service gate and clean-rate report.

- **Clay traps**: sediment interceptors under the sinks — capacity-per-sink sizing, honest clear/cloudy/overdue inspections with turbidity, pH and flow rules, a cleaning gate, and sediment disposal records.

- **Rendering**: thematic `render_*` modules behind the `render` facade

- **CLI parsing**: thematic `parser_*` registrar modules

- **Performance**: batched list decoration on every list view (core money/studio lists and all equipment and materials lists), with query-count tests pinning the bounded SELECT counts

- **Load planning**: `load plan` dry-run shelf packing with refusal reasons

- **Bucket forecast**: `bucket forecast` consumption projection

- **Arrears aging**: `invoice aging` member statement with due-date buckets and credit netting

- **Firing cost recovery**: `energy recovery` checks whether each metered firing paid for itself — fees plus invoiced energy against metered cost plus furniture wear — with collected-vs-charged, shortfall and the fee uplift needed to break even.

- **Cashflow forecast**: `invoice forecast` projects expected inflow week by week — member/wholesale invoices, layaway installments, commission balances, membership charges — haircut by age and set against gift-card, credit and deposit liabilities.

- **Firing calendar**: `load calendar` shows per-kiln occupancy from planned loads (duration + cooling + turnaround), clash detection with earliest feasible start, unscheduled loads and service warnings.

- **Studio valuation**: `valuation` totals assets (materials, finished ware, work in progress, kiln furniture, receivables) against gift-card/credit/deposit liabilities for a net position, with unpriced and contaminated-bucket warnings.

- **Studio doctor**: `doctor` runs severity-ranked integrity and invariant checks (SQLite integrity, foreign keys, invoice arithmetic, overlaps, audit sanity) with metrics; `--strict` exits 1 on errors.

- **Accounting periods**: non-overlapping periods with month-end close snapshots, a billing guard against backdating into closed books, reasoned reverse-order reopening and live-vs-snapshot variance reporting (`period add/list/show/close/reopen/report`).

- **Kiln capacity planner**: horizon planning (`planner capacity --weeks N [--on DATE] [--kiln-down CODE] [--extra-shift]`) that turns schedule durations and turnaround into per-kiln firing slots, groups queue demand by cone window, projects every queued piece FIFO into cone-compatible simulated loads with shelf packing, and reports utilisation, the bottleneck kiln, backlog weeks and warnings.

- **Member statements and tax summary**: `statement member CODE --year YYYY` gathers one member's year across invoices, firing credit, gift cards, retail, commissions, shelf rent and classes with monthly and year-over-year views; `statement tax --year YYYY [--quarter N]` reports studio gross receipts by stream without double-counting gift-card or firing-credit redemptions.

- **Fault root-cause analysis**: `faults report [--since DATE] [--until DATE] [--min-sample N]` correlates firing faults with kiln, schedule, cone, witness-cone deviation, operator, peak-temperature deviation, clay, glaze and shelf position, reporting denominators, lift versus baseline, excess faults, monthly trend and guarded plain-language findings.

- **Member retention**: `retention report [--on DATE] [--inactive-days N]` groups members into join-month cohorts with 3/6/12-month retention, lifetime value with top-decile concentration, and at-risk members with named reasons.

- **Batched lists**: invoice, booking, pass and commission lists decorate from batched lookups with bounded SELECT counts, pinned by query-count tests.

- **Grade fixes**: batched lists everywhere, Docker image, PyPI trusted publishing

### Billing and audit

- **Invoices**: draft → issued → part-paid → paid, void when unpaid,
  computed totals, overpayment refused, and once-only invoicing of
  sourced charges (firing fees, rentals, deposits).
- **Audit trail**: every mutation records actor, action and entity
  in the same transaction as the change.

## Development

```sh
pip install --require-hashes -r requirements-dev.lock  # hash-pinned dev tools
# (requirements-dev.txt is the input; regenerate the lock with
#  pip-compile --generate-hashes -o requirements-dev.lock requirements-dev.txt)
ruff check src tests && ruff format src tests
mypy src
python3 -m pytest -q --cov=src/kilnly --cov-fail-under=90
```

Standard library only at runtime; Python 3.10+. See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design and
[CONTRIBUTING.md](CONTRIBUTING.md) for the ground rules.

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2022 Marwan Othman.
