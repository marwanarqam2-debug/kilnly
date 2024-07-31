# Changelog

All notable changes to Kilnly are recorded here. Versions follow
semantic versioning; schema migrations are append-only, so any
older database upgrades in place.

## [Unreleased]

## [1.11.0] - 2023-12-25

### Added

- Exact Decimal arithmetic everywhere a fee or packing verdict depends on it: Decimal pi disc areas and cylinder volumes (loads, kilns, buckets, saggar), half-up money rounding in one place, exact decimal parsing for percents and specific gravity with float arguments converted through their shortest repr
- Operational logging (observability.py): stdlib logging under the kilnly namespace, stderr always, optional 0600 KILNLY_LOG_FILE, level from --verbose or KILNLY_LOG_LEVEL, every commit and rollback logged with action, entity and actor
- Real multiprocess concurrency test: four processes writing one on-disk database, exactly one winner racing the same code, audit rows and integrity verified

## [1.10.0] - 2023-12-25

### Added

- Remaining per-row getters removed from every list path (firings, loads, credits, external firing, safety and the rest): list decoration is now batched everywhere, pinned by query-count tests, so the changelog claim from 1.9.0 holds for the whole tree
- docs/WALKTHROUGH.md: worked end-to-end money path (member, draft invoice, sourced line, issue, part payments, period close snapshot, audit trail) with real command output, linked from the README
- Hash-pinned dev dependency lockfile (requirements-dev.lock, pip-compile --generate-hashes); CI installs with --require-hashes for a reproducible dev environment


## [1.9.0] - 2023-12-25

### Added

- Batched list decoration everywhere: every remaining equipment, materials and queue list (blungers, pugmills, clay traps, kiln furniture, accounting periods, ash wash, chucks, filter press, forms, grog, kiln wash, pit fire, saggars, soda firing, spray booth, terra sigillata, wedging, ball mills, slab rollers, damp boxes, cone packs, firing queue) now fetches aggregates and child rows in bounded GROUP BY / IN queries instead of per-row SELECTs, with query-count tests pinning the bounds
- One spendable-credit rule: billing.pack_is_spendable is the single predicate used by credits.member_balance, the FIFO draw and the set-based spendable_credit_cents, removing the duplicated money rule
- Store thread-safety made true: the SQLite connection is opened check_same_thread=False under the store lock, as documented
- Docker image (stdlib-only, non-root, database on a /data volume) with a CI docker build-and-smoke job, and a PyPI Trusted Publishing job in the release workflow
- Render facade grouped to one import block per thematic module (1516 to 526 lines, combine-as-imports) with a facade size cap in tests; structural tests replaced with behavioural ones

## [1.8.0] - 2023-12-25

### Added

- Batched list decoration for the core money and studio lists: list_invoices, list_bookings, list_passes and list_commissions now fetch related rows once (members, resources, invoice lines and payments, commission piece links and deposit/balance charge invoices) and join in memory instead of a get_* call per row, so SELECT counts stay bounded as rows grow
- New grouped_rows store helper batch-fetches child rows for many parents in one query with the same TABLES/column allowlist validation as rows_by_id, and query-count tests pin the bounded counts for all four lists

## [1.7.0] - 2023-12-25

### Added

- Member retention analytics (`retention report [--on DATE] [--inactive-days N]`): join-month cohorts with 3/6/12-month activity retention (horizons not yet elapsed report as not measurable, never as churn), per-member lifetime value from invoice payments plus exactly-matched retail purchases net of refunds with ambiguous buyer text left unattributed, top-decile concentration, and at-risk members with named reasons (inactivity window, booking rhythm halved versus the prior quarter, membership/pass expiring within 30 days), plus churned count and median tenure
- List batching: list_pieces, list_glazes, list_schedules and list_kilns now decorate from batched rows_by_id lookups instead of per-row get_* calls, with query-count tests pinning the bounded SELECT count

## [1.6.0] - 2023-12-25

### Added

- Firing fault root-cause analysis (`faults report [--since DATE] [--until DATE] [--min-sample N]`): fault rates per firing and per 100 pieces, breakdown by kind and severity, monthly trend, and correlation dimensions (kiln, schedule, target cone, witness-cone deviation band, operator, peak-temperature deviation band, clay body, glaze, shelf position) each with denominators, lift against the window baseline and excess faults
- Minimum-sample guard (default 5 firings) flags under-sampled groups and bars them from findings; plain-language findings are generated only from groups passing sample, lift, fault-count and excess thresholds, and worst combinations (kiln+glaze, schedule+cone, kiln+schedule) rank by excess faults
- Analytical renderers (capacity planner, fault report) moved to a new render_reports module, bringing render_kilns back under the module-size limit; parser command-count test updated for planner, statement and faults

## [1.5.0] - 2023-12-25

### Added

- Member annual statement (`statement member CODE --year YYYY`): invoiced and paid split cash vs gift-card/firing-credit settlement, invoiced charge types by source (shelf rent, class fees, membership, commissions, firing fees), firing credit bought/redeemed/expired, gift cards bought and redeemed, retail bought and made, commissions, shelf rentals, classes, monthly breakdown and year-over-year comparison
- Studio tax summary (`statement tax --year YYYY [--quarter N]`): cash gross receipts by stream (invoice cash payments, retail net of refunds, wholesale payments) with gift-card and firing-credit redemptions and consignment gross excluded to avoid double counting, receivables and gift/credit liability at period end, and sales tax reported as not recorded because no tax field exists in the schema

## [1.4.0] - 2023-12-25

### Added

- Kiln capacity planner (`planner capacity`): per-kiln firing slots from schedule durations plus turnaround, queue demand by cone group, FIFO projection of every queued piece into cone-compatible simulated loads with real shelf packing, bottleneck kiln, utilisation, backlog weeks and warnings for maintenance, expired entries and cone groups no kiln can fire
- What-if planning with --kiln-down to simulate losing a kiln and --extra-shift to work the turnaround the same day, plus unqueued drying/glazed pipeline counts

## [1.3.0] - 2023-12-25

### Added

- Accounting periods with non-overlapping windows, month-end close snapshots (invoiced, collected, retail, gift-card liability and receivables as of period end), blockers for contradictory records and warnings for drafts, unpaid invoices and expiring gift cards
- Billing guard: issuing an invoice or recording a payment dated inside a closed period is refused; reopening needs a reason, goes in reverse order, keeps snapshot history and the period report flags live-vs-snapshot variance
- period CLI command (add/list/show/close/reopen/report) with --json, plus fixes for a stale parser command count and a missing render re-export

## [1.2.0] - 2023-12-25

### Added

- Studio doctor: 25+ read-only health checks -- SQLite integrity, foreign keys, schema/table inventory, database permissions, invoice/gift-card/credit arithmetic, booking and shelf overlaps, firing/load kiln agreement, audit-trail sanity -- severity-ranked with samples, operational metrics, and --strict exit 1 for backup/CI gating.

## [1.1.0] - 2023-12-25

### Added

- Studio valuation: valuation reports assets from the records — materials at weighted-average cost, finished ware at shelf price beside final cost-sheet totals with unpriced/uncosted warnings, work in progress at clay value, kiln furniture at replacement cost, receivables — against gift-card, firing-credit and residency-deposit liabilities, with glaze bucket and reclaim volumes and a net position

## [1.0.0] - 2023-12-25

### Added

- Yield report: firing yield ranks severity-weighted fault rates (minor 1, major 3, ruined 10) per 100 pieces by kiln, schedule, clay and glaze over a window, attributes piece-named faults to clay/glaze and unnamed faults only to kiln/schedule, averages witness-cone deviation per kiln to surface hot/cool drift, and flags groups under three firings as small-sample

## [0.99.0] - 2023-12-25

### Added

- Firing calendar: load calendar gives a per-kiln outlook over a window — planned and ready loads occupy their kiln for schedule duration plus fuel cooling and turnaround, overlapping loads are flagged as clashes with the earliest feasible start, unscheduled loads are counted, and out-of-service or service-due kilns warn before anyone plans into a service week

## [0.98.0] - 2023-12-25

### Added

- Cashflow forecast: invoice forecast buckets expected inflow by week from open member and wholesale invoices, layaway installments at their own due dates (plan invoices excluded so nothing counts twice), uninvoiced commission balances and due membership charges, haircut by invoice age, against gift-card, firing-credit and residency-deposit liabilities with a coverage verdict

## [0.97.0] - 2023-12-25

### Added

- Firing cost recovery: energy recovery reports whether each metered firing covered its metered energy plus a furniture wear allowance (replacement cost spread over material firing life) from firing fees and invoiced energy shares, with collected cash pro-rated from the carrying invoices, per-member shares, shortfall, fee uplift per piece and in percent, and healthy/thin/under-recovered verdicts

## [0.96.0] - 2023-12-25

### Added

- Arrears aging statement: invoice aging buckets by due date, unbilled drafts, firing-credit netting and next-action severity per member (invoice aging)

## [0.95.0] - 2023-12-25

### Added

- Glaze bucket forecast: `bucket forecast` projects when each active bucket runs dry from measured dip consumption in a configurable window, with dips/days left, empty date, top-up volume and reorder/watch verdicts

## [0.94.0] - 2023-12-25

### Added

- Kiln load planner: `load plan` dry-runs best-fit shelf packing for candidate pieces using the real packing compatibility checks, reporting placements, per-member fees and exact refusal reasons without writing anything

## [0.93.0] - 2023-12-25

### Added

- Fix list-view N+1 queries: sieve stats in one GROUP BY, fob decoration in four batch queries, load items in one JOIN, plus a shared rows_by_id batch helper in the store
- Move the read-only command set out of cli.py into readonly.py with a parser-classification test
- Query-count tests assert list views stay flat as rows grow and match the single-record getters

## [0.92.0] - 2023-12-25

### Added

- Split the 5,322-line schema.py into four append-only schema_migrations_* parts (v1-v22, v23-v44, v45-v66, v67-v88) concatenated by schema.py; DDL verified byte-identical by hash
- Schema tests assert the parts concatenate in order to the full migration chain

## [0.91.0] - 2023-12-25

### Added

- Split the 4,828-line parser.py into seven thematic parser_* registrar modules; build_parser now only wires global options and registrars
- Parser tests assert all 106 commands still register and no registrar exceeds 1,000 lines

## [0.90.0] - 2023-12-25

### Added

- Split the 6,790-line render.py into seven thematic render_* modules (core, glazes, ware, kilns, studio, materials, commerce) behind a re-exporting facade
- Facade completeness tests assert every renderer is re-exported exactly once and no render module exceeds 1,400 lines

## [0.89.0] - 2023-12-24

### Added

- Grog batches registered by source, fired cone, input weight and crusher, with food-safety and crushing rules (glaze scrap never food-safe, purchased grog uncrushed, studio scrap must be crushed) and an expected-yield calculator.
- Grading by mesh with mass balance: graded output never exceeds input, dust over 40% means over-crushing, and a batch at 95% graded closes.
- Issues draw down per-mesh stock with purpose rules (raku needs coarse or medium); attention, report and summary track ungraded and depleting batches.

## [0.88.0] - 2023-12-24

### Added

- Saggars registered by diameter, height, wall thickness, clay type and max cone, with sizing rules (wall against diameter, porcelain cone cap, stability, refractory above cone 12) and an expected-size calculator.
- Firings record cone, atmosphere, outcome and pieces protected; cracked or warped saggars go to maintenance, failed ones retire, and a service gate blocks firing past the interval.
- Kiln-wash, patch and grind services reset the counter; attention, report and summary surface saggars due service or with poor records.

## [0.87.0] - 2023-12-24

### Added

- Clay traps registered by capacity, chambers, material and sinks served, with sizing rules (litres per sink, chamber volume, material limits) and an expected-capacity calculator.
- Trap inspections judged honestly: turbidity, sediment share, discharge pH band and flow consistency decide clear/cloudy/overdue, with a cleaning gate at the service interval.
- Cleanings record sediment removed and disposal route and reset the counter; attention, report and summary surface overdue traps.

## [0.86.0] - 2023-12-24

### Added

- Sieves by mesh, diameter, material and frame, with fine-mesh stainless, large-diameter steel-frame and coarse-brass specification rules
- Aperture from mesh and expected sieving time by mesh band; runs judged by computed residue percentage, throughput ceiling, kind mesh floors (glaze 60, slip 40) and exact clean/slow/blinded verdict partition
- Run-count service gate, clean-rate attention/report and summary

## [0.85.0] - 2023-12-24

### Added

- Blungers by tank size, blade (propeller/paddle), motor and solids ceiling, with paddle, propeller-stall and motor-power specification rules
- Batches judged by computed solids band and ceiling, specific gravity checked against the recipe, deflocculant dose per kilogram with verdict honesty, tank volume, mixing time and sieve residue
- Batch service gate, success-rate attention/report and summary

## [0.84.0] - 2023-12-24

### Added

- Pugmills by barrel diameter, motor, de-airing chamber and rated throughput, with specification rules for vacuum power, large plain barrels and feed rate
- Pugging runs judged by plastic moisture window, moisture-shift limit, mass balance and recovery, throughput ceiling, working-vacuum and smooth-log honesty against counted air pockets
- Kilogram service gate, success-rate attention/report and summary

## [0.83.0] - 2023-12-24

### Added

- Filter presses by plate count, plate size, pressure ceiling and cloth, with cotton refused on large presses
- Pressing cycles judged by pumpable solids band, pressure ceiling, minutes per plate, cake-moisture plastic window, firm-cake honesty and solids mass balance with recovery floor
- Cloth service gate, success-rate attention/report and summary

## [0.82.0] - 2023-12-24

### Added

- Pit firing sites (pit/trench/barrel) with lining, clearance and floor-area capacity rules
- Firings judged by load fit, fuel per piece, peak-temperature band and duration, weather and wind gates, food ware refused
- Cleaning gate, success-rate attention/report and summary

## [0.81.0] - 2023-12-24

### Added

- Trimming chucks (cylinder/cone/pad/grip) by material with geometry rules and use-count service intervals
- Trimming sessions judged by per-kind rim fit windows, leather-hard moisture band, foot depth, shavings rate and tool rules
- Service gate, success-rate attention/report and summary

## [0.80.0] - 2023-12-24

### Added

- Handbuilding forms (hump/slump/drape/press) by material with diameter/depth geometry checks and use-count service intervals
- Drape sessions judged by slab thickness against form depth, moisture band, per-material dwell windows and foam release rules, with computed finished size after shrinkage
- Service gate, success-rate attention/report and summary

## [0.79.0] - 2023-12-24

### Added

- Kiln wash batches with alumina/kaolin/silica recipes in exact tenths summing to 100, high-fire alumina floor and gravity band
- Shelf applications in two to four thin coats with minimum drying, one live coat per shelf, stale/contaminated batch gates
- Cone-checked firing counts per coat, inspections retiring flaking or glaze-fused coats, attention/report/summary

## [0.78.0] - 2023-12-24

### Added

- Wedging stations by surface (canvas/plaster/wood/concrete) with renewal intervals in kilograms wedged and wire-cutter flags
- Sessions judged by purpose moisture bands, per-surface weight-loss ceilings, plaster-drying rule and derived air-pocket cut-check verdicts
- Surface renewal gate, attention list, method/clay report and summary

## [0.77.0] - 2023-12-24

### Added

- Glaze spray booths with fan-capacity floor, per-gun pressure windows, spraying gravity band and a respirator gate
- Filter loading by session minutes with change-due lockout, overspray reclaim accounting, attention, report and summary

## [0.76.0] - 2023-12-24

### Added

- Soda and salt vapour firing sessions that refuse electric kilns, with wadding and ventilation gates and charge-per-litre limits
- Timed introductions by method and temperature, per-piece surface results, and post-firing kiln corrosion inspection

## [0.75.0] - 2023-12-24

### Added

- Terra sigillata levigation batches with water-to-clay ratio and deflocculant dose rules, ordered top/middle siphons and a specific-gravity ready window
- Member draws by millilitre, burnish tests with sheen verdicts, attention, yield report and summary

## [0.74.0] - 2023-12-24

### Added

- Wood ash washing batches with PPE gate, falling-pH wash cycles, dried yield, member draws and melt tests
- Ash attention, yield report by species and summary commands

## [0.73.0] - 2023-12-24

### Added

- Ball mills by jar volume and material and media type, with the bare media charge refused if it alone fills the jar past two thirds
- Milling runs binding mill, member and an active glaze with estimated jar fill held between 33% and 67% so media cascades, dry milling refused, steel jar or media refused for iron-sensitive glazes, sieve residue verdicts (fine, acceptable, coarse) with overgrinding and iron-shed warnings, and media wear charged to the mill each run
- Mill services (media top-up, lining, belt, cleaning, repair) with lining and belt work taking the mill into maintenance, attention list for worn media charge and repeated coarse residue, throughput report and summary

## [0.72.0] - 2023-12-24

### Added

- Slab rollers by drive, bed size and thickness range, with gap-check and calibration services: error beyond a millimetre takes a roller into maintenance until calibration returns it inside half a millimetre, plus canvas changes and cleaning
- Slab production runs binding roller, member and clay with a moisture window, bed-fit and thickness-range checks, pass counts so no pass bites more than 10 mm, texture, counted defects, trim waste percentage and fired slab size predicted from clay shrinkage
- Roller attention list (maintenance, never used, defect-prone, gap check overdue), defect and waste report with warnings, and summary; also reformatted tests/test_raku.py which failed the format gate at HEAD

## [0.71.0] - 2023-12-24

### Added

- Extruder dies by shape (coil/hollow/tile/handle/square/hex) with opening dimensions, material, wear rating, sharpening and retirement
- Extrusion runs binding die, member and clay with a 17-26% moisture window, weighed input, column and cut arithmetic (cuts cannot exceed the column, offcut is waste), finished cut length predicted from clay shrinkage, and counted defects
- Die wear grows with throughput to a worn state, attention list (worn, never used, defect-prone), defect-rate report and summary

## [0.70.0] - 2023-12-24

### Added

- Wild clay batches dug under landowner permission (collection after expiry refused) with collector, source and raw weight
- Processing soak -> levigate -> sieve (named mesh) -> dry -> wedge with weighed inputs/outputs, no step creating clay, and computed yield
- Test bars by cone with shrinkage/absorption/bloating/cracking verdicts, contaminant screen, approval only with two cones and a passing bar, draw-down to exhaustion, attention and yield report

## [0.69.0] - 2023-12-24

### Added

- Raku firing sessions on gas/wood kilns with a lead and a different safety officer, PPE check before firing, reduction bins holding six pieces each, and per-piece fees
- Technique-gated entry (crackle/copper-matte/ferric on glazed ware, horsehair/naked from bisque), food ware refused outright, hot pulls within 75 C of target, reduction and cooling phases, crackle ratings and recorded outcomes before completion
- Attention list (past date, PPE unchecked, no pieces, in progress), technique success/crackle/reduction report with warnings and summary

## [0.68.0] - 2023-12-24

### Added

- Overglaze decal designs with motif stock, firing temperature bands and food-safety flags
- Applications only on glaze-fired or finished ware, non-food-safe designs refused on food ware, stock consumed per motif
- Decal attention list (out of stock, low stock, never used), usage and success-rate report and summary

## [0.67.0] - 2023-12-24

### Added

- Propane tanks bound to gas kilns with capacity, level, supplier and hydrostatic test intervals
- Deliveries that cannot overfill and readings with consumption, unexplained-gain flags and leak checks
- Fuel attention list (empty, low, hydro overdue, leak failed), burn-rate and days-of-supply report with cost per kg

## [0.66.0] - 2023-12-24

### Added

- Ware bats with material, diameter and pin-spacing rules, flatness inspections with pass/watch/warped/damaged verdicts
- One-piece-per-bat assignments with foot-margin and canvas-board form rules, release reasons and held-days
- Bat attention list (warped, damaged, never/overdue inspection, held too long), material report and summary

## [0.65.0] - 2023-12-24

### Added

- Thermocouple calibration: sensors registered per kiln zone and type with one live sensor per zone, calibrations against ice-point/boiling/reference-probe/cone references with method-plausible reference bands, offset verdicts pass within 5 C, adjust within 25 C with the correction applied to raw readings, and replace beyond that with corrected readings refused, date-ordered history, retirement freeing the zone, a due list (never calibrated, overdue by interval, replace-due) and a drift report comparing first and latest offsets with replacement warnings

## [0.64.0] - 2023-12-24

### Added

- Joining and assembly jobs for handles, spouts, lids, feet, knobs and lugs: part clay must match the piece's body, body/part moisture gap capped at 3.0% with slip-only joins allowed only within 1.0%, assembly gated to leather-hard ware with one open job per part kind, slow drying under wrap for thickness-derived days before unwrap, inspection by crack length (sound, hairline up to 10 mm, cracked failure), due-unwrap and per-piece readiness reports, and failure-rate reporting by part kind and method with mean moisture gap on sound versus failed joins

## [0.63.0] - 2023-12-24

### Added

- Repeat production series: runs declare fired height/diameter/weight targets with a tolerance band, wet throwing size derived from the clay body's shrinkage, pieces enter only if maker/clay/form match and the ware is still wet and uncounted elsewhere, measured verdicts pass/undersize/oversize/mixed per dimension, completion gated on the target count of passing pieces, and a yield report with mean deviations, drift-direction warnings, pace and past-due alerts

## [0.62.0] - 2023-12-24

### Added

- Stoking and kiln atmosphere log for wood and gas firings: timestamped crew events (stoke by fuel weight, burner/damper settings, ash pokes, salt/soda, reduction start/end) refused on electric kilns and cross-fuel (no burner on wood, no stoke on gas), only during the firing phase, in strict time order, salt/soda gated on a recorded temperature of at least 1000 C, reduction as a paired state that cannot start twice or end unstarted, and an atmosphere report replaying fuel totals, stoke rhythm with stall warnings past ninety-minute gaps, reduction minutes, open-reduction warnings, damper/burner moves, peak temperature and fuel per hour

## [0.61.0] - 2023-12-24

### Added

- Surface decoration sessions: eight techniques bound to the ware lifecycle stage they are physically possible at (slip/sgraffito/mishima/stamping on leather-hard, underglaze on trimmed-to-bisque, wax resist on bisque, decal/lustre overglaze on glaze-fired or finished), stage re-checked when a planned session starts, overglaze refire cone refused above 018 and food-ware lustre/decal gated on food-safe materials, one open session per piece, technique-specific steps with colour required for pigment work and per-technique coat caps, completion requiring steps and recorded minutes, labour-plus-materials value added, and piece history, decorator workload, overdue-planned and repeated-design reports

## [0.60.0] - 2023-12-24

### Added

- Kiln lining inspections and relining projects: inspections count cracked and spalled bricks with a computed sound/monitor/repair-soon/reline-now verdict (spalling or mortar loss alone can force the verdict), a due report for kilns never inspected, overdue, or demanding work, partial/full relining projects where a full reline needs inspection evidence or written justification, one open project per kiln, starting work puts the kiln in maintenance, bricks/mortar/labour accumulation capped at 120% of planned bricks, scope-based mortar curing (2 days partial, 7 full) before a cone-checked cure firing whose failure returns the project to work counted, and completion returning the kiln to active with service date stamped and materials-plus-labour cost against budget

## [0.59.0] - 2023-12-24

### Added

- Firing watch roster: attendance shifts binding an active member to a firing as lead or relief for at most twelve hours with no overlapping roster for a member, timestamped check-ins (normal, concern, alarm) only from the attendant on duty and only inside the shift window, handover notes required to complete a shift while the firing is still live, recorded no-shows and cancellations, a coverage report replaying shifts into covered minutes, unattended gaps and who is on duty at a moment, and an overdue check-in finder past a three-hour cadence

## [0.58.0] - 2023-12-24

### Added

- Photography and catalogue listings: photo shoots with a member photographer, photographs of glaze-fired or finished ware by shot type with unique filenames, resolution verdicts (print-ready, web-ready, too small) and alt text, a front/detail/scale photo checklist, per-channel listings whose publishing is gated on a finished priced piece, written title and description and a complete checklist, one live listing per piece per channel, recorded price-change events, pause/withdraw/mark-sold following the piece, stale-listing detection when ware sells or breaks, and a completeness report for finished ware

## [0.57.0] - 2023-12-24

### Added

- Damp boxes and drying cabinets: boxes with slot capacity and a target humidity band, placements of unfired ware for slow drying, holding at leather-hard or equalising with per-purpose day limits, one box per piece and full-box refusal, humidity readings judged too-dry/in-band/too-wet with mould-risk flagging after sustained readings above ninety percent, care events for watering, venting, cleaning and replastering, overdue and stale placement reports, removal outcomes including cracked rate, and retirement blocked while ware remains inside

## [0.56.0] - 2023-12-24

### Added

- Clay body blends: house bodies of two to four active clays in exact tenths summing to 100.0% before activation, weighted shrinkage/absorption/grog/price and a firing range that is the intersection of component ranges (no shared cone, no activation), production batches with exact component gram splits and cost, aging before a batch is ready to throw, member draws that cannot overdraw and use a batch up at zero, retirement blocked while clay remains on the shelf, wet-size planning and food-ware vitrification checks, and blend comparison

## [0.55.0] - 2023-12-24

### Added

- Glaze blend experiments: line blends walking one additive through an active base glaze in equal steps and triaxial grids mixing three corner materials, every point summing to exactly 100.0% with exact gram splits for its test batch, cone checks against clay and base glaze, planned/mixed/fired/assessed lifecycle with 1-5 point ratings, surface and defect notes, once-only promotion of a winning point into a draft glaze recipe (base scaled by the additive share, or the three corners), best-region centroid for triaxial grids, and experiment reports

## [0.54.0] - 2023-12-24

### Added

- Glaze colour lab: CIELAB colour targets with tolerance and illuminant optionally tied to a glaze, spectrophotometer readings on fired test tiles or glaze-fired/finished ware only (tile readings must name the tile's glaze, target readings must share its illuminant), CIEDE2000 distance with pass/marginal/fail verdicts, per-glaze consistency (mean, spread, worst pair, drift), target approval needing three non-failing readings with mean inside tolerance, and matching an unknown measured colour against active targets

## [0.53.0] - 2023-12-24

### Added

- Ware auctions with proxy (maximum) bidding: only finished ware free of consignment, layaway, set, wholesale, exhibition and abandoned-case claims can be listed, one live auction per piece, the maker cannot bid, increments follow a published ladder, the price is the least that keeps the leader ahead and jumps to the reserve when the leader maximum reaches it, buy-now ends the auction at the buy-now price, closing-day bids extend the close (anti-sniping, at most three times), unsold under reserve frees the piece, the winner is invoiced exactly once and the piece becomes sold only on payment with studio commission and maker net recorded, and an unpaid winner defaults after fourteen days with a second-chance offer to the runner-up at their maximum

## [0.52.0] - 2023-12-24

### Added

- Abandoned ware and lost property: cases open only on idle in-studio ware (not packed, consigned or queued), three staged notices at least fourteen days apart with the final notice extending the deadline, owner claim with capped storage invoiced exactly once and release gated on payment, unpaid claims lapsing back to open, and disposal gated on deadline plus two notices with methods fitted to the ware (reclaim unfired, donate bisque/finished, studio sale of finished ware with proceeds owed to the owner, destroy), plus an idle-ware candidate scan and ageing summary

## [0.51.0] - 2023-12-24

### Added

- Firing queue: ware queues per firing kind only in a loadable lifecycle stage, once at a time and never while packed in an open load, with a published priority score (membership tier, member kind, capped wait days, paid rush boost invoiced exactly once) and position/wait estimates from footprints ahead against the usable shelf capacity of kilns actually able to fire
- Promotion packs a planned load from the head of its kind's queue through the real packing rules, skipping unfit ware with recorded reasons; head-of-queue offers carry a two-day deadline, lapsed offers requeue with a strike and three strikes drop the entry, and entries expire after thirty days in the sweep

## [0.50.0] - 2023-12-24

### Added

- Kiln element health: per-zone cold-resistance readings against the installed baseline for electric kilns, drift bands (ok/watch/replace-due at 10%/critical at 15%), open-circuit failure, and a maintenance repair task opened automatically exactly once when a zone crosses into replace-due or fails
- Replacement prediction from rated firing life and observed drift-per-firing, zone-balance spread warnings for uneven heating, superseding replacement that keeps the old zone's reading history and cost, and a hard gate: a kiln with a critical or failed zone refuses to ready a load or start a firing

## [0.49.0] - 2023-12-24

### Added

- Glaze chemistry: raw-material oxide profiles (supplier analysis plus loss on ignition, 95-105% accountability, one active profile per material) and Unity Molecular Formula analysis of any complete recipe, flux oxides normalised to unity with silica:alumina ratio, alkali versus alkaline-earth balance and a calculated thermal-expansion estimate
- Limit-formula checks per firing band (earthenware, mid-fire, high-fire) with crazing/shivering and high-alkali warnings, immutable recorded analysis snapshots that go stale when their profiles retire, oxide-by-oxide comparison of two analyses, and a what-if material substitution that recomputes the formula before a bucket is committed

## [0.48.1] - 2023-12-24

### Added

- End-to-end CLI lifecycle tests for parties, provenance and volunteers, exercising every subcommand through the real parser and asserting on rendered output

## [0.48.0] - 2023-12-24

### Added

- Volunteer program: members enroll with stated skills, kiln-adjacent roles need a live operator certificate on the shift day, shifts carry slots and a credit rate per hour
- Signups respect slots, skill, the volunteer's own calendar and a twelve-hour weekly cap; attendance records actual minutes and earns studio credit into a ledger whose balance is always the ledger sum
- Credit expires after six months oldest-first and redeems as a gift card issued once per redemption; no-shows and same-day cancellations are strikes, three suspend until reinstated, unfilled-shift and hours-by-role reports included
- Quality fixes from the milestone grade: dynamic SQL column names are now enforced against allowlists via store.update_row, --verbose structured logging, .env.example, a real SECURITY.md threat model, and a tag-driven release workflow that builds and smoke-tests the wheel

## [0.47.0] - 2023-12-24

### Added

- Provenance and certificates of authenticity: one record per finished or sold piece, snapshotting maker, clay, glaze, form and dimensions so later register edits cannot rewrite a certificate
- Certificates issue only with a maker's mark and photographs on file, carry sequential numbers, and edition numbers are unique within a series
- Ownership moves as a chain with no gaps: sales and auctions carry a price, gifts and inheritances must not, dates never run backwards, and a piece on loan cannot change hands until it returns
- Loans with due dates and condition on return, overdue-loan report, accumulating appraisals with the latest as insured value, damage/restoration condition grades, lost-paper reissue invoiced once, revocation for fraud/error/destruction, and public verification by certificate number

## [0.46.0] - 2023-12-24

### Added

- Private parties and group events: celebration, corporate, school, family and private-group bookings in wheel (16 seats), mixed (24) and handbuilding (32) formats, with lead-time rules per kind and a 23:00 curfew
- Instructor ratio of one per eight guests (one per six for schools), teachers only, no teacher double-booked and no confirming under ratio; confirmed parties cannot overlap in the one studio, turnaround included, while quotes may
- Per-guest pricing with a minimum, add-ons (extra pieces, glaze session, catering space, photography, gift wrapping), deposit invoiced once at confirm, balance settled once against actual guests at completion or a refund recorded
- Cancellation refund ladder (full a fortnight out, half inside it, nothing inside a week), two reschedules with a late-move fee invoiced once each, thirty-day piece pickup window with unclaimed, upcoming, revenue-by-kind and summary reports

## [0.45.0] - 2023-12-24

### Added

- Apprenticeship and mentorship program: mentors qualify as teachers, instructor-certificate holders, or two-year members, with per-mentor capacity and one live mentorship per apprentice
- Monthly fee invoiced once per period in the residency pattern, mentor stipend as a stated share of fees accrued per period and paid never ahead of accrual
- Seeded core and elective skill milestones signed off only by the pair's own mentor, safety prerequisites before kiln loading and firing, weekly-capped mentor hours, monthly progress reviews
- Completion needs all core milestones plus minimum hours; early exit refunds the unused period slice with stipend clawback; overdue-review, mentor-load, progress and summary reports

## [0.44.0] - 2023-12-24

### Added

- Retail returns, exchanges and ware warranty: 30-day refund/exchange window and 365-day latent-defect warranty (crazing, dunting, glaze peeling) hung off live retail sales, one live return per sale
- Condition assessment routes ware back resalable, as marked-down seconds, or broken; restocking fee policy with defect/warranty waiver, refunds capped at amount paid to original method, gift card, or studio credit issued as a card
- Exchanges sell the replacement through the retail path so consignment/exhibition/layaway/set/wholesale blocks apply, difference invoiced once to member buyers or settled as credit; warranty repair/replace/refund outcomes
- Returns by reason, open-return liability with ageing, warranty outcomes by defect, and returns summary reports

## [0.43.0] - 2023-12-24

### Added

- Studio access fobs: one live fob per member, granted per zone (studio, glaze room, kiln room, chemical store) with policy hours per zone. The kiln room additionally needs a live operator certificate and is open around the clock to holders; the chemical store never opens outside staffed hours. Deposit invoices exactly once at issue.
- Every door tap is logged allowed or denied with the reason; member and membership state are checked at the door, anti-passback keeps the occupancy list honest, a lost fob is killed immediately with its replacement fee invoiced once, and return records the deposit refunded or forfeited with a reason. Occupancy, denied-tap and deposits-held reports included.

## [0.42.0] - 2023-12-24

### Added

- Firing damage claims: a claim needs a broken piece or a major/ruined firing fault, may name the firing (checked against the load) and the fault (checked against piece and firing), and closes thirty days after the damage. Declared value defaults to the shelf price; one live claim per piece.
- Assessment caps at the declared value and the payout share follows the cause — studio and kiln faults in full, glaze and unknown shared fifty-fifty, member fault denied rather than approved at zero — minus a capped deductible reported, not hidden. Settlement is studio credit as a gift card derived from the claim code (never invoiced, never twice) or recorded cash. Open-exposure, payout-by-cause and ageing past the fourteen-day decision target reports included.

## [0.41.0] - 2023-12-24

### Added

- Kiln operator certifications: per-fuel (electric/gas/wood) certificates with a cone ceiling and trainee/operator/instructor levels; a higher-fuel certificate covers lower fuels, never the reverse. Assessment fees invoice exactly once, one live certificate per member and fuel, and every transition is a reasoned event row.
- Renewal needs ten logged practice hours inside the validity window or a passed assessment, extends from the old expiry, and lapses beyond a ninety-day grace; suspension blocks firing immediately, revocation is final. Starting a firing as a named member enforces the certificate against the kiln fuel and schedule cone (trainees only under a supervising instructor). Expiring, per-fuel coverage against active kilns, and summary reports included.

## [0.40.0] - 2023-12-24

### Added

- Firing credit packs: prepaid credit in cents bought at a discount capped at 30% of face value, invoiced exactly once and spendable only once that invoice is paid. Redemption draws packs oldest-expiry first, pays only the owner's issued invoices, and mirrors onto billing as a firing_credit payment (payments table rebuilt in the migration); a dedicated redeem-load flow finds and pays a member's load firing-fee invoice. Balances are always the ledger sum across purchase, redeem, expire and refund rows.
- Packs cannot be spent past their expiry even before the expiry sweep lapses them. Unused credit refunds when the member leaves or their membership ends, minus a policy haircut (10% by default, reported not hidden). Low-balance, expiring-soon and liability summary reports included.

## [0.39.0] - 2023-12-24

### Added

- Clay lab tests: batches of clay sit pending until a shrinkage/absorption test bar decides them. Wet, dry and fired bar lengths give drying, firing and total shrinkage in exact tenths of a percent; dry versus saturated weights give absorption. The verdict compares total shrinkage to the clay body's spec within a tolerance, absorption to spec plus tolerance (lower is more vitrified, never a failure), and the firing cone to the clay's range.
- A failing bar quarantines its batch on the spot, including recalling a batch already accepted; a passing retest returns it to pending, acceptance requires the latest bar to pass, and rejection needs a note and is final. Pieces may only be thrown from an accepted batch of the matching clay body (piece add --batch). Per-clay trend and drift, pending-decision age and flagged-clay reports included.

## [0.38.0] - 2023-12-24

### Added

- Studio residencies: monthly terms for resident artists with a deposit of at least one month's fee invoiced once with the first period, included shelf units, wheel minutes and firing credit per period, and overage (shelf peak units, wheel minutes pro-rata, firing at face value) invoiced once when a period closes and the next opens.
- One live residency per member under a studio capacity cap that counts paused spots; pausing shifts period and term ends rather than billing unused time. Damage charges accumulate against the deposit with notes, early ending refunds the unused fee slice plus deposit minus damage and invoices damage beyond the deposit once, expired terms complete on the same deposit terms and may renew within thirty days if a spot is free. Renewal-due, occupancy and summary reports included.

## [0.37.0] - 2023-12-24

### Added

- Layaway and installment plans: a finished, genuinely available piece (not consigned, in a live set, promised wholesale, exhibited or already reserved) is held for an active member with a deposit of at least 20% and the balance split over 2-12 monthly installments in exact cents. Deposit and installments invoice exactly once on one billing invoice and every payment mirrors onto it; while a plan is active, retail sale, consignment, set membership and wholesale all refuse the piece.
- Payments allocate oldest-first, early and partial payments are fine and overpayment is refused. An installment paid past its grace days earns a capped late fee, assessed and invoiced exactly once. Missing an installment beyond the default window defaults the plan (deposit forfeited, installment money refunded, piece released); voluntary cancellation forfeits half the deposit. Paying the last cent completes the plan and sells the piece through the ordinary retail path. Due-soon, overdue/default-risk and summary reports included.

## [0.36.0] - 2023-12-24

### Added

- Slip casting and plaster molds: molds by form, part count and plaster type, with a reconditioning interval, a lifetime pour limit that retires the mold on the spot, and a drying rest in hours between pours. Damage and repair are recorded, a repaired or reconditioned mold dries for its rest period, and reconditioning resets the wear counter.
- Slip batches from one clay body with measured specific gravity, viscosity, deflocculant share and volume; each form casts only inside its gravity band, settled slip must be retested before pouring, and contaminated slip is done. A pour derives wall thickness from dwell minutes, draws net slip volume down, refuses a resting, worn, damaged or occupied mold, and enforces drain-after-dwell and firming time by part count before demolding (late demolds past a day are flagged). Demolding creates or links the ware piece in thrown state; defects (pinholes, tearing, warping, seam lines, air bubbles, cracking) record per pour with severity, major defects can scrap the piece, and defect rates report per mold and per slip batch.

## [0.35.0] - 2023-12-24

### Added

- Classes and workshops: courses taught by an active teacher or member at beginner, intermediate or advanced level, with capacity, price, a declared session count and clay/glaze-included flags. Sessions schedule up to the declared count and cannot overlap the same course, double-book the instructor, or take a room another course is using; cancelling an unheld session frees its slot.
- Enrollment checks the level prerequisite (a completed course one level down, or an instructor waiver note), waitlists in order when full, and promotes the first still-qualified waiting member on a cancellation. The fee invoices exactly once when a seat is taken, never for the waitlist; cancellation refunds by notice before the first session (full at fourteen days down to nothing once started, on what was paid, unpaid invoices voided) and cancelling the course refunds everyone in full. Attendance marks present/late/absent (late counts half) and completion needs every session held with students at 75% or better completing. Roster, fill-rate, instructor-schedule, revenue and summary reports included.

## [0.34.0] - 2023-12-24

### Added

- Glaze waste and chemical disposal compliance: drums by hazard class (lead/cadmium/toxic glaze, corrosive, silica slurry, contaminated clay, general) with capacity, derived fill level and an accumulation clock — ninety days for toxic classes, a hundred and eighty for the rest. Additions name their source (registered chemical, glaze, member) and are compatibility-checked: toxic chemicals never enter the silica drum, flammables and oxidizers never enter a glaze drum, non-food-safe glaze sludge goes toxic, and a drum never overfills.
- Drum inspections on an interval, with a failed inspection quarantining the drum until a pass clears it; sealing refuses empty drums and notes half-empty ones. Pickup manifests name the licensed hauler, take only sealed drums, segregate incompatible hazard classes, and collection is gated on the chemical-store safety check. Disposal needs a certificate reference; manifest cost allocates by fill volume and on to the members whose waste filled the drums. Overdue-drum, inspection-due, fill-alert and summary reports included.

## [0.33.0] - 2023-12-24

### Added

- Wholesale accounts for cafes, restaurants and retailers: base trade discount deepened by volume tiers (gross value or piece count, capped at 60%), credit limits, net terms and order minimums. Orders draft from finished ware only — consigned, in-set, exhibited or already-promised pieces cannot join, graded rejects cannot join at all and seconds join at their graded price — and confirming re-checks every piece and price, enforces minimums and credit, and reserves the ware against retail sale, consignment and set membership.
- Fulfilment sells each piece at its exact allocated share of the discounted total and raises one net-terms invoice; payments refuse overpayment, statements show balance, overdue and credit owed, and unsold ware returns inside sixty days at full credit saleable (restocked) or half credit damaged (broken). Maker payouts follow retained net less the studio cut.

## [0.32.0] - 2023-12-24

### Added

- Tool lending library: banding wheels, bats, ribs, calipers and extruder dies registered by kind, condition and replacement value, checked out to active members with a due date from the tool's loan period. Damaged, poor, in-maintenance and service-overdue tools cannot be lent; a member holding five tools or one overdue loan cannot take another.
- Returns price the loan: overdue fines per day capped at replacement value, damage charges by condition steps lost, poor/damaged returns routed to maintenance, lost tools charged at full replacement, renewals bounded and refused once overdue, and every charge invoiced to the member exactly once. Overdue, maintenance-due and summary reports included.
- CI now runs pip-audit on the pinned dev tools, and Dependabot watches pip and GitHub Actions weekly.

## [0.31.0] - 2023-12-24

### Added

- Matched ware sets: a set declares its target composition by form (six plates, six bowls) and only finished ware from its maker, in a form it still needs, matching the clay and glaze already in the set, can join — unless declared mixed. Graded rejects and consigned ware cannot join, and a piece sits in one live set at a time.
- A piece in a live set cannot be sold or consigned alone; the set sells whole at its bundle-discounted price (discount capped at 30%) with the price allocated back across pieces in exact cents as ordinary retail sales, or is broken up with a note. Replacement swaps a piece for a matching one keeping the set complete; completeness is always derived from targets.

## [0.30.0] - 2023-12-24

### Added

- Firing energy metering: each finished firing (completed, failed or aborted) is metered once from the kiln's cumulative meter — kWh for electric, cubic metres of gas, kilograms of wood, all in integer milli-units — with meter continuity enforced and replaced meters requiring a note.
- Actual use is priced at a tariff and compared with the schedule estimate; variance beyond 15% is flagged, and the per-kiln variance report warns when over-estimate creep suggests ageing elements. Mis-read meters can be amended before allocation, never after.
- Energy cost is allocated across the load by each piece's firing-fee share in exact cents (largest remainder) and invoiced to owners exactly once; unmetered-firing and per-member totals reports included.

## [0.29.0] - 2023-12-24

### Added

- Finished-ware quality grading: inspections of glaze-fired and finished ware record each flaw (kind, severity, location), score it, and grade the piece first, second, third or reject — major structural damage rejects on its own, and food-contact glaze faults on the inside demote food ware permanently.
- Grades move money and gate sales: seconds are marked down 25% and thirds 50% on the shelf price (base kept for re-inspection), retail and consignment refuse to price above the graded price, and rejects cannot sell or consign at all.
- Dispositions accept saleable ware, send refireable glaze faults back to glazed at the restored base price, or break rejects with a note; re-inspection supersedes the previous verdict. Uninspected-finished, seconds-inventory, flaw-by-glaze/clay and summary reports included.

## [0.28.0] - 2023-12-24

### Added

- Ware repair and restoration: intake assessment of chips, cracks, breaks, shatters and glaze faults, with a method-compatibility matrix — kintsugi/epoxy for structure (epoxy refused for severe shatters), refire/reglaze only for glaze faults with a declared clay top cone, and resin methods on food ware requiring the customer's recorded waiver since the seam is not food-safe.
- Quotes by method and severity with a promise date; half as a deposit invoiced exactly once on approval (walk-ins at the counter), bench work gated on the deposit actually being paid, material usage with billable extras, method-specific curing, and a quality-check loop where failures become counted rework and a fourth attempt needs a manager's note. Balance invoiced once at ready.
- Collection gated on settlement and starting a 180-day warranty; warranty claims reopen the job as free work, ready ware uncollected for ninety days is abandoned, and a repaired studio piece returns to finished minus its food-ware flag when the method took that away. Workshop queue, overdue and warranty reports included.

## [0.27.0] - 2023-12-24

### Added

- Packing and shipping for sold and commission ware: shipments to a named recipient with carrier, service and zone, linked only to finished or sold pieces with one live shipment per piece.
- A packing checklist generated from the ware in the box — fragility by form and wall thickness drives bubble wrap, void fill, fragile labels, double-boxing, moisture barriers, corner protectors for plates/tiles and dividers for shared boxes — checked off by name before the parcel can be packed.
- Parcel pricing from billable weight (scale versus dimensional), service and zone, with insured value capped at what the ware sold for and an insurance premium; shipping invoiced exactly once and dispatch gated on settlement. Tracking scans, signed delivery, returns restocking sold ware to finished, transit-damage claims capped at the insured value with approve/pay/deny, and in-transit, overdue and claims reports.

## [0.26.0] - 2023-12-24

### Added

- External firing service: outside potters drop off ware for bisque, glaze or luster firing. Intake is an assessment of the declared clay cone range, glaze food-safety and dryness — unknown clay, damp bisque ware and undeclared food-safety are held until answered or dried, while known incompatibilities (glaze cone outside the clay's range, bisque hotter than the clay matures, non-food-safe glaze on food ware) are refused outright.
- Shelf-space pricing by footprint, piece count, firing type, cone heat, weight and rush; a rush-first queue; packing onto a real planned kiln load of the same kind and cone sharing shelf space with members' pieces, or standalone whole-kiln firing, with kiln fit rules.
- Firing linked to the completed firing log, a fourteen-day pickup window after which storage accrues daily by footprint, post-firing damage recorded against the firing with compensation capped at the price, members invoiced exactly once (fee plus storage lines) and walk-ins settled at the counter before ware is collected. Queue, overdue-pickup and revenue reports included.

## [0.25.0] - 2023-12-24

### Added

- Supplier deliveries: a delivery is drafted against a supplier with lot lines per material (lot code, grams, damaged grams, unit cost, expiry) and received in one transaction — damaged grams are recorded but never stocked, a lot expired on arrival refuses the whole delivery, and every stocked line posts a purchase movement and becomes a material lot.
- Material lots with first-in-first-out remaining quantities replayed from the movement ledger (pre-lot stock included), expiry states, an expiring-lots report, and lot write-off posting a waste movement pinned to that lot.
- Stocktake sessions: many materials counted under one code with expected snapshots, a reason required for every variance, recounts replacing lines, one open session at a time, and closing posting one adjustment per variance to bring the ledger to the counted quantities.
- The reorder report now annotates expired and expiring lot grams and reports usable stock, since grams in an expired lot are not stock however the ledger counts them.

## [0.24.0] - 2023-12-24

### Added

- Booking waitlist: members queue for a taken wheel or bench (a free slot must be booked directly), with queue position, duplicate and double-booking refusal, withdrawal, and an expiry sweep for slots whose day has passed.
- Cancellation policy: cancelling prices the notice given — free at 48 hours or more, 25% of the fee inside 48, 50% inside 24, the full fee inside 4 hours — recorded on the booking, waivable only with a note, and invoiced exactly once through the billing core, immediately or later.
- Waitlist promotion on cancellation: the first waiting member who can actually take the freed slot (still active, not booked elsewhere then, resource in service) is promoted into a real booking in the same transaction; manual promotion and a waitlist/cancellation summary included.

## [0.23.0] - 2023-12-24

### Added

- Chemical register: every glaze chemical with hazard class, storage area, required PPE, an optional linked material and holding limit, and its safety data sheet with review expiry. Toxic and corrosive chemicals must live in the chemical store, nothing flammable or oxidising in the kiln room, hazardous chemicals need PPE recorded and the worst need an SDS on file; quarantine, reactivation and retirement all need a note, and SDS renewal is tracked.
- Silica cleaning log: wet-cleaning per area on its own interval (weekly in the kiln and glaze rooms), with dry sweeping refused where clay and glaze dust settles because it puts silica back in the air.
- Ventilation clearance: the latest kiln-room ventilation check now gates firing — a failed or overdue check blocks starting a firing until a passing check is recorded — plus a safety attention report gathering clearance, overdue cleaning, quarantined or over-limit chemicals and expired/expiring SDS sheets.

## [0.22.0] - 2023-12-24

### Added

- Gift cards: fixed-amount cards with expiry, optionally invoiced to the purchasing member exactly once through the billing core.
- Redemption pays an issued invoice up to the lesser of card and invoice balance, recording the payment with the new gift_card method (payments table rebuilt in the migration); spent cards exhaust, refunds credit back capped at the issued amount, transfers reassign the recipient, and voiding a partly spent card is refused.
- Expiry sweep releasing remaining liability with events, and a liability report (issued, outstanding, expiring within 30 days, past expiry awaiting sweep).

## [0.21.0] - 2023-12-24

### Added

- Ware costing: cost sheets built from existing records — clay by recorded weight at the body price plus wastage, glaze by actually dipped bucket volume or a surface estimate at a cost per litre, firing fees actually charged in kiln loads, labour minutes at an hourly rate, and a noted other-cost line.
- Overhead and markup percentages with a suggested price rounded up to a clean price point; one draft per piece, final sheets immutable, re-costing by superseding sheet, and explicit application of the suggested price to unsold ware.
- Underpriced report for finished ware priced below its final sheet or lacking one, margin report comparing sold prices against cost, and a costing summary.

## [0.20.0] - 2023-12-24

### Added

- Glaze buckets: mixed batches of an active glaze with capacity, volume, target and measured specific gravity (integer thousandths), and a sieve interval; a bucket is mixed only from an active glaze and never fills past capacity.
- Sieving with optional gravity re-measurement, water thinning and flocculant adjustments that must move gravity in the physically possible direction, and top-ups whose gravity blends by volume-weighted average.
- Dipping bisque-fired ware draws volume by piece surface and coats, refusing sieve-overdue, too-thick/too-thin, contaminated or retired buckets, clay-incompatible glazes, and non-food-safe glaze on food ware. Contamination takes a bucket out of service until cleared with a note or retired; every change is an append-only bucket event, with attention and summary reports.

## [0.19.0] - 2023-12-24

### Added

- Membership plans (monthly price, included booking minutes,
  shelf/firing discount rates, guest passes) and memberships with
  one live plan per member, bounded freezes (at most 92 days),
  plan changes and ending.
- Monthly dues charges per period, prorated by live unfrozen days
  so mid-month joins, freezes and early endings price honestly; a
  fully frozen month records a zero waived charge. Charges are
  generated once per period (individually or for everyone),
  invoiced exactly once through the billing core, and waived only
  with a reason.
- Arrears report (uninvoiced dues plus overdue dues invoices),
  member statements, entitlements against actual booked minutes,
  and a summary with monthly recurring revenue.

## [0.18.0] - 2023-12-24

### Added

- Kiln furniture register (shelves, posts, stilts, cookies,
  saggars, setters) by material, cone rating, condition and
  optional dedicated kiln, with kiln-wash coats and a
  firings-since-wash counter against a per-item wash interval.
- Assignment to a shelf of a planned/ready load with physical
  gates: cracked furniture never fires; warped, glaze-dripped or
  wash-overdue furniture is refused for melting (glaze) schedules
  but may serve bisque; cone rating, board diameter, post height
  and dedicated-kiln mismatches are refused. Completing a firing
  counts against the wash interval and racks the furniture; a
  failed firing leaves the stack standing.
- Stack-height report per load against chamber height with
  missing-board/post and wash-due warnings, a wash-due list, and
  an inventory summary with replacement value.

## [0.17.0] - 2023-12-24

### Added

- Pyrometer readings per firing and zone (top/middle/bottom/door/
  flue) with plausibility rules: no reading beyond the kiln's rated
  cone, none implying a physically impossible rate of change from
  its neighbours, and none after the firing ends.
- Curve report replaying the schedule's ramp/hold segments to the
  prescribed temperature at each reading: per-zone peak, mean and
  worst deviation, fastest ramp, stall detection (cooling while the
  schedule climbs), and an on-schedule / running-hot / running-cold
  / uneven verdict.
- Witness cone packs per shelf with derived guide/target/guard
  cones, ordered bending states that must be physically consistent,
  per-shelf under/nearly/on/over verdicts, and a uniformity report
  naming the hottest and coldest shelves with a loading
  recommendation.

## [0.16.0] - 2023-12-24

### Added

- Studio digest over a date window aggregating every module: ware
  by lifecycle state and movement, firings and faults,
  retail/consignment revenue, commissions delivered and open,
  booking minutes and utilisation against studio hours, tiles
  assessed, exhibition entries and outstanding invoice balance —
  plus an attention list (overdue maintenance, safety compliance,
  low stock, expiring shelf rentals and passes).
- JSON export of all tables to a 0600 file with schema/package
  versions, attributed in the audit trail before the snapshot.
- Database backup through the SQLite online backup API, written
  0600 and integrity-checked, and restore verification that opens
  a candidate read-only and refuses missing, corrupt or
  newer-schema files before anyone restores over a working studio.

## [0.15.0] - 2023-12-24

### Added

- Exhibitions and markets as juried events distinct from
  consignment: dates, entry deadline, entry fee and capacity;
  makers enter only their own finished pieces before the deadline,
  and the jury accepts, rejects or waitlists them. Accepting into
  a full event waitlists instead of overfilling, and withdrawing
  an accepted piece promotes the earliest eligible waitlisted
  entry.
- Entry fees invoiced to the maker exactly once on acceptance
  (including waitlist promotion); a piece cannot be accepted into
  two overlapping events, entered while consigned, or sold or
  consigned while accepted or checked in.
- Check-in/out within the event dates, awards for work that was
  present, close/cancel guards, and an event report with entries
  by status, acceptance rate, capacity use and fees invoiced and
  collected.

## [0.14.0] - 2023-12-24

### Added

- Glaze test tiles tied to a glaze recipe and clay body (and
  optionally the piece and firing they relate to) with a
  made → bisque → glazed → fired → assessed/discarded lifecycle,
  coat count and application method, a target cone that must lie
  in the glaze/clay overlap, and firing atmosphere.
- Assessment only after firing: colour, surface, defects
  (crawling, pinholing, crazing and more) with severities that cap
  the rating, a food-safety verdict that cannot pass a
  non-food-safe glaze, and a passing rule (rating 7+, no major
  defect, food-safety pass where claimed).
- Reports comparing a glaze's tiles across clays and cones, the
  best passing tile, untested glazes, defect rates, and a glaze
  approval recommendation grounded in its tiles.

## [0.13.0] - 2023-12-24

### Added

- Consignment venues (gallery, market, shop, exhibition) with
  commission percentages; finished ware consigns to exactly one
  venue, sales snapshot commission and maker payout in exact cents,
  settlement invoices the commission to the maker exactly once, and
  unsold work returns or is recorded lost. Rotation and
  payouts-owed reports included.
- Retail sales over the studio counter with capped discounts, the
  studio's 10% cut and maker payout computed per sale, thirty-day
  refunds returning the piece to finished, and sales summaries by
  form and maker over a date window.

## [0.12.0] - 2023-12-24

### Added

- Maintenance tasks for kilns, resources, shelves and the studio:
  preventive, repair and inspection kinds, downtime tasks that take
  their target out of service on start and return it on completion
  or cancellation, recurring tasks spawning their next occurrence
  from the completion date, and overdue/upcoming plus spend reports.
- Safety checks (ventilation, dust control, respirator, chemical
  storage, fire extinguisher, eyewash) per area on per-kind
  intervals; a failed check opens a repair task due within a week,
  and the compliance report names overdue and never-done checks.

## [0.11.0] - 2023-12-24

### Added

- Reclaim clay batches: one clay body per batch, scrap contributions
  (failed greenware moves to reclaimed in the same transaction, mixed
  bodies refused), slaking/drying/wedging/ready lifecycle gated on
  measured moisture in exact tenths, dry-solids and water-to-remove
  maths, drying-day estimates, and a ready band around the target
  moisture.
- Drawing ready reclaim per member with remaining-weight checks,
  automatic used-up at zero, and money saved against buying the body
  fresh; blend checks for rescuing too-wet with too-dry batches,
  stale-stage and summary reports.

## [0.10.0] - 2023-12-24

### Added

- Materials stock as an append-only movement ledger (purchase,
  consume, waste, stocktake adjustment) that can never go negative,
  with weighted-average purchase cost, stock valuation, hazard
  classes (silica/toxic/corrosive) requiring a safety acknowledgement
  to consume, and discontinuation only at zero stock.
- Mixing a glaze batch consumes every recipe ingredient from stock
  atomically — missing materials, short stock or unacknowledged
  hazards refuse the whole batch — and reports its materials cost.
- Reorder report with suggested quantities and estimated cost, and
  a stock summary by kind.

## [0.9.0] - 2023-12-24

### Added

- Commissions for custom ware: maker, client, clay/glaze
  compatibility and food-safety checks at quote time, a half-quote
  deposit invoiced on acceptance, work gated on the deposit actually
  being paid, ware linked to the order (maker's own pieces, matching
  clay, never promised twice), readiness requiring the full quantity
  finished, balance invoiced then and delivery gated on its payment,
  and stage-dependent deposit refunds on cancellation.
- Overdue, pipeline and per-maker workload reports.

## [0.8.0] - 2023-12-24

### Added

- Member shelf rentals: storage shelves by size, location, piece
  capacity and monthly rate; rentals over half-open date ranges with
  overlap refusal, a per-member shelf limit, pro-rata daily fees
  snapshotted at booking, contiguous renewal, early ending with an
  unused-share refund figure, and once-only invoicing (cancelled
  rentals are never charged).
- Ware stored on rented shelves: only the owner's non-terminal
  pieces, only inside the rental period, up to shelf capacity, one
  shelf per piece; ending a rental is blocked while ware remains.
- Occupancy, expiring/overdue and per-member shelf reports.

## [0.7.0] - 2023-12-24

### Added

- Studio resources (wheels, benches, glaze booth, kiln room) with
  hourly rates and an active/maintenance/retired status machine;
  a resource in maintenance cannot be booked.
- Bookings inside studio hours with two-way conflict detection
  (resource double-booking and member double-booking), fees per
  started half hour invoiced exactly once, cancellation,
  completion and no-show handling, and a per-day availability
  report of free intervals.
- Open-studio passes: prepaid visit bundles with expiry, redemption
  that refuses expired/exhausted passes and inactive members,
  once-only invoicing, and an expiring-soon report.

## [0.6.0] - 2023-12-24

### Added

- Firing logs: start a ready load in its kiln (one firing per kiln,
  maintenance blocks), cooling, completion requiring the witness
  cone that bent with under/on/over-fired assessment against the
  schedule target, observed peak temperature, and automatic
  advancement of every piece in the load by schedule kind.
- Failed/aborted firings return the load to ready for re-firing
  while staying in the kiln's history; faults (overfire, bloating,
  crawling, dunting, ...) recorded per firing or per piece, with a
  ruined fault breaking the piece so it cannot be sold.
- Per-kiln firing statistics: outcomes, fault rate, ruined pieces,
  witness verdicts and service-due date.

## [0.5.0] - 2023-12-24

### Added

- Kiln loads: pack pieces onto shelves of a kiln for one schedule,
  with stage rules per schedule kind (drying ware for bisque, glazed
  ware for glaze), drying-time enforcement, clay/glaze cone
  compatibility against the load's target cone, shelf footprint
  packing to 85% of usable area, rim and layer-height limits, and
  one-open-load-per-piece protection.
- Packing report with per-shelf utilisation, member fee totals and
  circulation warnings; per-piece firing fees by volume and schedule
  kind, invoiced to each owner exactly once.

## [0.4.0] - 2023-12-24

### Added

- Kilns by fuel, capacity, max cone and shelf furniture, with an
  active/maintenance/retired status machine and service-due
  reporting from installation or last service.
- Firing schedules as ramp/hold segments with computed duration,
  peak-temperature validation against the target cone, kiln
  compatibility checks and electric energy/cost estimates.

## [0.3.0] - 2023-12-24

### Added

- Ware pieces with a full lifecycle (thrown, trimmed, drying,
  bisque-fired, glazed, glaze-fired, finished, sold, broken,
  reclaimed), leather-hard trimming window, thickness-based drying
  time before bisque, glaze compatibility and food-safety checks
  at glazing, and a per-piece event history.
- Drying report: bisque-ready dates and trimming-window warnings.

## [0.2.0] - 2023-12-24

### Added

- Glazes with draft/active/retired recipes: ingredients in exact
  tenths that must sum to 100.0% before activation, immutable once
  active, batch scaling by weight with exact gram totals.
- Compatibility checks: glaze against clay (common cone, overfire
  and porosity warnings, food-safety in practice) and layered
  glazes (common cone, food-safe top layer for food ware).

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
