"""Schema migrations v23-v44 (append-only; never edit shipped DDL)."""

from __future__ import annotations

MIGRATIONS_2: list[list[str]] = [
    # v23: booking waitlist and cancellation fees.
    [
        """
        CREATE TABLE waitlist_entries (
            id INTEGER PRIMARY KEY,
            member_id INTEGER NOT NULL REFERENCES members(id),
            resource_id INTEGER NOT NULL REFERENCES resources(id),
            on_date TEXT NOT NULL,
            start_min INTEGER NOT NULL CHECK (start_min BETWEEN 0 AND 1439),
            end_min INTEGER NOT NULL CHECK (end_min BETWEEN 1 AND 1440),
            status TEXT NOT NULL DEFAULT 'waiting'
                CHECK (status IN ('waiting', 'promoted', 'withdrawn',
                                  'expired')),
            purpose TEXT NOT NULL DEFAULT '',
            promoted_booking_id INTEGER REFERENCES bookings(id),
            joined_on TEXT NOT NULL,
            resolved_on TEXT,
            created_at TEXT NOT NULL,
            CHECK (end_min > start_min)
        )
        """,
        "ALTER TABLE bookings ADD COLUMN cancelled_on TEXT",
        "ALTER TABLE bookings ADD COLUMN cancellation_fee_cents"
        " INTEGER NOT NULL DEFAULT 0 CHECK (cancellation_fee_cents >= 0)",
        "ALTER TABLE bookings ADD COLUMN cancellation_note" " TEXT NOT NULL DEFAULT ''",
    ],
    # v24: supplier deliveries, material lots, stocktake sessions.
    [
        """
        CREATE TABLE supplier_deliveries (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            supplier TEXT NOT NULL,
            reference TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'received', 'rejected')),
            expected_on TEXT,
            received_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE material_lots (
            id INTEGER PRIMARY KEY,
            material_id INTEGER NOT NULL REFERENCES materials(id),
            lot_code TEXT NOT NULL,
            received_on TEXT NOT NULL,
            expires_on TEXT,
            grams_received INTEGER NOT NULL CHECK (grams_received > 0),
            unit_cost_cents_per_kg INTEGER NOT NULL DEFAULT 0
                CHECK (unit_cost_cents_per_kg >= 0),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'written_off')),
            writeoff_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (material_id, lot_code),
            CHECK (expires_on IS NULL OR expires_on > received_on)
        )
        """,
        """
        CREATE TABLE delivery_lines (
            id INTEGER PRIMARY KEY,
            delivery_id INTEGER NOT NULL
                REFERENCES supplier_deliveries(id),
            material_id INTEGER NOT NULL REFERENCES materials(id),
            lot_code TEXT NOT NULL,
            grams INTEGER NOT NULL CHECK (grams > 0),
            damaged_grams INTEGER NOT NULL DEFAULT 0
                CHECK (damaged_grams >= 0 AND damaged_grams <= grams),
            unit_cost_cents_per_kg INTEGER NOT NULL DEFAULT 0
                CHECK (unit_cost_cents_per_kg >= 0),
            expires_on TEXT,
            lot_id INTEGER REFERENCES material_lots(id),
            movement_id INTEGER REFERENCES material_movements(id),
            created_at TEXT NOT NULL,
            UNIQUE (delivery_id, material_id, lot_code)
        )
        """,
        "ALTER TABLE material_movements ADD COLUMN lot_id"
        " INTEGER REFERENCES material_lots(id)",
        """
        CREATE TABLE stocktake_sessions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'closed', 'cancelled')),
            started_on TEXT NOT NULL,
            closed_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE stocktake_lines (
            id INTEGER PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES stocktake_sessions(id),
            material_id INTEGER NOT NULL REFERENCES materials(id),
            expected_grams INTEGER NOT NULL CHECK (expected_grams >= 0),
            counted_grams INTEGER NOT NULL CHECK (counted_grams >= 0),
            reason TEXT NOT NULL DEFAULT '',
            counted_on TEXT NOT NULL,
            movement_id INTEGER REFERENCES material_movements(id),
            created_at TEXT NOT NULL,
            UNIQUE (session_id, material_id)
        )
        """,
    ],
    # v25: external firing service jobs and their events.
    [
        """
        CREATE TABLE external_firing_jobs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER REFERENCES members(id),
            customer_name TEXT NOT NULL DEFAULT '',
            contact TEXT NOT NULL DEFAULT '',
            firing_type TEXT NOT NULL DEFAULT 'bisque'
                CHECK (firing_type IN ('bisque', 'glaze', 'luster')),
            target_cone TEXT NOT NULL,
            target_cone_rank INTEGER NOT NULL,
            clay_name TEXT NOT NULL DEFAULT '',
            clay_cone_min TEXT,
            clay_cone_max TEXT,
            clay_cone_min_rank INTEGER,
            clay_cone_max_rank INTEGER,
            glaze_name TEXT NOT NULL DEFAULT '',
            glaze_food_safe INTEGER CHECK (glaze_food_safe IN (0, 1)),
            food_ware INTEGER NOT NULL DEFAULT 0
                CHECK (food_ware IN (0, 1)),
            dryness TEXT NOT NULL DEFAULT 'bone_dry'
                CHECK (dryness IN ('bone_dry', 'leather_hard', 'wet')),
            piece_count INTEGER NOT NULL
                CHECK (piece_count BETWEEN 1 AND 200),
            total_weight_grams INTEGER NOT NULL
                CHECK (total_weight_grams > 0),
            footprint_mm2 INTEGER NOT NULL CHECK (footprint_mm2 > 0),
            max_height_mm INTEGER NOT NULL CHECK (max_height_mm > 0),
            max_diameter_mm INTEGER NOT NULL CHECK (max_diameter_mm > 0),
            rush INTEGER NOT NULL DEFAULT 0 CHECK (rush IN (0, 1)),
            price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
            compensation_cents INTEGER NOT NULL DEFAULT 0
                CHECK (compensation_cents >= 0),
            damaged_pieces INTEGER NOT NULL DEFAULT 0
                CHECK (damaged_pieces >= 0),
            counter_paid_cents INTEGER NOT NULL DEFAULT 0
                CHECK (counter_paid_cents >= 0),
            status TEXT NOT NULL DEFAULT 'received'
                CHECK (status IN ('received', 'held', 'queued', 'loaded',
                                  'fired', 'ready', 'collected',
                                  'refused')),
            hold_reason TEXT NOT NULL DEFAULT '',
            load_id INTEGER REFERENCES loads(id),
            shelf_no INTEGER CHECK (shelf_no IS NULL OR shelf_no >= 1),
            kiln_id INTEGER REFERENCES kilns(id),
            firing_id INTEGER REFERENCES firings(id),
            received_on TEXT NOT NULL,
            queued_on TEXT,
            fired_on TEXT,
            ready_on TEXT,
            pickup_deadline_on TEXT,
            collected_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (member_id IS NOT NULL OR customer_name != ''),
            CHECK (damaged_pieces <= piece_count),
            CHECK (clay_cone_min_rank IS NULL
                   OR clay_cone_max_rank IS NULL
                   OR clay_cone_min_rank <= clay_cone_max_rank)
        )
        """,
        """
        CREATE TABLE external_firing_events (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES external_firing_jobs(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('intake', 'hold', 'release', 'queue',
                                'load', 'fired', 'ready', 'collect',
                                'refuse', 'damage', 'payment')),
            from_status TEXT NOT NULL DEFAULT '',
            to_status TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            amount_cents INTEGER NOT NULL DEFAULT 0,
            on_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v26: packing and shipping of sold/commission ware.
    [
        """
        CREATE TABLE shipments (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER NOT NULL REFERENCES members(id),
            commission_id INTEGER REFERENCES commissions(id),
            recipient TEXT NOT NULL,
            address TEXT NOT NULL DEFAULT '',
            city TEXT NOT NULL DEFAULT '',
            postcode TEXT NOT NULL DEFAULT '',
            country TEXT NOT NULL DEFAULT '',
            zone TEXT NOT NULL DEFAULT 'domestic'
                CHECK (zone IN ('domestic', 'regional', 'international')),
            carrier TEXT NOT NULL DEFAULT 'post'
                CHECK (carrier IN ('post', 'courier', 'freight', 'pickup')),
            service TEXT NOT NULL DEFAULT 'standard'
                CHECK (service IN ('standard', 'express', 'overnight')),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'packed', 'labelled',
                                  'dispatched', 'in_transit', 'delivered',
                                  'returned', 'damaged', 'cancelled')),
            parcel_weight_grams INTEGER NOT NULL DEFAULT 0
                CHECK (parcel_weight_grams >= 0),
            length_mm INTEGER NOT NULL DEFAULT 0 CHECK (length_mm >= 0),
            width_mm INTEGER NOT NULL DEFAULT 0 CHECK (width_mm >= 0),
            height_mm INTEGER NOT NULL DEFAULT 0 CHECK (height_mm >= 0),
            insured_value_cents INTEGER NOT NULL DEFAULT 0
                CHECK (insured_value_cents >= 0),
            postage_cents INTEGER NOT NULL DEFAULT 0
                CHECK (postage_cents >= 0),
            insurance_cents INTEGER NOT NULL DEFAULT 0
                CHECK (insurance_cents >= 0),
            packing_cents INTEGER NOT NULL DEFAULT 0
                CHECK (packing_cents >= 0),
            counter_paid_cents INTEGER NOT NULL DEFAULT 0
                CHECK (counter_paid_cents >= 0),
            tracking_code TEXT UNIQUE,
            expected_on TEXT,
            dispatched_on TEXT,
            delivered_on TEXT,
            signed_by TEXT NOT NULL DEFAULT '',
            returned_on TEXT,
            return_reason TEXT NOT NULL DEFAULT '',
            claim_status TEXT NOT NULL DEFAULT 'none'
                CHECK (claim_status IN ('none', 'filed', 'approved',
                                        'paid', 'denied')),
            claim_cents INTEGER NOT NULL DEFAULT 0
                CHECK (claim_cents >= 0),
            claim_note TEXT NOT NULL DEFAULT '',
            created_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE shipment_pieces (
            id INTEGER PRIMARY KEY,
            shipment_id INTEGER NOT NULL REFERENCES shipments(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            value_cents INTEGER NOT NULL CHECK (value_cents >= 0),
            fragility TEXT NOT NULL DEFAULT 'medium'
                CHECK (fragility IN ('low', 'medium', 'high')),
            restocked INTEGER NOT NULL DEFAULT 0
                CHECK (restocked IN (0, 1)),
            created_at TEXT NOT NULL,
            UNIQUE (shipment_id, piece_id)
        )
        """,
        """
        CREATE TABLE shipment_packing (
            id INTEGER PRIMARY KEY,
            shipment_id INTEGER NOT NULL REFERENCES shipments(id),
            material TEXT NOT NULL
                CHECK (material IN ('bubble_wrap', 'void_fill',
                                    'double_box', 'fragile_label',
                                    'corner_protectors',
                                    'moisture_barrier', 'divider')),
            checked_on TEXT,
            checked_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (shipment_id, material)
        )
        """,
        """
        CREATE TABLE shipment_events (
            id INTEGER PRIMARY KEY,
            shipment_id INTEGER NOT NULL REFERENCES shipments(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('created', 'packed', 'labelled',
                                'dispatched', 'tracking', 'delivered',
                                'returned', 'damaged', 'claim',
                                'restock', 'cancelled', 'payment')),
            from_status TEXT NOT NULL DEFAULT '',
            to_status TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            amount_cents INTEGER NOT NULL DEFAULT 0,
            on_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v27: ware repair and restoration jobs.
    [
        """
        CREATE TABLE repair_jobs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER REFERENCES members(id),
            customer_name TEXT NOT NULL DEFAULT '',
            contact TEXT NOT NULL DEFAULT '',
            piece_id INTEGER REFERENCES pieces(id),
            description TEXT NOT NULL,
            damage_type TEXT NOT NULL
                CHECK (damage_type IN ('chip', 'crack', 'break', 'shatter',
                                       'glaze_crawl', 'pinholing',
                                       'crazing', 'underfired')),
            severity TEXT NOT NULL DEFAULT 'minor'
                CHECK (severity IN ('minor', 'moderate', 'severe')),
            food_ware INTEGER NOT NULL DEFAULT 0
                CHECK (food_ware IN (0, 1)),
            clay_cone_max TEXT,
            clay_cone_max_rank INTEGER,
            method TEXT
                CHECK (method IN ('kintsugi', 'epoxy', 'refire', 'reglaze')),
            food_safe_after INTEGER CHECK (food_safe_after IN (0, 1)),
            food_waiver INTEGER NOT NULL DEFAULT 0
                CHECK (food_waiver IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'assessed'
                CHECK (status IN ('assessed', 'quoted', 'approved',
                                  'in_repair', 'curing', 'quality_check',
                                  'ready', 'collected', 'declined',
                                  'abandoned')),
            quote_cents INTEGER NOT NULL DEFAULT 0
                CHECK (quote_cents >= 0),
            deposit_cents INTEGER NOT NULL DEFAULT 0
                CHECK (deposit_cents >= 0),
            counter_paid_cents INTEGER NOT NULL DEFAULT 0
                CHECK (counter_paid_cents >= 0),
            rework_count INTEGER NOT NULL DEFAULT 0
                CHECK (rework_count >= 0),
            warranty_claims INTEGER NOT NULL DEFAULT 0
                CHECK (warranty_claims >= 0),
            in_warranty INTEGER NOT NULL DEFAULT 0
                CHECK (in_warranty IN (0, 1)),
            assessed_on TEXT NOT NULL,
            promised_on TEXT,
            cure_until_on TEXT,
            ready_on TEXT,
            collected_on TEXT,
            warranty_until_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (member_id IS NOT NULL OR customer_name != '')
        )
        """,
        """
        CREATE TABLE repair_materials (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES repair_jobs(id),
            material TEXT NOT NULL,
            grams INTEGER NOT NULL DEFAULT 0 CHECK (grams >= 0),
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            billable INTEGER NOT NULL DEFAULT 0 CHECK (billable IN (0, 1)),
            used_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE repair_events (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES repair_jobs(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('assessed', 'quoted', 'approved', 'started',
                                'curing', 'quality_check', 'qc_pass',
                                'qc_fail', 'ready', 'collected', 'declined',
                                'abandoned', 'material', 'payment',
                                'warranty_claim')),
            from_status TEXT NOT NULL DEFAULT '',
            to_status TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            amount_cents INTEGER NOT NULL DEFAULT 0,
            on_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v28: finished-ware quality inspections and flaws.
    [
        """
        CREATE TABLE quality_inspections (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            inspector TEXT NOT NULL DEFAULT '',
            inspected_on TEXT NOT NULL,
            grade TEXT NOT NULL
                CHECK (grade IN ('first', 'second', 'third', 'reject')),
            points INTEGER NOT NULL DEFAULT 0 CHECK (points >= 0),
            base_price_cents INTEGER NOT NULL DEFAULT 0
                CHECK (base_price_cents >= 0),
            adjusted_price_cents INTEGER NOT NULL DEFAULT 0
                CHECK (adjusted_price_cents >= 0),
            price_applied INTEGER NOT NULL DEFAULT 0
                CHECK (price_applied IN (0, 1)),
            food_safe_after INTEGER NOT NULL DEFAULT 1
                CHECK (food_safe_after IN (0, 1)),
            refireable INTEGER NOT NULL DEFAULT 0
                CHECK (refireable IN (0, 1)),
            disposition TEXT NOT NULL DEFAULT 'pending'
                CHECK (disposition IN ('pending', 'accepted', 'refire',
                                       'broken', 'superseded')),
            disposition_on TEXT,
            disposition_note TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE quality_flaws (
            id INTEGER PRIMARY KEY,
            inspection_id INTEGER NOT NULL
                REFERENCES quality_inspections(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('crazing', 'pinholing', 'crawling',
                                'blistering', 'glaze_run',
                                'colour_variation', 'kiln_mark',
                                'stilt_mark', 'warping', 's_crack',
                                'dunting', 'bloating', 'chip',
                                'underfired', 'overfired')),
            severity TEXT NOT NULL DEFAULT 'minor'
                CHECK (severity IN ('minor', 'moderate', 'major')),
            location TEXT NOT NULL DEFAULT 'outside'
                CHECK (location IN ('inside', 'outside', 'rim', 'foot',
                                    'base', 'handle', 'whole')),
            points INTEGER NOT NULL DEFAULT 0 CHECK (points >= 0),
            note TEXT NOT NULL DEFAULT ''
        )
        """,
    ],
    # v29: firing energy metering, meter readings, allocations.
    [
        """
        CREATE TABLE firing_energy (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            firing_id INTEGER NOT NULL UNIQUE REFERENCES firings(id),
            kiln_id INTEGER NOT NULL REFERENCES kilns(id),
            unit TEXT NOT NULL
                CHECK (unit IN ('kwh', 'cubic_metre', 'kg')),
            start_milliunits INTEGER NOT NULL
                CHECK (start_milliunits >= 0),
            end_milliunits INTEGER NOT NULL CHECK (end_milliunits >= 0),
            used_milliunits INTEGER NOT NULL CHECK (used_milliunits > 0),
            estimated_milliunits INTEGER
                CHECK (estimated_milliunits IS NULL
                       OR estimated_milliunits >= 0),
            variance_tenths INTEGER,
            verdict TEXT NOT NULL DEFAULT 'unestimated'
                CHECK (verdict IN ('within', 'over', 'under',
                                   'unestimated')),
            rate_cents_per_unit INTEGER NOT NULL DEFAULT 0
                CHECK (rate_cents_per_unit >= 0),
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            status TEXT NOT NULL DEFAULT 'recorded'
                CHECK (status IN ('recorded', 'allocated', 'invoiced')),
            recorded_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (end_milliunits > start_milliunits)
        )
        """,
        """
        CREATE TABLE meter_readings (
            id INTEGER PRIMARY KEY,
            kiln_id INTEGER NOT NULL REFERENCES kilns(id),
            unit TEXT NOT NULL
                CHECK (unit IN ('kwh', 'cubic_metre', 'kg')),
            kind TEXT NOT NULL
                CHECK (kind IN ('firing_start', 'firing_end',
                                'replacement', 'amendment')),
            reading_milliunits INTEGER NOT NULL
                CHECK (reading_milliunits >= 0),
            firing_id INTEGER REFERENCES firings(id),
            read_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE energy_allocations (
            id INTEGER PRIMARY KEY,
            firing_energy_id INTEGER NOT NULL
                REFERENCES firing_energy(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            basis_fee_cents INTEGER NOT NULL DEFAULT 0
                CHECK (basis_fee_cents >= 0),
            share_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (share_tenths >= 0),
            allocated_cents INTEGER NOT NULL DEFAULT 0
                CHECK (allocated_cents >= 0),
            invoice_id INTEGER REFERENCES invoices(id),
            created_at TEXT NOT NULL,
            UNIQUE (firing_energy_id, piece_id)
        )
        """,
    ],
    # v30: matched ware sets with target composition.
    [
        """
        CREATE TABLE ware_sets (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'building'
                CHECK (status IN ('building', 'complete', 'sold',
                                  'broken_up')),
            bundle_discount_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (bundle_discount_tenths BETWEEN 0 AND 300),
            allow_mixed INTEGER NOT NULL DEFAULT 0
                CHECK (allow_mixed IN (0, 1)),
            created_on TEXT NOT NULL,
            sold_on TEXT,
            buyer TEXT NOT NULL DEFAULT '',
            sold_price_cents INTEGER
                CHECK (sold_price_cents IS NULL OR sold_price_cents >= 0),
            closed_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE ware_set_targets (
            id INTEGER PRIMARY KEY,
            set_id INTEGER NOT NULL REFERENCES ware_sets(id),
            form TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 100),
            UNIQUE (set_id, form)
        )
        """,
        """
        CREATE TABLE ware_set_items (
            id INTEGER PRIMARY KEY,
            set_id INTEGER NOT NULL REFERENCES ware_sets(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            status TEXT NOT NULL DEFAULT 'in_set'
                CHECK (status IN ('in_set', 'removed', 'sold')),
            allocated_price_cents INTEGER
                CHECK (allocated_price_cents IS NULL
                       OR allocated_price_cents >= 0),
            added_on TEXT NOT NULL,
            removed_on TEXT,
            remove_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (set_id, piece_id)
        )
        """,
    ],
    # v31: tool lending library.
    [
        """
        CREATE TABLE studio_tools (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'other'
                CHECK (kind IN ('banding_wheel', 'bat', 'rib', 'calipers',
                                'extruder_die', 'trimming_tool',
                                'glaze_tool', 'kiln_tool', 'other')),
            condition TEXT NOT NULL DEFAULT 'good'
                CHECK (condition IN ('good', 'fair', 'poor', 'damaged')),
            status TEXT NOT NULL DEFAULT 'available'
                CHECK (status IN ('available', 'on_loan', 'maintenance',
                                  'lost', 'retired')),
            replacement_cents INTEGER NOT NULL DEFAULT 0
                CHECK (replacement_cents >= 0),
            loan_days INTEGER NOT NULL DEFAULT 7
                CHECK (loan_days BETWEEN 1 AND 90),
            daily_fine_cents INTEGER NOT NULL DEFAULT 0
                CHECK (daily_fine_cents >= 0),
            acquired_on TEXT NOT NULL,
            last_serviced_on TEXT,
            service_interval_days INTEGER NOT NULL DEFAULT 0
                CHECK (service_interval_days >= 0),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE tool_loans (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            tool_id INTEGER NOT NULL REFERENCES studio_tools(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'out'
                CHECK (status IN ('out', 'returned', 'lost')),
            checked_out_on TEXT NOT NULL,
            due_on TEXT NOT NULL,
            returned_on TEXT,
            condition_out TEXT NOT NULL
                CHECK (condition_out IN ('good', 'fair', 'poor', 'damaged')),
            condition_in TEXT
                CHECK (condition_in IN ('good', 'fair', 'poor', 'damaged')),
            renewals INTEGER NOT NULL DEFAULT 0 CHECK (renewals >= 0),
            overdue_days INTEGER NOT NULL DEFAULT 0
                CHECK (overdue_days >= 0),
            fine_cents INTEGER NOT NULL DEFAULT 0 CHECK (fine_cents >= 0),
            damage_cents INTEGER NOT NULL DEFAULT 0
                CHECK (damage_cents >= 0),
            charge_cents INTEGER NOT NULL DEFAULT 0
                CHECK (charge_cents >= 0),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        "CREATE UNIQUE INDEX tool_loans_live_tool"
        " ON tool_loans (tool_id) WHERE status = 'out'",
    ],
    # v32: wholesale accounts, orders, invoices and returns.
    [
        """
        CREATE TABLE wholesale_accounts (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'retailer'
                CHECK (kind IN ('cafe', 'restaurant', 'retailer',
                                'gallery', 'hotel', 'other')),
            contact TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'on_hold', 'closed')),
            base_discount_tenths INTEGER NOT NULL DEFAULT 200
                CHECK (base_discount_tenths BETWEEN 0 AND 600),
            credit_limit_cents INTEGER NOT NULL DEFAULT 0
                CHECK (credit_limit_cents >= 0),
            terms_days INTEGER NOT NULL DEFAULT 30
                CHECK (terms_days BETWEEN 0 AND 90),
            min_pieces INTEGER NOT NULL DEFAULT 12
                CHECK (min_pieces >= 1),
            min_order_cents INTEGER NOT NULL DEFAULT 0
                CHECK (min_order_cents >= 0),
            opened_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE wholesale_orders (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            account_id INTEGER NOT NULL REFERENCES wholesale_accounts(id),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'confirmed', 'fulfilled',
                                  'partially_returned', 'returned',
                                  'cancelled')),
            placed_on TEXT NOT NULL,
            required_on TEXT,
            confirmed_on TEXT,
            fulfilled_on TEXT,
            discount_tenths INTEGER
                CHECK (discount_tenths IS NULL
                       OR discount_tenths BETWEEN 0 AND 600),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE wholesale_order_items (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES wholesale_orders(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            status TEXT NOT NULL DEFAULT 'selected'
                CHECK (status IN ('selected', 'reserved', 'fulfilled',
                                  'returned', 'removed', 'cancelled')),
            list_cents INTEGER NOT NULL CHECK (list_cents > 0),
            net_cents INTEGER
                CHECK (net_cents IS NULL OR net_cents >= 0),
            return_condition TEXT
                CHECK (return_condition IN ('saleable', 'damaged')),
            credit_cents INTEGER NOT NULL DEFAULT 0
                CHECK (credit_cents >= 0),
            returned_on TEXT,
            return_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (order_id, piece_id)
        )
        """,
        """
        CREATE TABLE wholesale_invoices (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            account_id INTEGER NOT NULL REFERENCES wholesale_accounts(id),
            order_id INTEGER NOT NULL UNIQUE REFERENCES wholesale_orders(id),
            status TEXT NOT NULL DEFAULT 'issued'
                CHECK (status IN ('issued', 'part_paid', 'paid', 'void')),
            total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
            credit_cents INTEGER NOT NULL DEFAULT 0
                CHECK (credit_cents >= 0),
            issued_on TEXT NOT NULL,
            due_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE wholesale_payments (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES wholesale_invoices(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            method TEXT NOT NULL DEFAULT 'transfer'
                CHECK (method IN ('cash', 'card', 'transfer')),
            paid_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v33: glaze waste drums, inspections and disposal manifests.
    [
        """
        CREATE TABLE waste_drums (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            hazard_class TEXT NOT NULL
                CHECK (hazard_class IN ('lead_glaze', 'cadmium_glaze',
                                        'toxic_glaze', 'corrosive',
                                        'silica_slurry',
                                        'contaminated_clay', 'general')),
            status TEXT NOT NULL DEFAULT 'filling'
                CHECK (status IN ('filling', 'sealed', 'quarantined',
                                  'collected', 'disposed')),
            status_before_quarantine TEXT
                CHECK (status_before_quarantine IN ('filling', 'sealed')),
            capacity_tenths INTEGER NOT NULL CHECK (capacity_tenths > 0),
            location TEXT NOT NULL DEFAULT 'chemical_store'
                CHECK (location IN ('kiln_room', 'glaze_room', 'studio',
                                    'chemical_store')),
            opened_on TEXT NOT NULL,
            first_added_on TEXT,
            sealed_on TEXT,
            last_inspected_on TEXT,
            inspection_interval_days INTEGER NOT NULL DEFAULT 30
                CHECK (inspection_interval_days >= 0),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE waste_additions (
            id INTEGER PRIMARY KEY,
            drum_id INTEGER NOT NULL REFERENCES waste_drums(id),
            chemical_id INTEGER REFERENCES chemical_register(id),
            glaze_id INTEGER REFERENCES glazes(id),
            member_id INTEGER REFERENCES members(id),
            description TEXT NOT NULL DEFAULT '',
            volume_tenths INTEGER NOT NULL CHECK (volume_tenths > 0),
            added_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE waste_inspections (
            id INTEGER PRIMARY KEY,
            drum_id INTEGER NOT NULL REFERENCES waste_drums(id),
            result TEXT NOT NULL CHECK (result IN ('pass', 'fail')),
            inspected_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE waste_manifests (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            hauler TEXT NOT NULL,
            licence TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'scheduled', 'collected',
                                  'disposed', 'cancelled')),
            scheduled_on TEXT NOT NULL,
            collected_on TEXT,
            disposed_on TEXT,
            certificate TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE waste_manifest_drums (
            id INTEGER PRIMARY KEY,
            manifest_id INTEGER NOT NULL REFERENCES waste_manifests(id),
            drum_id INTEGER NOT NULL REFERENCES waste_drums(id),
            allocated_cents INTEGER
                CHECK (allocated_cents IS NULL OR allocated_cents >= 0),
            created_at TEXT NOT NULL,
            UNIQUE (manifest_id, drum_id)
        )
        """,
    ],
    # v34: classes and workshops.
    [
        """
        CREATE TABLE courses (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            level TEXT NOT NULL DEFAULT 'beginner'
                CHECK (level IN ('beginner', 'intermediate', 'advanced')),
            instructor_id INTEGER NOT NULL REFERENCES members(id),
            capacity INTEGER NOT NULL CHECK (capacity BETWEEN 1 AND 100),
            price_cents INTEGER NOT NULL DEFAULT 0 CHECK (price_cents >= 0),
            sessions_count INTEGER NOT NULL
                CHECK (sessions_count BETWEEN 1 AND 52),
            clay_included INTEGER NOT NULL DEFAULT 0
                CHECK (clay_included IN (0, 1)),
            glaze_included INTEGER NOT NULL DEFAULT 0
                CHECK (glaze_included IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'completed', 'cancelled')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE course_sessions (
            id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL REFERENCES courses(id),
            session_no INTEGER NOT NULL CHECK (session_no > 0),
            session_date TEXT NOT NULL,
            start_min INTEGER NOT NULL CHECK (start_min BETWEEN 0 AND 1439),
            end_min INTEGER NOT NULL CHECK (end_min BETWEEN 1 AND 1440),
            room TEXT NOT NULL DEFAULT 'studio',
            status TEXT NOT NULL DEFAULT 'scheduled'
                CHECK (status IN ('scheduled', 'held', 'cancelled')),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (start_min < end_min),
            UNIQUE (course_id, session_no)
        )
        """,
        """
        CREATE TABLE course_enrollments (
            id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL REFERENCES courses(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'enrolled'
                CHECK (status IN ('enrolled', 'waitlisted', 'cancelled',
                                  'completed', 'incomplete')),
            enrolled_on TEXT NOT NULL,
            waiver_note TEXT NOT NULL DEFAULT '',
            cancelled_on TEXT,
            refund_cents INTEGER NOT NULL DEFAULT 0
                CHECK (refund_cents >= 0),
            cancel_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        "CREATE UNIQUE INDEX course_enrollments_live"
        " ON course_enrollments (course_id, member_id)"
        " WHERE status IN ('enrolled', 'waitlisted')",
        """
        CREATE TABLE course_attendance (
            id INTEGER PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES course_sessions(id),
            enrollment_id INTEGER NOT NULL
                REFERENCES course_enrollments(id),
            mark TEXT NOT NULL
                CHECK (mark IN ('present', 'late', 'absent')),
            marked_on TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (session_id, enrollment_id)
        )
        """,
    ],
    # v35: slip casting and plaster molds.
    [
        """
        CREATE TABLE plaster_molds (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            form TEXT NOT NULL DEFAULT 'mug'
                CHECK (form IN ('mug', 'bowl', 'plate', 'vase', 'teapot',
                                'tile', 'sculpture', 'other')),
            parts INTEGER NOT NULL DEFAULT 2 CHECK (parts BETWEEN 1 AND 8),
            plaster_type TEXT NOT NULL DEFAULT 'pottery'
                CHECK (plaster_type IN ('pottery', 'hydrocal', 'ultracal',
                                        'dental')),
            max_pours_before_recondition INTEGER NOT NULL DEFAULT 20
                CHECK (max_pours_before_recondition BETWEEN 1 AND 500),
            lifetime_pours INTEGER NOT NULL DEFAULT 100
                CHECK (lifetime_pours BETWEEN 1 AND 5000),
            rest_hours INTEGER NOT NULL DEFAULT 12
                CHECK (rest_hours BETWEEN 0 AND 168),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'drying', 'damaged',
                                  'retired')),
            total_pours INTEGER NOT NULL DEFAULT 0
                CHECK (total_pours >= 0),
            pours_since_recondition INTEGER NOT NULL DEFAULT 0
                CHECK (pours_since_recondition >= 0),
            reconditions INTEGER NOT NULL DEFAULT 0
                CHECK (reconditions >= 0),
            last_poured_at TEXT,
            rest_until TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE slip_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            gravity_hundredths INTEGER NOT NULL
                CHECK (gravity_hundredths BETWEEN 100 AND 220),
            viscosity_seconds INTEGER NOT NULL DEFAULT 30
                CHECK (viscosity_seconds BETWEEN 1 AND 600),
            deflocculant_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (deflocculant_tenths BETWEEN 0 AND 50),
            volume_tenths INTEGER NOT NULL CHECK (volume_tenths >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'settled', 'contaminated',
                                  'exhausted')),
            mixed_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE casting_pours (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            mold_id INTEGER NOT NULL REFERENCES plaster_molds(id),
            slip_id INTEGER NOT NULL REFERENCES slip_batches(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            piece_id INTEGER REFERENCES pieces(id),
            status TEXT NOT NULL DEFAULT 'poured'
                CHECK (status IN ('poured', 'drained', 'demolded',
                                  'scrapped')),
            dwell_minutes INTEGER NOT NULL
                CHECK (dwell_minutes BETWEEN 5 AND 90),
            wall_tenths_mm INTEGER NOT NULL CHECK (wall_tenths_mm > 0),
            slip_used_tenths INTEGER NOT NULL
                CHECK (slip_used_tenths >= 0),
            poured_at TEXT NOT NULL,
            drained_at TEXT,
            demolded_at TEXT,
            late_demold INTEGER NOT NULL DEFAULT 0
                CHECK (late_demold IN (0, 1)),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE casting_defects (
            id INTEGER PRIMARY KEY,
            pour_id INTEGER NOT NULL REFERENCES casting_pours(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('pinholes', 'tearing', 'warping',
                                'seam_lines', 'air_bubbles', 'cracking')),
            severity TEXT NOT NULL DEFAULT 'minor'
                CHECK (severity IN ('minor', 'major')),
            note TEXT NOT NULL DEFAULT '',
            recorded_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v36: layaway and installment plans.
    [
        """
        CREATE TABLE layaway_plans (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'completed', 'defaulted',
                                  'cancelled')),
            price_cents INTEGER NOT NULL CHECK (price_cents > 0),
            deposit_cents INTEGER NOT NULL CHECK (deposit_cents > 0),
            term_months INTEGER NOT NULL CHECK (term_months BETWEEN 2 AND 12),
            grace_days INTEGER NOT NULL DEFAULT 7
                CHECK (grace_days BETWEEN 0 AND 60),
            late_fee_tenths INTEGER NOT NULL DEFAULT 50
                CHECK (late_fee_tenths BETWEEN 0 AND 250),
            late_fee_cap_cents INTEGER NOT NULL DEFAULT 2500
                CHECK (late_fee_cap_cents >= 0),
            default_after_days INTEGER NOT NULL DEFAULT 30
                CHECK (default_after_days BETWEEN 1 AND 180),
            started_on TEXT NOT NULL,
            completed_on TEXT,
            closed_on TEXT,
            forfeited_cents INTEGER NOT NULL DEFAULT 0
                CHECK (forfeited_cents >= 0),
            refund_cents INTEGER NOT NULL DEFAULT 0
                CHECK (refund_cents >= 0),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (deposit_cents < price_cents)
        )
        """,
        "CREATE UNIQUE INDEX layaway_plans_live_piece"
        " ON layaway_plans (piece_id) WHERE status = 'active'",
        """
        CREATE TABLE layaway_installments (
            id INTEGER PRIMARY KEY,
            plan_id INTEGER NOT NULL REFERENCES layaway_plans(id),
            seq INTEGER NOT NULL CHECK (seq > 0),
            due_on TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
            paid_cents INTEGER NOT NULL DEFAULT 0
                CHECK (paid_cents >= 0),
            late_fee_cents INTEGER NOT NULL DEFAULT 0
                CHECK (late_fee_cents >= 0),
            late_fee_paid_cents INTEGER NOT NULL DEFAULT 0
                CHECK (late_fee_paid_cents >= 0),
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'partial', 'paid')),
            paid_on TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (plan_id, seq)
        )
        """,
        """
        CREATE TABLE layaway_payments (
            id INTEGER PRIMARY KEY,
            plan_id INTEGER NOT NULL REFERENCES layaway_plans(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            method TEXT NOT NULL DEFAULT 'card',
            paid_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v37: studio residency program.
    [
        """
        CREATE TABLE residencies (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'paused', 'completed',
                                  'ended')),
            monthly_fee_cents INTEGER NOT NULL
                CHECK (monthly_fee_cents > 0),
            deposit_cents INTEGER NOT NULL CHECK (deposit_cents > 0),
            deposit_refund_cents INTEGER NOT NULL DEFAULT 0
                CHECK (deposit_refund_cents >= 0),
            fee_refund_cents INTEGER NOT NULL DEFAULT 0
                CHECK (fee_refund_cents >= 0),
            shelf_units INTEGER NOT NULL DEFAULT 2
                CHECK (shelf_units BETWEEN 0 AND 50),
            wheel_minutes INTEGER NOT NULL DEFAULT 1200
                CHECK (wheel_minutes BETWEEN 0 AND 10080),
            firing_credit_cents INTEGER NOT NULL DEFAULT 5000
                CHECK (firing_credit_cents >= 0),
            shelf_overage_cents INTEGER NOT NULL DEFAULT 1500
                CHECK (shelf_overage_cents >= 0),
            wheel_overage_cents INTEGER NOT NULL DEFAULT 800
                CHECK (wheel_overage_cents >= 0),
            term_months INTEGER NOT NULL
                CHECK (term_months BETWEEN 1 AND 48),
            started_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            paused_on TEXT,
            closed_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (deposit_cents >= monthly_fee_cents),
            CHECK (ends_on >= started_on)
        )
        """,
        "CREATE UNIQUE INDEX residencies_live_member"
        " ON residencies (member_id)"
        " WHERE status IN ('active', 'paused')",
        """
        CREATE TABLE residency_periods (
            id INTEGER PRIMARY KEY,
            residency_id INTEGER NOT NULL REFERENCES residencies(id),
            seq INTEGER NOT NULL CHECK (seq > 0),
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'closed')),
            fee_cents INTEGER NOT NULL CHECK (fee_cents >= 0),
            shelf_units_used INTEGER NOT NULL DEFAULT 0
                CHECK (shelf_units_used >= 0),
            wheel_minutes_used INTEGER NOT NULL DEFAULT 0
                CHECK (wheel_minutes_used >= 0),
            firing_cents_used INTEGER NOT NULL DEFAULT 0
                CHECK (firing_cents_used >= 0),
            overage_cents INTEGER NOT NULL DEFAULT 0
                CHECK (overage_cents >= 0),
            closed_on TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (residency_id, seq),
            CHECK (period_end >= period_start)
        )
        """,
        """
        CREATE TABLE residency_damage (
            id INTEGER PRIMARY KEY,
            residency_id INTEGER NOT NULL REFERENCES residencies(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            note TEXT NOT NULL,
            recorded_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v38: clay lab tests and batch acceptance.
    [
        """
        CREATE TABLE clay_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            supplier_lot TEXT NOT NULL DEFAULT '',
            quantity_kg_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (quantity_kg_tenths >= 0),
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'quarantined', 'accepted',
                                  'rejected')),
            received_on TEXT NOT NULL,
            decided_on TEXT,
            decision_note TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE lab_tests (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            batch_id INTEGER NOT NULL REFERENCES clay_batches(id),
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            tester_id INTEGER NOT NULL REFERENCES members(id),
            cone TEXT NOT NULL,
            cone_rank INTEGER NOT NULL,
            wet_tenths_mm INTEGER NOT NULL CHECK (wet_tenths_mm > 0),
            dry_tenths_mm INTEGER NOT NULL CHECK (dry_tenths_mm > 0),
            fired_tenths_mm INTEGER NOT NULL CHECK (fired_tenths_mm > 0),
            dry_weight_tenths_g INTEGER NOT NULL
                CHECK (dry_weight_tenths_g > 0),
            saturated_weight_tenths_g INTEGER NOT NULL
                CHECK (saturated_weight_tenths_g >= dry_weight_tenths_g),
            drying_shrinkage_tenths INTEGER NOT NULL
                CHECK (drying_shrinkage_tenths >= 0),
            firing_shrinkage_tenths INTEGER NOT NULL
                CHECK (firing_shrinkage_tenths >= 0),
            total_shrinkage_tenths INTEGER NOT NULL
                CHECK (total_shrinkage_tenths >= 0),
            absorption_tenths INTEGER NOT NULL
                CHECK (absorption_tenths >= 0),
            shrinkage_tolerance_tenths INTEGER NOT NULL DEFAULT 10
                CHECK (shrinkage_tolerance_tenths BETWEEN 0 AND 100),
            absorption_tolerance_tenths INTEGER NOT NULL DEFAULT 5
                CHECK (absorption_tolerance_tenths BETWEEN 0 AND 100),
            verdict TEXT NOT NULL CHECK (verdict IN ('pass', 'fail')),
            reasons TEXT NOT NULL DEFAULT '',
            tested_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (wet_tenths_mm >= dry_tenths_mm),
            CHECK (dry_tenths_mm >= fired_tenths_mm)
        )
        """,
        "ALTER TABLE pieces ADD COLUMN clay_batch_id INTEGER"
        " REFERENCES clay_batches(id)",
    ],
    # v39: prepaid firing credit packs.
    [
        """
        CREATE TABLE credit_packs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'exhausted', 'expired',
                                  'refunded')),
            face_cents INTEGER NOT NULL CHECK (face_cents > 0),
            price_cents INTEGER NOT NULL CHECK (price_cents > 0),
            purchased_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (price_cents <= face_cents),
            CHECK (expires_on > purchased_on)
        )
        """,
        """
        CREATE TABLE credit_ledger (
            id INTEGER PRIMARY KEY,
            pack_id INTEGER NOT NULL REFERENCES credit_packs(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('purchase', 'redeem', 'expire', 'refund')),
            amount_cents INTEGER NOT NULL CHECK (amount_cents != 0),
            invoice_id INTEGER REFERENCES invoices(id),
            note TEXT NOT NULL DEFAULT '',
            recorded_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        # Payments gain the firing_credit method (table rebuild).
        """
        CREATE TABLE payments_new (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            method TEXT NOT NULL DEFAULT 'cash'
                CHECK (method IN ('cash', 'card', 'transfer', 'gift_card',
                                  'firing_credit')),
            paid_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        "INSERT INTO payments_new SELECT * FROM payments",
        "DROP TABLE payments",
        "ALTER TABLE payments_new RENAME TO payments",
    ],
    # v40: kiln operator certifications.
    [
        """
        CREATE TABLE operator_certs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER NOT NULL REFERENCES members(id),
            fuel TEXT NOT NULL CHECK (fuel IN ('electric', 'gas', 'wood')),
            level TEXT NOT NULL DEFAULT 'operator'
                CHECK (level IN ('trainee', 'operator', 'instructor')),
            max_cone TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'suspended', 'revoked',
                                  'expired')),
            assessor TEXT NOT NULL,
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (expires_on > issued_on)
        )
        """,
        """
        CREATE TABLE cert_events (
            id INTEGER PRIMARY KEY,
            cert_id INTEGER NOT NULL REFERENCES operator_certs(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('issued', 'renewed', 'suspended',
                                'reinstated', 'revoked', 'expired',
                                'assessed')),
            note TEXT NOT NULL DEFAULT '',
            recorded_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE cert_practice (
            id INTEGER PRIMARY KEY,
            cert_id INTEGER NOT NULL REFERENCES operator_certs(id),
            firing_id INTEGER REFERENCES firings(id),
            hours_tenths INTEGER NOT NULL CHECK (hours_tenths > 0),
            supervisor_code TEXT NOT NULL DEFAULT '',
            recorded_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v41: firing damage claims.
    [
        """
        CREATE TABLE damage_claims (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            firing_id INTEGER REFERENCES firings(id),
            fault_id INTEGER REFERENCES firing_faults(id),
            cause TEXT NOT NULL DEFAULT 'unknown'
                CHECK (cause IN ('studio_fault', 'kiln_fault',
                                 'glaze_fault', 'member_fault',
                                 'unknown')),
            status TEXT NOT NULL DEFAULT 'filed'
                CHECK (status IN ('filed', 'under_review', 'approved',
                                  'denied', 'settled', 'withdrawn')),
            declared_cents INTEGER NOT NULL CHECK (declared_cents > 0),
            assessed_cents INTEGER CHECK (assessed_cents IS NULL
                                          OR assessed_cents > 0),
            deductible_tenths INTEGER
                CHECK (deductible_tenths IS NULL
                       OR deductible_tenths BETWEEN 0 AND 250),
            payout_cents INTEGER CHECK (payout_cents IS NULL
                                        OR payout_cents >= 0),
            description TEXT NOT NULL,
            decision_note TEXT NOT NULL DEFAULT '',
            settlement TEXT CHECK (settlement IS NULL
                                   OR settlement IN ('credit', 'cash')),
            credit_card_code TEXT NOT NULL DEFAULT '',
            filed_on TEXT NOT NULL,
            decided_on TEXT,
            settled_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE claim_events (
            id INTEGER PRIMARY KEY,
            claim_id INTEGER NOT NULL REFERENCES damage_claims(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('filed', 'under_review', 'approved',
                                'denied', 'settled', 'withdrawn')),
            note TEXT NOT NULL DEFAULT '',
            recorded_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v42: studio access fobs and door log.
    [
        """
        CREATE TABLE access_fobs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'suspended', 'lost',
                                  'returned')),
            deposit_cents INTEGER NOT NULL DEFAULT 0
                CHECK (deposit_cents >= 0),
            deposit_refunded INTEGER
                CHECK (deposit_refunded IS NULL
                       OR deposit_refunded IN (0, 1)),
            status_reason TEXT NOT NULL DEFAULT '',
            status_on TEXT,
            issued_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE fob_zones (
            id INTEGER PRIMARY KEY,
            fob_id INTEGER NOT NULL REFERENCES access_fobs(id),
            zone TEXT NOT NULL
                CHECK (zone IN ('studio', 'glaze_room', 'kiln_room',
                                'chemical_store')),
            UNIQUE (fob_id, zone)
        )
        """,
        """
        CREATE TABLE access_events (
            id INTEGER PRIMARY KEY,
            fob_id INTEGER NOT NULL REFERENCES access_fobs(id),
            zone TEXT NOT NULL
                CHECK (zone IN ('studio', 'glaze_room', 'kiln_room',
                                'chemical_store')),
            direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
            allowed INTEGER NOT NULL CHECK (allowed IN (0, 1)),
            reason TEXT NOT NULL DEFAULT '',
            recorded_on TEXT NOT NULL,
            recorded_minutes INTEGER NOT NULL
                CHECK (recorded_minutes BETWEEN 0 AND 1439),
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v43: retail returns, exchanges and ware warranty claims.
    [
        """
        CREATE TABLE ware_returns (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            sale_id INTEGER NOT NULL REFERENCES retail_sales(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('refund', 'exchange', 'warranty')),
            reason TEXT NOT NULL
                CHECK (reason IN ('changed_mind', 'wrong_size', 'gift',
                                  'duplicate', 'defect', 'crazing',
                                  'dunting', 'glaze_peeling',
                                  'other_defect')),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'settled', 'rejected',
                                  'withdrawn')),
            condition TEXT NOT NULL DEFAULT ''
                CHECK (condition IN ('', 'resalable', 'seconds',
                                     'damaged')),
            assessment_note TEXT NOT NULL DEFAULT '',
            restocking_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (restocking_tenths BETWEEN 0 AND 500),
            buyer_member_id INTEGER REFERENCES members(id),
            opened_on TEXT NOT NULL,
            settled_on TEXT,
            refund_method TEXT NOT NULL DEFAULT ''
                CHECK (refund_method IN ('', 'original', 'gift_card',
                                         'studio_credit')),
            refund_cents INTEGER NOT NULL DEFAULT 0
                CHECK (refund_cents >= 0),
            fee_cents INTEGER NOT NULL DEFAULT 0 CHECK (fee_cents >= 0),
            difference_cents INTEGER NOT NULL DEFAULT 0,
            credit_cents INTEGER NOT NULL DEFAULT 0
                CHECK (credit_cents >= 0),
            invoice_id INTEGER REFERENCES invoices(id),
            gift_card_id INTEGER REFERENCES gift_cards(id),
            exchange_piece_id INTEGER REFERENCES pieces(id),
            exchange_sale_id INTEGER REFERENCES retail_sales(id),
            warranty_outcome TEXT NOT NULL DEFAULT ''
                CHECK (warranty_outcome IN ('', 'repair', 'replace',
                                            'refund')),
            repair_cost_cents INTEGER NOT NULL DEFAULT 0
                CHECK (repair_cost_cents >= 0),
            decision_reason TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v44: apprenticeship and mentorship program.
    [
        """
        CREATE TABLE mentorships (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            mentor_id INTEGER NOT NULL REFERENCES members(id),
            apprentice_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'completed', 'exited')),
            monthly_fee_cents INTEGER NOT NULL DEFAULT 0
                CHECK (monthly_fee_cents >= 0),
            planned_months INTEGER NOT NULL
                CHECK (planned_months BETWEEN 1 AND 36),
            capacity INTEGER NOT NULL DEFAULT 3
                CHECK (capacity BETWEEN 1 AND 10),
            stipend_tenths INTEGER NOT NULL DEFAULT 500
                CHECK (stipend_tenths BETWEEN 0 AND 1000),
            min_hours INTEGER NOT NULL CHECK (min_hours >= 0),
            stipend_paid_cents INTEGER NOT NULL DEFAULT 0
                CHECK (stipend_paid_cents >= 0),
            refund_cents INTEGER NOT NULL DEFAULT 0
                CHECK (refund_cents >= 0),
            started_on TEXT NOT NULL,
            planned_end_on TEXT NOT NULL,
            ended_on TEXT,
            end_note TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (mentor_id != apprentice_id)
        )
        """,
        """
        CREATE TABLE mentorship_milestones (
            id INTEGER PRIMARY KEY,
            mentorship_id INTEGER NOT NULL REFERENCES mentorships(id),
            name TEXT NOT NULL,
            core INTEGER NOT NULL CHECK (core IN (0, 1)),
            signed_on TEXT,
            signed_by TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (mentorship_id, name)
        )
        """,
        """
        CREATE TABLE mentorship_periods (
            id INTEGER PRIMARY KEY,
            mentorship_id INTEGER NOT NULL REFERENCES mentorships(id),
            seq INTEGER NOT NULL CHECK (seq >= 1),
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            fee_cents INTEGER NOT NULL CHECK (fee_cents >= 0),
            stipend_cents INTEGER NOT NULL CHECK (stipend_cents >= 0),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'closed')),
            closed_on TEXT,
            invoice_id INTEGER REFERENCES invoices(id),
            created_at TEXT NOT NULL,
            UNIQUE (mentorship_id, seq)
        )
        """,
        """
        CREATE TABLE mentorship_hours (
            id INTEGER PRIMARY KEY,
            mentorship_id INTEGER NOT NULL REFERENCES mentorships(id),
            logged_on TEXT NOT NULL,
            minutes INTEGER NOT NULL CHECK (minutes BETWEEN 15 AND 480),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE mentorship_reviews (
            id INTEGER PRIMARY KEY,
            mentorship_id INTEGER NOT NULL REFERENCES mentorships(id),
            reviewed_on TEXT NOT NULL,
            note TEXT NOT NULL,
            core_signed INTEGER NOT NULL DEFAULT 0,
            hours_minutes INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """,
    ],
]
