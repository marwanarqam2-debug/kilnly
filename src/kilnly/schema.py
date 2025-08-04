"""Append-only schema migrations.

MIGRATIONS[i] upgrades a database from version i to version i+1.
Never edit a shipped migration; append a new one. Every table uses
integer cents for money and integer tenths for one-decimal percents.
Invoice lines carry a (source_type, source_id) pair with a UNIQUE
constraint so a chargeable event can be invoiced exactly once; manual
lines leave source_id NULL, which SQLite treats as distinct.
"""

from __future__ import annotations

MIGRATIONS: list[list[str]] = [
    # v1: audit trail, members, clay bodies, invoicing core.
    [
        """
        CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            entity TEXT NOT NULL,
            entity_id INTEGER,
            detail TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE members (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            email TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL DEFAULT 'member'
                CHECK (kind IN ('member', 'student', 'teacher', 'guest')),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'suspended', 'left')),
            joined_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE clays (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            supplier TEXT NOT NULL DEFAULT '',
            cone_min TEXT NOT NULL,
            cone_max TEXT NOT NULL,
            cone_min_rank INTEGER NOT NULL,
            cone_max_rank INTEGER NOT NULL,
            shrinkage_tenths INTEGER NOT NULL
                CHECK (shrinkage_tenths BETWEEN 0 AND 300),
            absorption_tenths INTEGER NOT NULL
                CHECK (absorption_tenths BETWEEN 0 AND 300),
            grog_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (grog_tenths BETWEEN 0 AND 1000),
            color TEXT NOT NULL DEFAULT '',
            price_cents_per_kg INTEGER NOT NULL DEFAULT 0
                CHECK (price_cents_per_kg >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'discontinued')),
            created_at TEXT NOT NULL,
            CHECK (cone_min_rank <= cone_max_rank)
        )
        """,
        """
        CREATE TABLE invoices (
            id INTEGER PRIMARY KEY,
            member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'issued', 'part_paid', 'paid',
                                  'void')),
            issued_on TEXT,
            due_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE invoice_lines (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            source_type TEXT NOT NULL,
            source_id INTEGER,
            description TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
            UNIQUE (source_type, source_id)
        )
        """,
        """
        CREATE TABLE payments (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            method TEXT NOT NULL DEFAULT 'cash'
                CHECK (method IN ('cash', 'card', 'transfer')),
            paid_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v2: glazes and their recipes.
    [
        """
        CREATE TABLE glazes (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            cone_min TEXT NOT NULL,
            cone_max TEXT NOT NULL,
            cone_min_rank INTEGER NOT NULL,
            cone_max_rank INTEGER NOT NULL,
            finish TEXT NOT NULL DEFAULT 'gloss'
                CHECK (finish IN ('gloss', 'satin', 'matte', 'crystalline')),
            food_safe INTEGER NOT NULL DEFAULT 0
                CHECK (food_safe IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'active', 'retired')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (cone_min_rank <= cone_max_rank)
        )
        """,
        """
        CREATE TABLE glaze_ingredients (
            id INTEGER PRIMARY KEY,
            glaze_id INTEGER NOT NULL REFERENCES glazes(id),
            material TEXT NOT NULL,
            pct_tenths INTEGER NOT NULL
                CHECK (pct_tenths BETWEEN 1 AND 1000),
            role TEXT NOT NULL DEFAULT 'base'
                CHECK (role IN ('base', 'flux', 'colorant', 'opacifier',
                                'stiffener')),
            UNIQUE (glaze_id, material)
        )
        """,
    ],
    # v3: ware pieces and their lifecycle history.
    [
        """
        CREATE TABLE pieces (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER NOT NULL REFERENCES members(id),
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            glaze_id INTEGER REFERENCES glazes(id),
            form TEXT NOT NULL DEFAULT 'mug'
                CHECK (form IN ('mug', 'bowl', 'plate', 'vase', 'teapot',
                                'tile', 'sculpture', 'other')),
            status TEXT NOT NULL DEFAULT 'thrown'
                CHECK (status IN ('thrown', 'trimmed', 'drying',
                                  'bisque_fired', 'glazed', 'glaze_fired',
                                  'finished', 'sold', 'broken',
                                  'reclaimed')),
            thickness_mm INTEGER NOT NULL
                CHECK (thickness_mm BETWEEN 2 AND 40),
            height_mm INTEGER NOT NULL CHECK (height_mm > 0),
            diameter_mm INTEGER NOT NULL CHECK (diameter_mm > 0),
            weight_grams INTEGER NOT NULL DEFAULT 0
                CHECK (weight_grams >= 0),
            food_ware INTEGER NOT NULL DEFAULT 0
                CHECK (food_ware IN (0, 1)),
            price_cents INTEGER NOT NULL DEFAULT 0
                CHECK (price_cents >= 0),
            thrown_on TEXT NOT NULL,
            drying_since TEXT,
            sold_on TEXT,
            sold_price_cents INTEGER,
            buyer TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE piece_events (
            id INTEGER PRIMARY KEY,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            from_status TEXT NOT NULL DEFAULT '',
            to_status TEXT NOT NULL,
            on_date TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v4: kilns and firing schedules.
    [
        """
        CREATE TABLE kilns (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            fuel TEXT NOT NULL DEFAULT 'electric'
                CHECK (fuel IN ('electric', 'gas', 'wood')),
            capacity_litres INTEGER NOT NULL CHECK (capacity_litres > 0),
            max_cone TEXT NOT NULL,
            max_cone_rank INTEGER NOT NULL,
            shelf_count INTEGER NOT NULL DEFAULT 4
                CHECK (shelf_count BETWEEN 1 AND 20),
            shelf_diameter_mm INTEGER NOT NULL DEFAULT 500
                CHECK (shelf_diameter_mm > 0),
            chamber_height_mm INTEGER NOT NULL DEFAULT 600
                CHECK (chamber_height_mm > 0),
            power_watts INTEGER NOT NULL DEFAULT 0
                CHECK (power_watts >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            installed_on TEXT,
            last_serviced_on TEXT,
            service_interval_days INTEGER NOT NULL DEFAULT 365
                CHECK (service_interval_days > 0),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE schedules (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'glaze'
                CHECK (kind IN ('bisque', 'glaze', 'luster', 'raku',
                                'crystalline', 'other')),
            target_cone TEXT NOT NULL,
            target_cone_rank INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'active', 'retired')),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE schedule_segments (
            id INTEGER PRIMARY KEY,
            schedule_id INTEGER NOT NULL REFERENCES schedules(id),
            position INTEGER NOT NULL,
            ramp_c_per_hour INTEGER NOT NULL CHECK (ramp_c_per_hour != 0),
            target_c INTEGER NOT NULL CHECK (target_c BETWEEN 0 AND 1600),
            hold_minutes INTEGER NOT NULL DEFAULT 0
                CHECK (hold_minutes BETWEEN 0 AND 1440),
            UNIQUE (schedule_id, position)
        )
        """,
    ],
    # v5: kiln loads and their packed pieces.
    [
        """
        CREATE TABLE loads (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kiln_id INTEGER NOT NULL REFERENCES kilns(id),
            schedule_id INTEGER NOT NULL REFERENCES schedules(id),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'ready', 'firing', 'fired',
                                  'cancelled')),
            planned_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE load_items (
            id INTEGER PRIMARY KEY,
            load_id INTEGER NOT NULL REFERENCES loads(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            shelf_no INTEGER NOT NULL CHECK (shelf_no >= 1),
            fee_cents INTEGER NOT NULL DEFAULT 0 CHECK (fee_cents >= 0),
            created_at TEXT NOT NULL,
            UNIQUE (load_id, piece_id)
        )
        """,
    ],
    # v6: firing logs and their faults.
    [
        """
        CREATE TABLE firings (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            load_id INTEGER NOT NULL REFERENCES loads(id),
            kiln_id INTEGER NOT NULL REFERENCES kilns(id),
            schedule_id INTEGER NOT NULL REFERENCES schedules(id),
            status TEXT NOT NULL DEFAULT 'firing'
                CHECK (status IN ('firing', 'cooling', 'completed',
                                  'failed', 'aborted')),
            operator TEXT NOT NULL DEFAULT '',
            started_on TEXT NOT NULL,
            finished_on TEXT,
            witness_cone TEXT,
            peak_c INTEGER CHECK (peak_c IS NULL OR peak_c BETWEEN 0 AND 1600),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE firing_faults (
            id INTEGER PRIMARY KEY,
            firing_id INTEGER NOT NULL REFERENCES firings(id),
            piece_id INTEGER REFERENCES pieces(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('overfire', 'underfire', 'bloating',
                                'crawling', 'cracking', 'pinholing',
                                'dunting', 'blistering', 'other')),
            severity TEXT NOT NULL DEFAULT 'minor'
                CHECK (severity IN ('minor', 'major', 'ruined')),
            note TEXT NOT NULL DEFAULT '',
            recorded_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v7: studio resources, bookings and open-studio passes.
    [
        """
        CREATE TABLE resources (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'wheel'
                CHECK (kind IN ('wheel', 'bench', 'glaze_booth',
                                'kiln_room', 'other')),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            hourly_rate_cents INTEGER NOT NULL DEFAULT 0
                CHECK (hourly_rate_cents >= 0),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE bookings (
            id INTEGER PRIMARY KEY,
            member_id INTEGER NOT NULL REFERENCES members(id),
            resource_id INTEGER NOT NULL REFERENCES resources(id),
            on_date TEXT NOT NULL,
            start_min INTEGER NOT NULL CHECK (start_min BETWEEN 0 AND 1439),
            end_min INTEGER NOT NULL CHECK (end_min BETWEEN 1 AND 1440),
            status TEXT NOT NULL DEFAULT 'booked'
                CHECK (status IN ('booked', 'cancelled', 'completed',
                                  'no_show')),
            purpose TEXT NOT NULL DEFAULT '',
            fee_cents INTEGER NOT NULL DEFAULT 0 CHECK (fee_cents >= 0),
            created_at TEXT NOT NULL,
            CHECK (end_min > start_min)
        )
        """,
        """
        CREATE TABLE passes (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER NOT NULL REFERENCES members(id),
            kind TEXT NOT NULL DEFAULT 'open_studio'
                CHECK (kind IN ('open_studio', 'class_pack', 'guest')),
            visits_total INTEGER NOT NULL CHECK (visits_total > 0),
            visits_used INTEGER NOT NULL DEFAULT 0
                CHECK (visits_used >= 0),
            expires_on TEXT NOT NULL,
            price_cents INTEGER NOT NULL DEFAULT 0
                CHECK (price_cents >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'exhausted')),
            created_at TEXT NOT NULL,
            CHECK (visits_used <= visits_total)
        )
        """,
    ],
    # v8: member shelf rentals and ware stored on them.
    [
        """
        CREATE TABLE shelves (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            location TEXT NOT NULL DEFAULT '',
            size TEXT NOT NULL DEFAULT 'standard'
                CHECK (size IN ('small', 'standard', 'large')),
            capacity_pieces INTEGER NOT NULL DEFAULT 20
                CHECK (capacity_pieces BETWEEN 1 AND 500),
            monthly_rate_cents INTEGER NOT NULL DEFAULT 0
                CHECK (monthly_rate_cents >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE shelf_rentals (
            id INTEGER PRIMARY KEY,
            shelf_id INTEGER NOT NULL REFERENCES shelves(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'ended', 'cancelled')),
            monthly_rate_cents INTEGER NOT NULL DEFAULT 0
                CHECK (monthly_rate_cents >= 0),
            fee_cents INTEGER NOT NULL DEFAULT 0 CHECK (fee_cents >= 0),
            refund_cents INTEGER NOT NULL DEFAULT 0
                CHECK (refund_cents >= 0),
            ended_on TEXT,
            created_at TEXT NOT NULL,
            CHECK (ends_on > starts_on)
        )
        """,
        """
        CREATE TABLE shelf_pieces (
            id INTEGER PRIMARY KEY,
            rental_id INTEGER NOT NULL REFERENCES shelf_rentals(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            assigned_on TEXT NOT NULL,
            removed_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE UNIQUE INDEX shelf_pieces_live_piece"
        " ON shelf_pieces (piece_id) WHERE removed_on IS NULL",
    ],
    # v9: commissions for custom ware and their linked pieces.
    [
        """
        CREATE TABLE commissions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER NOT NULL REFERENCES members(id),
            client_name TEXT NOT NULL,
            client_email TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL,
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            glaze_id INTEGER REFERENCES glazes(id),
            form TEXT NOT NULL DEFAULT 'mug'
                CHECK (form IN ('mug', 'bowl', 'plate', 'vase', 'teapot',
                                'tile', 'sculpture', 'other')),
            quantity INTEGER NOT NULL DEFAULT 1
                CHECK (quantity BETWEEN 1 AND 200),
            food_ware INTEGER NOT NULL DEFAULT 0
                CHECK (food_ware IN (0, 1)),
            quoted_cents INTEGER NOT NULL CHECK (quoted_cents > 0),
            deposit_cents INTEGER NOT NULL CHECK (deposit_cents > 0),
            refund_cents INTEGER NOT NULL DEFAULT 0
                CHECK (refund_cents >= 0),
            status TEXT NOT NULL DEFAULT 'quoted'
                CHECK (status IN ('quoted', 'accepted', 'in_progress',
                                  'ready', 'delivered', 'cancelled')),
            quoted_on TEXT NOT NULL,
            due_on TEXT NOT NULL,
            accepted_on TEXT,
            started_on TEXT,
            ready_on TEXT,
            delivered_on TEXT,
            cancelled_on TEXT,
            created_at TEXT NOT NULL,
            CHECK (deposit_cents <= quoted_cents)
        )
        """,
        """
        CREATE TABLE commission_pieces (
            id INTEGER PRIMARY KEY,
            commission_id INTEGER NOT NULL REFERENCES commissions(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            added_on TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (commission_id, piece_id)
        )
        """,
    ],
    # v10: materials stock ledger.
    [
        """
        CREATE TABLE materials (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'glaze_ingredient'
                CHECK (kind IN ('clay', 'glaze_ingredient', 'chemical',
                                'other')),
            hazard TEXT NOT NULL DEFAULT 'none'
                CHECK (hazard IN ('none', 'silica', 'toxic', 'corrosive')),
            supplier TEXT NOT NULL DEFAULT '',
            reorder_grams INTEGER NOT NULL DEFAULT 0
                CHECK (reorder_grams >= 0),
            clay_id INTEGER REFERENCES clays(id),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'discontinued')),
            created_at TEXT NOT NULL
        )
        """,
        "CREATE UNIQUE INDEX materials_name_unique" " ON materials (lower(name))",
        """
        CREATE TABLE material_movements (
            id INTEGER PRIMARY KEY,
            material_id INTEGER NOT NULL REFERENCES materials(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('purchase', 'consume', 'waste', 'adjust')),
            signed_grams INTEGER NOT NULL CHECK (signed_grams != 0),
            unit_cost_cents_per_kg INTEGER NOT NULL DEFAULT 0
                CHECK (unit_cost_cents_per_kg >= 0),
            reference TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            on_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v11: reclaim clay batches, contributions and draws.
    [
        """
        CREATE TABLE reclaim_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            source TEXT NOT NULL DEFAULT 'mixed'
                CHECK (source IN ('trimmings', 'failed_pieces', 'slop',
                                  'mixed')),
            status TEXT NOT NULL DEFAULT 'collecting'
                CHECK (status IN ('collecting', 'slaking', 'drying',
                                  'wedging', 'ready', 'used_up',
                                  'discarded')),
            target_moisture_tenths INTEGER NOT NULL DEFAULT 220
                CHECK (target_moisture_tenths BETWEEN 150 AND 300),
            moisture_tenths INTEGER
                CHECK (moisture_tenths BETWEEN 50 AND 700),
            moisture_on TEXT,
            wet_grams INTEGER CHECK (wet_grams >= 0),
            started_on TEXT NOT NULL,
            stage_since TEXT NOT NULL,
            ready_on TEXT,
            discard_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE reclaim_contributions (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES reclaim_batches(id),
            piece_id INTEGER REFERENCES pieces(id),
            grams INTEGER NOT NULL CHECK (grams > 0),
            note TEXT NOT NULL DEFAULT '',
            on_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE UNIQUE INDEX reclaim_contribution_piece"
        " ON reclaim_contributions (piece_id) WHERE piece_id IS NOT NULL",
        """
        CREATE TABLE reclaim_uses (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES reclaim_batches(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            grams INTEGER NOT NULL CHECK (grams > 0),
            purpose TEXT NOT NULL DEFAULT '',
            on_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v12: maintenance tasks and safety checks.
    [
        """
        CREATE TABLE maintenance_tasks (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            target_kind TEXT NOT NULL DEFAULT 'studio'
                CHECK (target_kind IN ('kiln', 'resource', 'shelf',
                                       'studio')),
            target_ref TEXT NOT NULL DEFAULT 'studio',
            kind TEXT NOT NULL DEFAULT 'preventive'
                CHECK (kind IN ('preventive', 'repair', 'inspection')),
            status TEXT NOT NULL DEFAULT 'scheduled'
                CHECK (status IN ('scheduled', 'in_progress', 'done',
                                  'cancelled')),
            due_on TEXT NOT NULL,
            interval_days INTEGER CHECK (interval_days > 0),
            downtime INTEGER NOT NULL DEFAULT 0 CHECK (downtime IN (0, 1)),
            started_on TEXT,
            completed_on TEXT,
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE safety_checks (
            id INTEGER PRIMARY KEY,
            area TEXT NOT NULL
                CHECK (area IN ('kiln_room', 'glaze_room', 'studio',
                                'chemical_store')),
            kind TEXT NOT NULL
                CHECK (kind IN ('ventilation', 'dust_control',
                                'respirator', 'chemical_storage',
                                'fire_extinguisher', 'eyewash')),
            result TEXT NOT NULL CHECK (result IN ('pass', 'fail')),
            checked_on TEXT NOT NULL,
            next_due_on TEXT NOT NULL,
            task_id INTEGER REFERENCES maintenance_tasks(id),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v13: venues, consignments and retail sales.
    [
        """
        CREATE TABLE venues (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'gallery'
                CHECK (kind IN ('gallery', 'market', 'shop',
                                'exhibition')),
            commission_tenths INTEGER NOT NULL DEFAULT 400
                CHECK (commission_tenths BETWEEN 0 AND 900),
            contact TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'closed')),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE consignments (
            id INTEGER PRIMARY KEY,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            venue_id INTEGER NOT NULL REFERENCES venues(id),
            status TEXT NOT NULL DEFAULT 'consigned'
                CHECK (status IN ('consigned', 'sold', 'returned',
                                  'lost')),
            asking_cents INTEGER NOT NULL CHECK (asking_cents > 0),
            consigned_on TEXT NOT NULL,
            sold_on TEXT,
            sold_cents INTEGER CHECK (sold_cents >= 0),
            commission_cents INTEGER CHECK (commission_cents >= 0),
            payout_cents INTEGER CHECK (payout_cents >= 0),
            settled_on TEXT,
            invoice_id INTEGER REFERENCES invoices(id),
            closed_on TEXT,
            close_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        "CREATE UNIQUE INDEX consignments_live_piece"
        " ON consignments (piece_id) WHERE status = 'consigned'",
        """
        CREATE TABLE retail_sales (
            id INTEGER PRIMARY KEY,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            buyer TEXT NOT NULL,
            list_cents INTEGER NOT NULL CHECK (list_cents > 0),
            discount_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (discount_tenths BETWEEN 0 AND 500),
            paid_cents INTEGER NOT NULL CHECK (paid_cents >= 0),
            studio_cut_cents INTEGER NOT NULL CHECK (studio_cut_cents >= 0),
            maker_payout_cents INTEGER NOT NULL
                CHECK (maker_payout_cents >= 0),
            method TEXT NOT NULL DEFAULT 'card'
                CHECK (method IN ('cash', 'card', 'transfer')),
            sold_on TEXT NOT NULL,
            refunded_on TEXT,
            refund_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v14: glaze test tiles and their assessed defects.
    [
        """
        CREATE TABLE test_tiles (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            glaze_id INTEGER NOT NULL REFERENCES glazes(id),
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            piece_id INTEGER REFERENCES pieces(id),
            firing_id INTEGER REFERENCES firings(id),
            status TEXT NOT NULL DEFAULT 'made'
                CHECK (status IN ('made', 'bisque', 'glazed', 'fired',
                                  'assessed', 'discarded')),
            coats INTEGER NOT NULL DEFAULT 2
                CHECK (coats BETWEEN 1 AND 10),
            application TEXT NOT NULL DEFAULT 'dip'
                CHECK (application IN ('dip', 'pour', 'brush', 'spray')),
            target_cone TEXT NOT NULL,
            target_cone_rank INTEGER NOT NULL,
            atmosphere TEXT NOT NULL DEFAULT 'oxidation'
                CHECK (atmosphere IN ('oxidation', 'reduction',
                                      'neutral')),
            made_on TEXT NOT NULL,
            bisque_on TEXT,
            glazed_on TEXT,
            fired_on TEXT,
            assessed_on TEXT,
            discarded_on TEXT,
            discard_note TEXT NOT NULL DEFAULT '',
            colour TEXT NOT NULL DEFAULT '',
            surface TEXT NOT NULL DEFAULT ''
                CHECK (surface IN ('', 'gloss', 'satin', 'matte',
                                   'crystalline', 'dry')),
            food_safety TEXT NOT NULL DEFAULT 'untested'
                CHECK (food_safety IN ('pass', 'fail', 'untested')),
            rating INTEGER CHECK (rating BETWEEN 1 AND 10),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE tile_defects (
            id INTEGER PRIMARY KEY,
            tile_id INTEGER NOT NULL REFERENCES test_tiles(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('crawling', 'pinholing', 'crazing',
                                'blistering', 'running', 'shivering',
                                'underfired', 'overfired', 'other')),
            severity TEXT NOT NULL DEFAULT 'minor'
                CHECK (severity IN ('minor', 'major', 'ruined')),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (tile_id, kind)
        )
        """,
    ],
    # v15: exhibitions, markets and their juried entries.
    [
        """
        CREATE TABLE exhibitions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'exhibition'
                CHECK (kind IN ('exhibition', 'market', 'fair')),
            location TEXT NOT NULL DEFAULT '',
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            entry_deadline TEXT NOT NULL,
            entry_fee_cents INTEGER NOT NULL DEFAULT 0
                CHECK (entry_fee_cents >= 0),
            capacity INTEGER NOT NULL CHECK (capacity > 0),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'closed', 'cancelled')),
            created_at TEXT NOT NULL,
            CHECK (ends_on >= starts_on),
            CHECK (entry_deadline <= starts_on)
        )
        """,
        """
        CREATE TABLE exhibition_entries (
            id INTEGER PRIMARY KEY,
            exhibition_id INTEGER NOT NULL REFERENCES exhibitions(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'entered'
                CHECK (status IN ('entered', 'accepted', 'rejected',
                                  'waitlisted', 'withdrawn',
                                  'checked_in', 'checked_out')),
            entered_on TEXT NOT NULL,
            decided_on TEXT,
            jury_note TEXT NOT NULL DEFAULT '',
            award TEXT NOT NULL DEFAULT '',
            checked_in_on TEXT,
            checked_out_on TEXT,
            fee_invoice_id INTEGER REFERENCES invoices(id),
            created_at TEXT NOT NULL,
            UNIQUE (exhibition_id, piece_id)
        )
        """,
    ],
    # v16: pyrometer readings and per-shelf witness cone packs.
    [
        """
        CREATE TABLE firing_readings (
            id INTEGER PRIMARY KEY,
            firing_id INTEGER NOT NULL REFERENCES firings(id),
            elapsed_minutes INTEGER NOT NULL CHECK (elapsed_minutes >= 0),
            temp_c INTEGER NOT NULL CHECK (temp_c BETWEEN 0 AND 1600),
            zone TEXT NOT NULL DEFAULT 'middle'
                CHECK (zone IN ('top', 'middle', 'bottom', 'door',
                                'flue')),
            source TEXT NOT NULL DEFAULT 'pyrometer'
                CHECK (source IN ('pyrometer', 'controller', 'manual')),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (firing_id, zone, elapsed_minutes)
        )
        """,
        """
        CREATE TABLE cone_packs (
            id INTEGER PRIMARY KEY,
            firing_id INTEGER NOT NULL REFERENCES firings(id),
            shelf_no INTEGER NOT NULL CHECK (shelf_no >= 1),
            guide_cone TEXT NOT NULL,
            target_cone TEXT NOT NULL,
            guard_cone TEXT NOT NULL,
            guide_state TEXT NOT NULL DEFAULT 'unrecorded'
                CHECK (guide_state IN ('unrecorded', 'standing',
                                       'tipping', 'touching', 'melted')),
            target_state TEXT NOT NULL DEFAULT 'unrecorded'
                CHECK (target_state IN ('unrecorded', 'standing',
                                        'tipping', 'touching', 'melted')),
            guard_state TEXT NOT NULL DEFAULT 'unrecorded'
                CHECK (guard_state IN ('unrecorded', 'standing',
                                       'tipping', 'touching', 'melted')),
            recorded_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (firing_id, shelf_no)
        )
        """,
    ],
    # v17: kiln furniture and its assignment to loads.
    [
        """
        CREATE TABLE furniture (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL DEFAULT 'shelf'
                CHECK (kind IN ('shelf', 'post', 'stilt', 'cookie',
                                'saggar', 'setter')),
            material TEXT NOT NULL DEFAULT 'cordierite'
                CHECK (material IN ('cordierite', 'silicon_carbide',
                                    'alumina', 'mullite')),
            kiln_id INTEGER REFERENCES kilns(id),
            diameter_mm INTEGER NOT NULL DEFAULT 0
                CHECK (diameter_mm >= 0),
            height_mm INTEGER NOT NULL DEFAULT 15
                CHECK (height_mm > 0),
            max_cone TEXT NOT NULL DEFAULT '10',
            max_cone_rank INTEGER NOT NULL,
            condition TEXT NOT NULL DEFAULT 'good'
                CHECK (condition IN ('good', 'warped', 'cracked',
                                     'glaze_drip')),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            wash_coats INTEGER NOT NULL DEFAULT 0 CHECK (wash_coats >= 0),
            firings_since_wash INTEGER NOT NULL DEFAULT 0
                CHECK (firings_since_wash >= 0),
            wash_interval_firings INTEGER NOT NULL DEFAULT 10
                CHECK (wash_interval_firings > 0),
            last_washed_on TEXT,
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            purchased_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE furniture_uses (
            id INTEGER PRIMARY KEY,
            furniture_id INTEGER NOT NULL REFERENCES furniture(id),
            load_id INTEGER NOT NULL REFERENCES loads(id),
            shelf_no INTEGER NOT NULL CHECK (shelf_no >= 1),
            assigned_on TEXT NOT NULL,
            returned_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        "CREATE UNIQUE INDEX furniture_uses_live"
        " ON furniture_uses (furniture_id) WHERE returned_on IS NULL",
    ],
    # v18: membership plans, memberships, freezes and dues charges.
    [
        """
        CREATE TABLE membership_plans (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
            included_minutes INTEGER NOT NULL DEFAULT 0
                CHECK (included_minutes >= 0),
            shelf_discount_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (shelf_discount_tenths BETWEEN 0 AND 900),
            firing_discount_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (firing_discount_tenths BETWEEN 0 AND 900),
            guest_passes INTEGER NOT NULL DEFAULT 0
                CHECK (guest_passes >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'retired')),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE memberships (
            id INTEGER PRIMARY KEY,
            member_id INTEGER NOT NULL REFERENCES members(id),
            plan_id INTEGER NOT NULL REFERENCES membership_plans(id),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'frozen', 'ended')),
            starts_on TEXT NOT NULL,
            ends_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE UNIQUE INDEX memberships_live_member"
        " ON memberships (member_id) WHERE status != 'ended'",
        """
        CREATE TABLE membership_freezes (
            id INTEGER PRIMARY KEY,
            membership_id INTEGER NOT NULL REFERENCES memberships(id),
            from_on TEXT NOT NULL,
            planned_until_on TEXT NOT NULL,
            actual_until_on TEXT,
            reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (planned_until_on > from_on)
        )
        """,
        """
        CREATE TABLE membership_charges (
            id INTEGER PRIMARY KEY,
            membership_id INTEGER NOT NULL REFERENCES memberships(id),
            period TEXT NOT NULL,
            active_days INTEGER NOT NULL CHECK (active_days >= 0),
            days_in_month INTEGER NOT NULL CHECK (days_in_month > 0),
            amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
            status TEXT NOT NULL DEFAULT 'due'
                CHECK (status IN ('due', 'invoiced', 'waived')),
            invoice_id INTEGER REFERENCES invoices(id),
            waive_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (membership_id, period)
        )
        """,
    ],
    # v19: glaze buckets and their append-only events.
    [
        """
        CREATE TABLE glaze_buckets (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            glaze_id INTEGER NOT NULL REFERENCES glazes(id),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'contaminated', 'retired')),
            capacity_ml INTEGER NOT NULL CHECK (capacity_ml > 0),
            volume_ml INTEGER NOT NULL
                CHECK (volume_ml >= 0 AND volume_ml <= capacity_ml),
            target_sg_milli INTEGER NOT NULL
                CHECK (target_sg_milli BETWEEN 1000 AND 2000),
            sg_milli INTEGER NOT NULL
                CHECK (sg_milli BETWEEN 1000 AND 2000),
            sieve_interval_days INTEGER NOT NULL DEFAULT 14
                CHECK (sieve_interval_days >= 1),
            mixed_on TEXT NOT NULL,
            last_sieved_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE bucket_events (
            id INTEGER PRIMARY KEY,
            bucket_id INTEGER NOT NULL REFERENCES glaze_buckets(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('mix', 'sieve', 'water', 'flocculant',
                                'dip', 'top_up', 'contaminate', 'clear',
                                'retire')),
            volume_delta_ml INTEGER NOT NULL DEFAULT 0,
            sg_milli INTEGER
                CHECK (sg_milli IS NULL OR sg_milli BETWEEN 1000 AND 2000),
            piece_id INTEGER REFERENCES pieces(id),
            note TEXT NOT NULL DEFAULT '',
            on_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v20: ware cost sheets.
    [
        """
        CREATE TABLE cost_sheets (
            id INTEGER PRIMARY KEY,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'final')),
            labour_minutes INTEGER NOT NULL DEFAULT 0
                CHECK (labour_minutes >= 0),
            labour_rate_cents_per_hour INTEGER NOT NULL DEFAULT 0
                CHECK (labour_rate_cents_per_hour >= 0),
            glaze_cost_cents_per_litre INTEGER NOT NULL DEFAULT 0
                CHECK (glaze_cost_cents_per_litre >= 0),
            glaze_volume_ml INTEGER NOT NULL DEFAULT 0
                CHECK (glaze_volume_ml >= 0),
            wastage_tenths INTEGER NOT NULL DEFAULT 100
                CHECK (wastage_tenths BETWEEN 0 AND 1000),
            clay_cents INTEGER NOT NULL CHECK (clay_cents >= 0),
            glaze_cents INTEGER NOT NULL CHECK (glaze_cents >= 0),
            firing_cents INTEGER NOT NULL CHECK (firing_cents >= 0),
            labour_cents INTEGER NOT NULL CHECK (labour_cents >= 0),
            other_cents INTEGER NOT NULL DEFAULT 0
                CHECK (other_cents >= 0),
            other_note TEXT NOT NULL DEFAULT '',
            overhead_tenths INTEGER NOT NULL DEFAULT 150
                CHECK (overhead_tenths BETWEEN 0 AND 1000),
            overhead_cents INTEGER NOT NULL CHECK (overhead_cents >= 0),
            total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
            markup_tenths INTEGER NOT NULL DEFAULT 1000
                CHECK (markup_tenths BETWEEN 0 AND 5000),
            suggested_cents INTEGER NOT NULL CHECK (suggested_cents >= 0),
            costed_on TEXT NOT NULL,
            finalised_at TEXT,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE UNIQUE INDEX cost_sheets_one_draft"
        " ON cost_sheets (piece_id) WHERE status = 'draft'",
    ],
    # v21: gift cards; payments gain the gift_card method (table rebuild).
    [
        """
        CREATE TABLE gift_cards (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            purchaser_member_id INTEGER REFERENCES members(id),
            recipient TEXT NOT NULL DEFAULT '',
            initial_cents INTEGER NOT NULL CHECK (initial_cents > 0),
            balance_cents INTEGER NOT NULL
                CHECK (balance_cents >= 0 AND balance_cents <= initial_cents),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'exhausted', 'expired', 'void')),
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            invoice_id INTEGER REFERENCES invoices(id),
            created_at TEXT NOT NULL,
            CHECK (expires_on > issued_on)
        )
        """,
        """
        CREATE TABLE gift_card_events (
            id INTEGER PRIMARY KEY,
            card_id INTEGER NOT NULL REFERENCES gift_cards(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('issue', 'redeem', 'refund', 'void',
                                'expire', 'transfer')),
            amount_cents INTEGER NOT NULL,
            balance_after_cents INTEGER NOT NULL
                CHECK (balance_after_cents >= 0),
            invoice_id INTEGER REFERENCES invoices(id),
            note TEXT NOT NULL DEFAULT '',
            on_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE payments_new (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            method TEXT NOT NULL DEFAULT 'cash'
                CHECK (method IN ('cash', 'card', 'transfer', 'gift_card')),
            paid_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        "INSERT INTO payments_new SELECT * FROM payments",
        "DROP TABLE payments",
        "ALTER TABLE payments_new RENAME TO payments",
    ],
    # v22: chemical register and silica cleaning log.
    [
        """
        CREATE TABLE chemical_register (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            material_id INTEGER REFERENCES materials(id),
            hazard TEXT NOT NULL DEFAULT 'none'
                CHECK (hazard IN ('silica', 'toxic', 'corrosive',
                                  'flammable', 'oxidizer', 'none')),
            storage_area TEXT NOT NULL DEFAULT 'chemical_store'
                CHECK (storage_area IN ('kiln_room', 'glaze_room',
                                        'studio', 'chemical_store')),
            ppe TEXT NOT NULL DEFAULT '',
            max_quantity_grams INTEGER NOT NULL DEFAULT 0
                CHECK (max_quantity_grams >= 0),
            sds_filed_on TEXT,
            sds_expires_on TEXT,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'quarantined', 'retired')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (sds_expires_on IS NULL OR sds_filed_on IS NOT NULL),
            CHECK (sds_expires_on IS NULL
                   OR sds_expires_on > sds_filed_on)
        )
        """,
        """
        CREATE TABLE cleaning_logs (
            id INTEGER PRIMARY KEY,
            area TEXT NOT NULL
                CHECK (area IN ('kiln_room', 'glaze_room', 'studio',
                                'chemical_store')),
            method TEXT NOT NULL
                CHECK (method IN ('wet_wipe', 'wet_mop', 'hepa_vacuum',
                                  'dry_sweep')),
            minutes INTEGER NOT NULL DEFAULT 0 CHECK (minutes >= 0),
            cleaned_on TEXT NOT NULL,
            next_due_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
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
    # v45: private parties and group events.
    [
        """
        CREATE TABLE private_parties (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            host_id INTEGER NOT NULL REFERENCES members(id),
            kind TEXT NOT NULL CHECK (kind IN
                ('celebration', 'corporate', 'school', 'family',
                 'private_group')),
            format TEXT NOT NULL CHECK (format IN
                ('wheel', 'mixed', 'handbuilding')),
            status TEXT NOT NULL DEFAULT 'quoted'
                CHECK (status IN ('quoted', 'confirmed', 'completed',
                                  'cancelled')),
            event_on TEXT NOT NULL,
            start_minutes INTEGER NOT NULL
                CHECK (start_minutes BETWEEN 0 AND 1439),
            duration_minutes INTEGER NOT NULL
                CHECK (duration_minutes BETWEEN 60 AND 480),
            guests_expected INTEGER NOT NULL
                CHECK (guests_expected BETWEEN 4 AND 64),
            guests_actual INTEGER
                CHECK (guests_actual IS NULL OR guests_actual >= 1),
            price_per_guest_cents INTEGER NOT NULL DEFAULT 0
                CHECK (price_per_guest_cents >= 0),
            min_guests INTEGER NOT NULL DEFAULT 0
                CHECK (min_guests >= 0),
            pieces_per_guest INTEGER NOT NULL DEFAULT 2
                CHECK (pieces_per_guest BETWEEN 1 AND 6),
            deposit_tenths INTEGER NOT NULL DEFAULT 300
                CHECK (deposit_tenths BETWEEN 0 AND 1000),
            booked_on TEXT NOT NULL,
            confirmed_on TEXT,
            completed_on TEXT,
            cancelled_on TEXT,
            cancel_reason TEXT NOT NULL DEFAULT '',
            reschedules INTEGER NOT NULL DEFAULT 0
                CHECK (reschedules >= 0),
            pieces_made INTEGER NOT NULL DEFAULT 0
                CHECK (pieces_made >= 0),
            pieces_broken INTEGER NOT NULL DEFAULT 0
                CHECK (pieces_broken >= 0),
            final_total_cents INTEGER NOT NULL DEFAULT 0
                CHECK (final_total_cents >= 0),
            refund_cents INTEGER NOT NULL DEFAULT 0
                CHECK (refund_cents >= 0),
            deposit_invoice_id INTEGER REFERENCES invoices(id),
            balance_invoice_id INTEGER REFERENCES invoices(id),
            pickup_by TEXT,
            picked_up_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (pieces_broken <= pieces_made)
        )
        """,
        """
        CREATE TABLE party_addons (
            id INTEGER PRIMARY KEY,
            party_id INTEGER NOT NULL REFERENCES private_parties(id),
            kind TEXT NOT NULL CHECK (kind IN
                ('extra_pieces', 'glaze_session', 'catering_space',
                 'photography', 'gift_wrapping')),
            qty INTEGER NOT NULL CHECK (qty BETWEEN 1 AND 200),
            unit_cents INTEGER NOT NULL DEFAULT 0
                CHECK (unit_cents >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE party_staff (
            id INTEGER PRIMARY KEY,
            party_id INTEGER NOT NULL REFERENCES private_parties(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            role TEXT NOT NULL DEFAULT 'assistant'
                CHECK (role IN ('lead', 'assistant')),
            created_at TEXT NOT NULL,
            UNIQUE (party_id, member_id)
        )
        """,
        """
        CREATE TABLE party_events (
            id INTEGER PRIMARY KEY,
            party_id INTEGER NOT NULL REFERENCES private_parties(id),
            kind TEXT NOT NULL CHECK (kind IN
                ('rescheduled', 'cancelled', 'picked_up')),
            on_date TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            amount_cents INTEGER NOT NULL DEFAULT 0
                CHECK (amount_cents >= 0),
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v46: provenance and certificates of authenticity.
    [
        """
        CREATE TABLE provenance_records (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            piece_id INTEGER NOT NULL UNIQUE REFERENCES pieces(id),
            maker_id INTEGER NOT NULL REFERENCES members(id),
            title TEXT NOT NULL,
            technique TEXT NOT NULL DEFAULT '',
            makers_mark TEXT NOT NULL DEFAULT '',
            series_code TEXT NOT NULL DEFAULT '',
            edition_number INTEGER NOT NULL DEFAULT 0
                CHECK (edition_number >= 0),
            edition_size INTEGER NOT NULL DEFAULT 0
                CHECK (edition_size >= 0),
            photos INTEGER NOT NULL DEFAULT 0 CHECK (photos >= 0),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'issued', 'revoked')),
            cert_number TEXT UNIQUE,
            issued_on TEXT,
            clay_snapshot TEXT NOT NULL DEFAULT '',
            glaze_snapshot TEXT NOT NULL DEFAULT '',
            form_snapshot TEXT NOT NULL DEFAULT '',
            height_mm INTEGER NOT NULL DEFAULT 0,
            diameter_mm INTEGER NOT NULL DEFAULT 0,
            weight_grams INTEGER NOT NULL DEFAULT 0,
            owner_name TEXT NOT NULL,
            owner_member_id INTEGER REFERENCES members(id),
            condition TEXT NOT NULL DEFAULT 'mint'
                CHECK (condition IN ('mint', 'excellent', 'good',
                                     'fair', 'damaged')),
            loan_to TEXT NOT NULL DEFAULT '',
            loaned_on TEXT,
            loan_due_on TEXT,
            reissues INTEGER NOT NULL DEFAULT 0 CHECK (reissues >= 0),
            revoked_on TEXT,
            revoke_reason TEXT NOT NULL DEFAULT ''
                CHECK (revoke_reason IN ('', 'fraud', 'error',
                                         'destroyed')),
            opened_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE provenance_events (
            id INTEGER PRIMARY KEY,
            record_id INTEGER NOT NULL
                REFERENCES provenance_records(id),
            kind TEXT NOT NULL CHECK (kind IN
                ('opened', 'issued', 'sale', 'gift', 'inheritance',
                 'auction', 'loaned', 'returned', 'appraised',
                 'damaged', 'restored', 'reissued', 'revoked')),
            on_date TEXT NOT NULL,
            from_owner TEXT NOT NULL DEFAULT '',
            to_owner TEXT NOT NULL DEFAULT '',
            price_cents INTEGER NOT NULL DEFAULT 0
                CHECK (price_cents >= 0),
            condition TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE provenance_appraisals (
            id INTEGER PRIMARY KEY,
            record_id INTEGER NOT NULL
                REFERENCES provenance_records(id),
            appraiser TEXT NOT NULL,
            value_cents INTEGER NOT NULL CHECK (value_cents > 0),
            appraised_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v47: volunteer program with studio-credit ledger.
    [
        """
        CREATE TABLE volunteers (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER NOT NULL REFERENCES members(id),
            skills TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'suspended', 'left')),
            strikes INTEGER NOT NULL DEFAULT 0 CHECK (strikes >= 0),
            enrolled_on TEXT NOT NULL,
            status_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE volunteer_shifts (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL CHECK (role IN
                ('kiln_loading', 'firing_watch', 'glaze_room',
                 'studio_tidy', 'front_desk', 'market_stall',
                 'garden', 'photography')),
            shift_on TEXT NOT NULL,
            start_minutes INTEGER NOT NULL
                CHECK (start_minutes BETWEEN 0 AND 1439),
            duration_minutes INTEGER NOT NULL
                CHECK (duration_minutes BETWEEN 30 AND 720),
            slots INTEGER NOT NULL DEFAULT 2
                CHECK (slots BETWEEN 1 AND 20),
            rate_cents_per_hour INTEGER NOT NULL DEFAULT 1000
                CHECK (rate_cents_per_hour >= 0),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'completed', 'cancelled')),
            posted_on TEXT NOT NULL,
            cancelled_on TEXT,
            cancel_reason TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE volunteer_signups (
            id INTEGER PRIMARY KEY,
            shift_id INTEGER NOT NULL REFERENCES volunteer_shifts(id),
            volunteer_id INTEGER NOT NULL REFERENCES volunteers(id),
            status TEXT NOT NULL DEFAULT 'signed_up'
                CHECK (status IN ('signed_up', 'completed', 'no_show',
                                  'cancelled')),
            actual_minutes INTEGER NOT NULL DEFAULT 0
                CHECK (actual_minutes >= 0),
            credit_cents INTEGER NOT NULL DEFAULT 0
                CHECK (credit_cents >= 0),
            signed_up_on TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (shift_id, volunteer_id)
        )
        """,
        """
        CREATE TABLE volunteer_credit_ledger (
            id INTEGER PRIMARY KEY,
            volunteer_id INTEGER NOT NULL REFERENCES volunteers(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('earn', 'redeem', 'expire')),
            amount_cents INTEGER NOT NULL,
            shift_id INTEGER REFERENCES volunteer_shifts(id),
            expires_on TEXT,
            gift_card_code TEXT NOT NULL DEFAULT '',
            on_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v48: glaze chemistry oxide profiles and UMF analysis snapshots.
    [
        """
        CREATE TABLE oxide_profiles (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            material TEXT NOT NULL,
            material_key TEXT NOT NULL,
            loi_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (loi_tenths BETWEEN 0 AND 600),
            supplier TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'retired')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE oxide_profile_oxides (
            id INTEGER PRIMARY KEY,
            profile_id INTEGER NOT NULL REFERENCES oxide_profiles(id),
            oxide TEXT NOT NULL,
            pct_tenths INTEGER NOT NULL CHECK (pct_tenths BETWEEN 1 AND 1000),
            UNIQUE (profile_id, oxide)
        )
        """,
        """
        CREATE TABLE glaze_analyses (
            id INTEGER PRIMARY KEY,
            glaze_id INTEGER NOT NULL REFERENCES glazes(id),
            cone TEXT NOT NULL,
            band TEXT NOT NULL CHECK (band IN
                ('earthenware', 'mid_fire', 'high_fire')),
            verdict TEXT NOT NULL CHECK (verdict IN ('pass', 'warn', 'fail')),
            silica_umf_milli INTEGER NOT NULL,
            alumina_umf_milli INTEGER NOT NULL,
            silica_alumina_ratio_x100 INTEGER NOT NULL,
            alkali_umf_milli INTEGER NOT NULL,
            alkaline_earth_umf_milli INTEGER NOT NULL,
            expansion_x10 INTEGER NOT NULL,
            violations TEXT NOT NULL DEFAULT '',
            warnings TEXT NOT NULL DEFAULT '',
            profile_codes TEXT NOT NULL DEFAULT '',
            analysed_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE glaze_analysis_oxides (
            id INTEGER PRIMARY KEY,
            analysis_id INTEGER NOT NULL REFERENCES glaze_analyses(id),
            oxide TEXT NOT NULL,
            weight_tenths INTEGER NOT NULL,
            umf_milli INTEGER NOT NULL,
            UNIQUE (analysis_id, oxide)
        )
        """,
    ],
    # v49: kiln element zones and resistance readings.
    [
        """
        CREATE TABLE kiln_element_zones (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kiln_id INTEGER NOT NULL REFERENCES kilns(id),
            zone_no INTEGER NOT NULL CHECK (zone_no BETWEEN 1 AND 8),
            label TEXT NOT NULL DEFAULT '',
            baseline_milliohms INTEGER NOT NULL
                CHECK (baseline_milliohms > 0),
            installed_on TEXT NOT NULL,
            rated_firings INTEGER NOT NULL DEFAULT 150
                CHECK (rated_firings > 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'failed', 'replaced')),
            supersedes_id INTEGER REFERENCES kiln_element_zones(id),
            failed_on TEXT,
            replaced_on TEXT,
            replacement_cost_cents INTEGER NOT NULL DEFAULT 0
                CHECK (replacement_cost_cents >= 0),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE element_readings (
            id INTEGER PRIMARY KEY,
            zone_id INTEGER NOT NULL REFERENCES kiln_element_zones(id),
            firing_id INTEGER REFERENCES firings(id),
            read_on TEXT NOT NULL,
            resistance_milliohms INTEGER NOT NULL
                CHECK (resistance_milliohms >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v50: firing queue entries and events.
    [
        """
        CREATE TABLE queue_entries (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            kind TEXT NOT NULL CHECK (kind IN
                ('bisque', 'glaze', 'crystalline', 'luster', 'raku',
                 'other')),
            status TEXT NOT NULL DEFAULT 'waiting'
                CHECK (status IN ('waiting', 'offered', 'loaded',
                                  'cancelled', 'expired')),
            rush INTEGER NOT NULL DEFAULT 0 CHECK (rush IN (0, 1)),
            rush_fee_cents INTEGER NOT NULL DEFAULT 0
                CHECK (rush_fee_cents >= 0),
            queued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            offered_load_id INTEGER REFERENCES loads(id),
            offer_deadline TEXT,
            offers_missed INTEGER NOT NULL DEFAULT 0
                CHECK (offers_missed >= 0),
            loaded_load_id INTEGER REFERENCES loads(id),
            closed_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE queue_events (
            id INTEGER PRIMARY KEY,
            entry_id INTEGER NOT NULL REFERENCES queue_entries(id),
            kind TEXT NOT NULL CHECK (kind IN
                ('joined', 'boosted', 'cancelled', 'skipped', 'promoted',
                 'offered', 'confirmed', 'offer_lapsed', 'dropped',
                 'expired')),
            on_date TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v51: abandoned ware cases and events.
    [
        """
        CREATE TABLE abandoned_cases (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'claim_pending', 'claimed',
                                  'disposed', 'withdrawn')),
            opened_on TEXT NOT NULL,
            last_activity_on TEXT,
            deadline_on TEXT NOT NULL,
            notices_sent INTEGER NOT NULL DEFAULT 0
                CHECK (notices_sent BETWEEN 0 AND 3),
            last_notice_on TEXT,
            daily_fee_cents INTEGER NOT NULL DEFAULT 50
                CHECK (daily_fee_cents BETWEEN 0 AND 500),
            storage_fee_cents INTEGER NOT NULL DEFAULT 0
                CHECK (storage_fee_cents >= 0),
            claimed_on TEXT,
            disposal_method TEXT
                CHECK (disposal_method IN
                    ('reclaim', 'donate', 'studio_sale', 'destroy')),
            proceeds_cents INTEGER NOT NULL DEFAULT 0
                CHECK (proceeds_cents >= 0),
            closed_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE abandoned_events (
            id INTEGER PRIMARY KEY,
            case_id INTEGER NOT NULL REFERENCES abandoned_cases(id),
            kind TEXT NOT NULL CHECK (kind IN
                ('opened', 'notice', 'claimed', 'collected',
                 'claim_withdrawn', 'disposed', 'withdrawn')),
            on_date TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v52: ware auctions, proxy bids and events.
    [
        """
        CREATE TABLE auctions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            seller_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'live'
                CHECK (status IN ('live', 'sold_pending',
                    'second_chance_pending', 'settled', 'unsold',
                    'defaulted', 'cancelled')),
            start_cents INTEGER NOT NULL CHECK (start_cents > 0),
            reserve_cents INTEGER NOT NULL DEFAULT 0
                CHECK (reserve_cents >= 0),
            buy_now_cents INTEGER NOT NULL DEFAULT 0
                CHECK (buy_now_cents >= 0),
            commission_tenths INTEGER NOT NULL DEFAULT 100
                CHECK (commission_tenths BETWEEN 0 AND 500),
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            extensions INTEGER NOT NULL DEFAULT 0
                CHECK (extensions BETWEEN 0 AND 3),
            winner_id INTEGER REFERENCES members(id),
            second_chance_bidder_id INTEGER REFERENCES members(id),
            hammer_cents INTEGER NOT NULL DEFAULT 0
                CHECK (hammer_cents >= 0),
            commission_cents INTEGER NOT NULL DEFAULT 0
                CHECK (commission_cents >= 0),
            seller_net_cents INTEGER NOT NULL DEFAULT 0
                CHECK (seller_net_cents >= 0),
            closed_on TEXT,
            settled_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE auction_bids (
            id INTEGER PRIMARY KEY,
            auction_id INTEGER NOT NULL REFERENCES auctions(id),
            bidder_id INTEGER NOT NULL REFERENCES members(id),
            max_cents INTEGER NOT NULL CHECK (max_cents > 0),
            bid_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE auction_events (
            id INTEGER PRIMARY KEY,
            auction_id INTEGER NOT NULL REFERENCES auctions(id),
            kind TEXT NOT NULL CHECK (kind IN
                ('listed', 'bid', 'extended', 'sold_pending', 'unsold',
                 'cancelled', 'settled', 'defaulted', 'second_chance')),
            on_date TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v53: glaze colour targets and spectrophotometer readings.
    [
        """
        CREATE TABLE colour_targets (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            glaze_id INTEGER REFERENCES glazes(id),
            l_hundredths INTEGER NOT NULL
                CHECK (l_hundredths BETWEEN 0 AND 10000),
            a_hundredths INTEGER NOT NULL
                CHECK (a_hundredths BETWEEN -12800 AND 12700),
            b_hundredths INTEGER NOT NULL
                CHECK (b_hundredths BETWEEN -12800 AND 12700),
            tolerance_hundredths INTEGER NOT NULL DEFAULT 200
                CHECK (tolerance_hundredths BETWEEN 10 AND 2000),
            illuminant TEXT NOT NULL DEFAULT 'd65'
                CHECK (illuminant IN ('d65', 'd50', 'a')),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'retired')),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE colour_readings (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            target_id INTEGER REFERENCES colour_targets(id),
            glaze_id INTEGER NOT NULL REFERENCES glazes(id),
            tile_id INTEGER REFERENCES test_tiles(id),
            piece_id INTEGER REFERENCES pieces(id),
            l_hundredths INTEGER NOT NULL
                CHECK (l_hundredths BETWEEN 0 AND 10000),
            a_hundredths INTEGER NOT NULL
                CHECK (a_hundredths BETWEEN -12800 AND 12700),
            b_hundredths INTEGER NOT NULL
                CHECK (b_hundredths BETWEEN -12800 AND 12700),
            illuminant TEXT NOT NULL DEFAULT 'd65'
                CHECK (illuminant IN ('d65', 'd50', 'a')),
            instrument TEXT NOT NULL DEFAULT '',
            delta_e_hundredths INTEGER
                CHECK (delta_e_hundredths >= 0),
            verdict TEXT NOT NULL DEFAULT 'unrated'
                CHECK (verdict IN ('pass', 'marginal', 'fail', 'unrated')),
            measured_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v54: glaze blend experiments (line and triaxial) and their points.
    [
        """
        CREATE TABLE blend_experiments (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('line', 'triaxial')),
            base_glaze_id INTEGER REFERENCES glazes(id),
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            cone TEXT NOT NULL,
            cone_rank INTEGER NOT NULL,
            material_a TEXT NOT NULL,
            material_b TEXT NOT NULL DEFAULT '',
            material_c TEXT NOT NULL DEFAULT '',
            from_tenths INTEGER NOT NULL DEFAULT 0,
            to_tenths INTEGER NOT NULL DEFAULT 0,
            steps INTEGER NOT NULL DEFAULT 0,
            divisions INTEGER NOT NULL DEFAULT 0,
            batch_grams INTEGER NOT NULL DEFAULT 100
                CHECK (batch_grams BETWEEN 10 AND 5000),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN
                    ('planned', 'mixed', 'fired', 'assessed', 'abandoned')),
            fired_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE blend_points (
            id INTEGER PRIMARY KEY,
            experiment_id INTEGER NOT NULL REFERENCES blend_experiments(id),
            label TEXT NOT NULL,
            a_tenths INTEGER NOT NULL CHECK (a_tenths BETWEEN 0 AND 1000),
            b_tenths INTEGER NOT NULL CHECK (b_tenths BETWEEN 0 AND 1000),
            c_tenths INTEGER NOT NULL CHECK (c_tenths BETWEEN 0 AND 1000),
            batch_grams INTEGER NOT NULL,
            rating INTEGER CHECK (rating BETWEEN 1 AND 5),
            surface TEXT NOT NULL DEFAULT '',
            colour_note TEXT NOT NULL DEFAULT '',
            defects TEXT NOT NULL DEFAULT '',
            assessed_on TEXT,
            promoted_glaze_id INTEGER REFERENCES glazes(id),
            UNIQUE (experiment_id, label),
            CHECK (a_tenths + b_tenths + c_tenths = 1000)
        )
        """,
    ],
    # v55: clay body blends, production batches and draws.
    [
        """
        CREATE TABLE clay_blends (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            aging_days INTEGER NOT NULL DEFAULT 14
                CHECK (aging_days BETWEEN 0 AND 365),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'active', 'retired')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE clay_blend_components (
            id INTEGER PRIMARY KEY,
            blend_id INTEGER NOT NULL REFERENCES clay_blends(id),
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            pct_tenths INTEGER NOT NULL CHECK (pct_tenths BETWEEN 1 AND 999),
            UNIQUE (blend_id, clay_id)
        )
        """,
        """
        CREATE TABLE clay_blend_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            blend_id INTEGER NOT NULL REFERENCES clay_blends(id),
            total_grams INTEGER NOT NULL
                CHECK (total_grams BETWEEN 1000 AND 2000000),
            cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN
                    ('planned', 'mixed', 'ready', 'used_up', 'discarded')),
            mixed_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE clay_blend_draws (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES clay_blend_batches(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            grams INTEGER NOT NULL CHECK (grams > 0),
            purpose TEXT NOT NULL DEFAULT '',
            drawn_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v56: damp boxes, placements, humidity readings and care events.
    [
        """
        CREATE TABLE damp_boxes (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'damp_box'
                CHECK (kind IN ('damp_box', 'drying_cabinet', 'ware_cart')),
            capacity_slots INTEGER NOT NULL DEFAULT 12
                CHECK (capacity_slots BETWEEN 1 AND 500),
            rh_low_tenths INTEGER NOT NULL DEFAULT 750,
            rh_high_tenths INTEGER NOT NULL DEFAULT 900,
            location TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'retired')),
            created_at TEXT NOT NULL,
            CHECK (rh_low_tenths < rh_high_tenths)
        )
        """,
        """
        CREATE TABLE damp_placements (
            id INTEGER PRIMARY KEY,
            box_id INTEGER NOT NULL REFERENCES damp_boxes(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            purpose TEXT NOT NULL DEFAULT 'slow_dry'
                CHECK (purpose IN ('slow_dry', 'hold_leather', 'equalise')),
            placed_on TEXT NOT NULL,
            removed_on TEXT,
            outcome TEXT NOT NULL DEFAULT ''
                CHECK (outcome IN
                    ('', 'ready_to_trim', 'ready_for_bisque',
                     'returned', 'cracked')),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE damp_readings (
            id INTEGER PRIMARY KEY,
            box_id INTEGER NOT NULL REFERENCES damp_boxes(id),
            rh_tenths INTEGER NOT NULL CHECK (rh_tenths BETWEEN 0 AND 1000),
            temp_tenths INTEGER NOT NULL,
            verdict TEXT NOT NULL
                CHECK (verdict IN ('too_dry', 'in_band', 'too_wet')),
            taken_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE damp_events (
            id INTEGER PRIMARY KEY,
            box_id INTEGER NOT NULL REFERENCES damp_boxes(id),
            action TEXT NOT NULL
                CHECK (action IN ('water', 'vent', 'clean', 'replaster')),
            note TEXT NOT NULL DEFAULT '',
            done_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v57: catalogue shoots, photos, listings and listing events.
    [
        """
        CREATE TABLE catalogue_shoots (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            shoot_on TEXT NOT NULL,
            photographer_id INTEGER REFERENCES members(id),
            location TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'done', 'cancelled')),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE catalogue_photos (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            shoot_id INTEGER REFERENCES catalogue_shoots(id),
            shot_type TEXT NOT NULL
                CHECK (shot_type IN
                    ('front', 'detail', 'base', 'scale',
                     'interior', 'lifestyle')),
            filename TEXT NOT NULL UNIQUE,
            width_px INTEGER NOT NULL CHECK (width_px > 0),
            height_px INTEGER NOT NULL CHECK (height_px > 0),
            alt_text TEXT NOT NULL DEFAULT '',
            colour_checked INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'usable'
                CHECK (status IN ('usable', 'rejected')),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE catalogue_listings (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            channel TEXT NOT NULL
                CHECK (channel IN
                    ('studio_shop', 'online', 'gallery', 'market')),
            title TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            price_cents INTEGER NOT NULL DEFAULT 0
                CHECK (price_cents >= 0),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN
                    ('draft', 'published', 'paused', 'sold', 'withdrawn')),
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE catalogue_listing_events (
            id INTEGER PRIMARY KEY,
            listing_id INTEGER NOT NULL REFERENCES catalogue_listings(id),
            event TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v58: firing watch shifts and check-ins.
    [
        """
        CREATE TABLE watch_shifts (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            firing_id INTEGER NOT NULL REFERENCES firings(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            role TEXT NOT NULL DEFAULT 'relief'
                CHECK (role IN ('lead', 'relief')),
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled'
                CHECK (status IN
                    ('scheduled', 'on_duty', 'completed',
                     'no_show', 'cancelled')),
            handover_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (ends_at > starts_at)
        )
        """,
        """
        CREATE TABLE watch_checkins (
            id INTEGER PRIMARY KEY,
            shift_id INTEGER NOT NULL REFERENCES watch_shifts(id),
            at TEXT NOT NULL,
            observation TEXT NOT NULL DEFAULT 'normal'
                CHECK (observation IN ('normal', 'concern', 'alarm')),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v59: kiln lining inspections and relining projects.
    [
        """
        CREATE TABLE lining_inspections (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kiln_id INTEGER NOT NULL REFERENCES kilns(id),
            inspector_id INTEGER REFERENCES members(id),
            on_date TEXT NOT NULL,
            bricks_checked INTEGER NOT NULL CHECK (bricks_checked > 0),
            cracked INTEGER NOT NULL DEFAULT 0 CHECK (cracked >= 0),
            spalled INTEGER NOT NULL DEFAULT 0 CHECK (spalled >= 0),
            mortar_loss_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (mortar_loss_tenths BETWEEN 0 AND 1000),
            damaged_tenths INTEGER NOT NULL CHECK (damaged_tenths >= 0),
            verdict TEXT NOT NULL
                CHECK (verdict IN
                    ('sound', 'monitor', 'repair_soon', 'reline_now')),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (cracked + spalled <= bricks_checked)
        )
        """,
        """
        CREATE TABLE relining_projects (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kiln_id INTEGER NOT NULL REFERENCES kilns(id),
            scope TEXT NOT NULL DEFAULT 'partial'
                CHECK (scope IN ('partial', 'full')),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN
                    ('planned', 'in_progress', 'curing', 'cure_fired',
                     'completed', 'cancelled')),
            planned_on TEXT NOT NULL,
            started_on TEXT,
            curing_since TEXT,
            cure_cone TEXT,
            cure_fired_on TEXT,
            completed_on TEXT,
            bricks_planned INTEGER NOT NULL CHECK (bricks_planned > 0),
            bricks_used INTEGER NOT NULL DEFAULT 0 CHECK (bricks_used >= 0),
            mortar_kg_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (mortar_kg_tenths >= 0),
            labour_minutes INTEGER NOT NULL DEFAULT 0
                CHECK (labour_minutes >= 0),
            material_cost_cents INTEGER NOT NULL DEFAULT 0
                CHECK (material_cost_cents >= 0),
            budget_cents INTEGER NOT NULL DEFAULT 0 CHECK (budget_cents >= 0),
            labour_rate_cents_per_hour INTEGER NOT NULL DEFAULT 0
                CHECK (labour_rate_cents_per_hour >= 0),
            cure_failures INTEGER NOT NULL DEFAULT 0
                CHECK (cure_failures >= 0),
            justification TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE relining_events (
            id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL REFERENCES relining_projects(id),
            kind TEXT NOT NULL,
            on_date TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v60: surface decoration sessions and steps.
    [
        """
        CREATE TABLE decoration_sessions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            decorator_id INTEGER NOT NULL REFERENCES members(id),
            technique TEXT NOT NULL
                CHECK (technique IN
                    ('slip_trailing', 'sgraffito', 'mishima', 'stamping',
                     'underglaze', 'wax_resist', 'decal', 'lustre')),
            design_name TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN
                    ('planned', 'in_progress', 'completed', 'abandoned')),
            planned_on TEXT NOT NULL,
            started_on TEXT,
            completed_on TEXT,
            rate_cents_per_hour INTEGER NOT NULL DEFAULT 0
                CHECK (rate_cents_per_hour >= 0),
            materials_cost_cents INTEGER NOT NULL DEFAULT 0
                CHECK (materials_cost_cents >= 0),
            food_safe_materials INTEGER NOT NULL DEFAULT 0
                CHECK (food_safe_materials IN (0, 1)),
            refire_cone TEXT,
            abandon_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE decoration_steps (
            id INTEGER PRIMARY KEY,
            session_id INTEGER NOT NULL
                REFERENCES decoration_sessions(id),
            seq INTEGER NOT NULL CHECK (seq > 0),
            kind TEXT NOT NULL,
            colour TEXT NOT NULL DEFAULT '',
            coats INTEGER NOT NULL DEFAULT 1 CHECK (coats > 0),
            minutes INTEGER NOT NULL DEFAULT 0 CHECK (minutes >= 0),
            on_date TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (session_id, seq)
        )
        """,
    ],
    # v61: stoking and atmosphere events for wood/gas firings.
    [
        """
        CREATE TABLE stoke_events (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            firing_id INTEGER NOT NULL REFERENCES firings(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            kind TEXT NOT NULL
                CHECK (kind IN
                    ('stoke', 'burner', 'damper', 'ash_poke', 'salt_soda',
                     'reduction_start', 'reduction_end')),
            at TEXT NOT NULL,
            fuel_kg_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (fuel_kg_tenths >= 0),
            setting_pct INTEGER CHECK (setting_pct BETWEEN 0 AND 100),
            temperature_c INTEGER CHECK (temperature_c BETWEEN 0 AND 1600),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v62: repeat production series with measured tolerance verdicts.
    [
        """
        CREATE TABLE production_runs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER NOT NULL REFERENCES members(id),
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            form TEXT NOT NULL,
            target_count INTEGER NOT NULL CHECK (target_count BETWEEN 2 AND 500),
            target_height_mm INTEGER NOT NULL
                CHECK (target_height_mm BETWEEN 10 AND 1000),
            target_diameter_mm INTEGER NOT NULL
                CHECK (target_diameter_mm BETWEEN 10 AND 1000),
            target_weight_grams INTEGER NOT NULL
                CHECK (target_weight_grams BETWEEN 10 AND 50000),
            tolerance_pct INTEGER NOT NULL DEFAULT 5
                CHECK (tolerance_pct BETWEEN 1 AND 20),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN
                    ('planned', 'throwing', 'trimming', 'complete', 'abandoned')),
            started_on TEXT NOT NULL,
            due_on TEXT,
            completed_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE production_entries (
            id INTEGER PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES production_runs(id),
            piece_id INTEGER NOT NULL UNIQUE REFERENCES pieces(id),
            height_mm INTEGER CHECK (height_mm BETWEEN 5 AND 1200),
            diameter_mm INTEGER CHECK (diameter_mm BETWEEN 5 AND 1200),
            weight_grams INTEGER CHECK (weight_grams BETWEEN 5 AND 60000),
            verdict TEXT NOT NULL DEFAULT 'pending'
                CHECK (verdict IN
                    ('pending', 'pass', 'undersize', 'oversize', 'mixed')),
            created_at TEXT NOT NULL,
            UNIQUE (run_id, piece_id)
        )
        """,
    ],
    # v63: joining and assembly jobs for handles, spouts and lids.
    [
        """
        CREATE TABLE assembly_jobs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            part_kind TEXT NOT NULL
                CHECK (part_kind IN
                    ('handle', 'spout', 'lid', 'foot', 'knob', 'lug', 'other')),
            method TEXT NOT NULL DEFAULT 'score_slip'
                CHECK (method IN
                    ('score_slip', 'slip_only', 'coil_join', 'sprig')),
            parts_count INTEGER NOT NULL DEFAULT 1
                CHECK (parts_count BETWEEN 1 AND 12),
            body_moisture_tenths INTEGER NOT NULL
                CHECK (body_moisture_tenths BETWEEN 50 AND 400),
            part_moisture_tenths INTEGER NOT NULL
                CHECK (part_moisture_tenths BETWEEN 50 AND 400),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN
                    ('planned', 'joined', 'wrapped', 'complete',
                     'failed', 'cancelled')),
            planned_on TEXT NOT NULL,
            joined_on TEXT,
            wrapped_on TEXT,
            unwrap_on TEXT,
            inspected_on TEXT,
            crack_mm INTEGER CHECK (crack_mm BETWEEN 0 AND 500),
            outcome TEXT NOT NULL DEFAULT ''
                CHECK (outcome IN ('', 'sound', 'hairline', 'cracked')),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v64: thermocouples and calibrations with offset verdicts.
    [
        """
        CREATE TABLE thermocouples (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kiln_id INTEGER NOT NULL REFERENCES kilns(id),
            zone TEXT NOT NULL
                CHECK (zone IN ('top', 'middle', 'bottom', 'door', 'flue')),
            sensor_type TEXT NOT NULL DEFAULT 'K'
                CHECK (sensor_type IN ('K', 'S', 'R', 'N', 'J')),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'replace_due', 'retired')),
            installed_on TEXT NOT NULL,
            interval_days INTEGER NOT NULL DEFAULT 180
                CHECK (interval_days BETWEEN 30 AND 730),
            retired_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE calibrations (
            id INTEGER PRIMARY KEY,
            sensor_id INTEGER NOT NULL REFERENCES thermocouples(id),
            method TEXT NOT NULL
                CHECK (method IN
                    ('ice_point', 'boiling', 'reference_probe',
                     'cone_reference')),
            reference_c INTEGER NOT NULL,
            reading_c INTEGER NOT NULL
                CHECK (reading_c BETWEEN -50 AND 1500),
            offset_c INTEGER NOT NULL,
            verdict TEXT NOT NULL
                CHECK (verdict IN ('pass', 'adjust', 'replace')),
            calibrated_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v66: ware bats with flatness inspections and piece assignments.
    [
        """
        CREATE TABLE ware_bats (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            material TEXT NOT NULL
                CHECK (material IN ('plaster', 'wood', 'plastic',
                    'fibreboard', 'canvas_board')),
            diameter_mm INTEGER NOT NULL CHECK (diameter_mm BETWEEN 100 AND 700),
            pin_spacing_mm INTEGER NOT NULL DEFAULT 254
                CHECK (pin_spacing_mm IN (0, 152, 254, 305)),
            thickness_mm INTEGER NOT NULL DEFAULT 12
                CHECK (thickness_mm BETWEEN 3 AND 60),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'warped', 'damaged', 'retired')),
            acquired_on TEXT NOT NULL,
            retired_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE bat_inspections (
            id INTEGER PRIMARY KEY,
            bat_id INTEGER NOT NULL REFERENCES ware_bats(id),
            deviation_tenths INTEGER NOT NULL
                CHECK (deviation_tenths BETWEEN 0 AND 200),
            cracked INTEGER NOT NULL DEFAULT 0 CHECK (cracked IN (0, 1)),
            verdict TEXT NOT NULL
                CHECK (verdict IN ('pass', 'watch', 'warped', 'damaged')),
            inspected_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE bat_assignments (
            id INTEGER PRIMARY KEY,
            bat_id INTEGER NOT NULL REFERENCES ware_bats(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            assigned_on TEXT NOT NULL,
            released_on TEXT,
            release_reason TEXT
                CHECK (release_reason IN ('trimmed', 'dried',
                    'transferred', 'broken_piece')),
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v67: propane tanks with deliveries, readings and burn rates.
    [
        """
        CREATE TABLE fuel_tanks (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kiln_id INTEGER NOT NULL REFERENCES kilns(id),
            capacity_tenths_kg INTEGER NOT NULL
                CHECK (capacity_tenths_kg BETWEEN 50 AND 50000),
            level_tenths_kg INTEGER NOT NULL DEFAULT 0
                CHECK (level_tenths_kg >= 0),
            supplier TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'in_service'
                CHECK (status IN ('in_service', 'empty', 'retired')),
            installed_on TEXT NOT NULL,
            last_hydro_on TEXT,
            hydro_interval_days INTEGER NOT NULL DEFAULT 1825
                CHECK (hydro_interval_days BETWEEN 365 AND 3650),
            retired_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE fuel_events (
            id INTEGER PRIMARY KEY,
            tank_id INTEGER NOT NULL REFERENCES fuel_tanks(id),
            kind TEXT NOT NULL CHECK (kind IN ('delivery', 'reading')),
            amount_tenths_kg INTEGER NOT NULL,
            level_after_tenths_kg INTEGER NOT NULL
                CHECK (level_after_tenths_kg >= 0),
            price_cents INTEGER NOT NULL DEFAULT 0 CHECK (price_cents >= 0),
            leak_check_ok INTEGER CHECK (leak_check_ok IN (0, 1)),
            event_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v68: overglaze decals with stock, firing bands and food safety.
    [
        """
        CREATE TABLE decals (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            motifs_per_sheet INTEGER NOT NULL
                CHECK (motifs_per_sheet BETWEEN 1 AND 200),
            sheets_on_hand INTEGER NOT NULL DEFAULT 0
                CHECK (sheets_on_hand >= 0),
            fire_min_c INTEGER NOT NULL DEFAULT 750
                CHECK (fire_min_c BETWEEN 500 AND 1100),
            fire_max_c INTEGER NOT NULL DEFAULT 850
                CHECK (fire_max_c BETWEEN 500 AND 1100),
            food_safe INTEGER NOT NULL DEFAULT 0 CHECK (food_safe IN (0, 1)),
            supplier TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'discontinued')),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE decal_applications (
            id INTEGER PRIMARY KEY,
            decal_id INTEGER NOT NULL REFERENCES decals(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            motifs_used INTEGER NOT NULL CHECK (motifs_used BETWEEN 1 AND 200),
            fired_c INTEGER NOT NULL,
            outcome TEXT NOT NULL DEFAULT 'fired_ok'
                CHECK (outcome IN ('fired_ok', 'faded', 'blistered', 'peeled')),
            applied_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v69: raku sessions with hot pulls and reduction bins.
    [
        """
        CREATE TABLE raku_sessions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kiln_id INTEGER NOT NULL REFERENCES kilns(id),
            lead_member_id INTEGER NOT NULL REFERENCES members(id),
            safety_member_id INTEGER NOT NULL REFERENCES members(id),
            scheduled_on TEXT NOT NULL,
            target_temp_c INTEGER NOT NULL DEFAULT 950
                CHECK (target_temp_c BETWEEN 850 AND 1100),
            reduction_material TEXT NOT NULL DEFAULT 'sawdust'
                CHECK (reduction_material IN
                    ('sawdust', 'newspaper', 'straw', 'leaves', 'none')),
            bin_count INTEGER NOT NULL DEFAULT 1
                CHECK (bin_count BETWEEN 1 AND 20),
            fee_cents_per_piece INTEGER NOT NULL DEFAULT 0
                CHECK (fee_cents_per_piece >= 0),
            ppe_checked INTEGER NOT NULL DEFAULT 0 CHECK (ppe_checked IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'firing', 'reducing',
                    'cooling', 'completed', 'cancelled')),
            started_on TEXT,
            completed_on TEXT,
            cancel_reason TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE raku_pieces (
            id INTEGER PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES raku_sessions(id),
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            technique TEXT NOT NULL DEFAULT 'crackle'
                CHECK (technique IN ('crackle', 'copper_matte', 'naked',
                    'horsehair', 'ferric')),
            pull_temp_c INTEGER,
            reduction_minutes INTEGER NOT NULL DEFAULT 0
                CHECK (reduction_minutes BETWEEN 0 AND 180),
            outcome TEXT NOT NULL DEFAULT 'pending'
                CHECK (outcome IN ('pending', 'success', 'cracked',
                    'shattered', 'underfired', 'overfired')),
            crackle_rating INTEGER CHECK (crackle_rating BETWEEN 0 AND 5),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (session_id, piece_id)
        )
        """,
    ],
    # v70: wild clay batches, processing steps, tests and draws.
    [
        """
        CREATE TABLE wild_clay_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            source_name TEXT NOT NULL,
            location TEXT NOT NULL DEFAULT '',
            collector_member_id INTEGER NOT NULL REFERENCES members(id),
            collected_on TEXT NOT NULL,
            permission_expires_on TEXT NOT NULL,
            raw_tenths_kg INTEGER NOT NULL CHECK (raw_tenths_kg > 0),
            raw_colour TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'collected'
                CHECK (status IN ('collected', 'processing', 'testing',
                    'approved', 'rejected', 'exhausted')),
            contaminant_screen TEXT NOT NULL DEFAULT 'not_done'
                CHECK (contaminant_screen IN ('not_done', 'passed', 'failed')),
            reject_reason TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE wild_clay_steps (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES wild_clay_batches(id),
            step TEXT NOT NULL
                CHECK (step IN ('soak', 'levigate', 'sieve', 'dry', 'wedge')),
            step_on TEXT NOT NULL,
            input_tenths_kg INTEGER NOT NULL CHECK (input_tenths_kg > 0),
            output_tenths_kg INTEGER NOT NULL CHECK (output_tenths_kg >= 0),
            mesh INTEGER CHECK (mesh BETWEEN 20 AND 200),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE wild_clay_tests (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES wild_clay_batches(id),
            cone TEXT NOT NULL,
            cone_rank INTEGER NOT NULL,
            shrinkage_tenths INTEGER NOT NULL
                CHECK (shrinkage_tenths BETWEEN 0 AND 400),
            absorption_tenths INTEGER NOT NULL
                CHECK (absorption_tenths BETWEEN 0 AND 400),
            fired_colour TEXT NOT NULL DEFAULT '',
            bloated INTEGER NOT NULL DEFAULT 0 CHECK (bloated IN (0, 1)),
            cracked INTEGER NOT NULL DEFAULT 0 CHECK (cracked IN (0, 1)),
            tested_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE wild_clay_draws (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES wild_clay_batches(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            amount_tenths_kg INTEGER NOT NULL CHECK (amount_tenths_kg > 0),
            drawn_on TEXT NOT NULL,
            purpose TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v71: extruder dies and extrusion runs.
    [
        """
        CREATE TABLE extruder_dies (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            shape TEXT NOT NULL
                CHECK (shape IN ('coil', 'hollow', 'tile', 'handle',
                    'square', 'hex')),
            width_mm INTEGER NOT NULL CHECK (width_mm BETWEEN 3 AND 300),
            height_mm INTEGER NOT NULL CHECK (height_mm BETWEEN 3 AND 300),
            material TEXT NOT NULL DEFAULT 'steel',
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'worn', 'retired')),
            wear_rating INTEGER NOT NULL DEFAULT 0
                CHECK (wear_rating BETWEEN 0 AND 100),
            last_sharpened_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE extrusion_runs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            die_id INTEGER NOT NULL REFERENCES extruder_dies(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            run_on TEXT NOT NULL,
            moisture_tenths INTEGER NOT NULL
                CHECK (moisture_tenths BETWEEN 170 AND 260),
            input_tenths_kg INTEGER NOT NULL CHECK (input_tenths_kg > 0),
            column_length_mm INTEGER NOT NULL CHECK (column_length_mm > 0),
            cut_length_mm INTEGER NOT NULL CHECK (cut_length_mm > 0),
            cuts INTEGER NOT NULL CHECK (cuts > 0),
            finished_cut_mm INTEGER NOT NULL CHECK (finished_cut_mm > 0),
            defect TEXT NOT NULL DEFAULT 'none'
                CHECK (defect IN ('tearing', 'lamination', 'air_pockets',
                    'slumping', 'none')),
            defect_count INTEGER NOT NULL DEFAULT 0 CHECK (defect_count >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v72: slab rollers, slab production runs and roller services.
    [
        """
        CREATE TABLE slab_rollers (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            drive TEXT NOT NULL DEFAULT 'manual'
                CHECK (drive IN ('manual', 'motorised')),
            bed_width_mm INTEGER NOT NULL CHECK (bed_width_mm BETWEEN 200 AND 2000),
            bed_length_mm INTEGER NOT NULL
                CHECK (bed_length_mm BETWEEN 200 AND 3000),
            min_thickness_mm INTEGER NOT NULL
                CHECK (min_thickness_mm BETWEEN 1 AND 30),
            max_thickness_mm INTEGER NOT NULL
                CHECK (max_thickness_mm BETWEEN 5 AND 80),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            last_service_on TEXT,
            canvas_changed_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE slab_runs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            roller_id INTEGER NOT NULL REFERENCES slab_rollers(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            clay_id INTEGER NOT NULL REFERENCES clays(id),
            run_on TEXT NOT NULL,
            moisture_tenths INTEGER NOT NULL
                CHECK (moisture_tenths BETWEEN 165 AND 245),
            start_thickness_mm INTEGER NOT NULL CHECK (start_thickness_mm > 0),
            thickness_mm INTEGER NOT NULL CHECK (thickness_mm > 0),
            passes INTEGER NOT NULL CHECK (passes > 0),
            slab_width_mm INTEGER NOT NULL CHECK (slab_width_mm > 0),
            slab_length_mm INTEGER NOT NULL CHECK (slab_length_mm > 0),
            slabs INTEGER NOT NULL CHECK (slabs > 0),
            clay_tenths_kg INTEGER NOT NULL CHECK (clay_tenths_kg > 0),
            trim_tenths_kg INTEGER NOT NULL DEFAULT 0
                CHECK (trim_tenths_kg >= 0),
            texture TEXT NOT NULL DEFAULT 'smooth'
                CHECK (texture IN ('smooth', 'canvas', 'lace', 'woodgrain',
                    'stamped')),
            defect TEXT NOT NULL DEFAULT 'none'
                CHECK (defect IN ('warping', 'tearing', 'sticking',
                    'blistering', 'none')),
            defect_count INTEGER NOT NULL DEFAULT 0 CHECK (defect_count >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE slab_roller_services (
            id INTEGER PRIMARY KEY,
            roller_id INTEGER NOT NULL REFERENCES slab_rollers(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('gap_check', 'calibration', 'canvas',
                    'cleaning', 'repair')),
            serviced_on TEXT NOT NULL,
            gap_error_tenths_mm INTEGER NOT NULL DEFAULT 0
                CHECK (gap_error_tenths_mm BETWEEN 0 AND 100),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v73: ball mills, milling runs and mill services.
    [
        """
        CREATE TABLE ball_mills (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            jar_volume_ml INTEGER NOT NULL
                CHECK (jar_volume_ml BETWEEN 500 AND 200000),
            jar_material TEXT NOT NULL DEFAULT 'porcelain'
                CHECK (jar_material IN ('porcelain', 'rubber', 'steel',
                    'polyurethane')),
            media_type TEXT NOT NULL DEFAULT 'alumina'
                CHECK (media_type IN ('alumina', 'flint', 'steel', 'zirconia')),
            media_grams INTEGER NOT NULL CHECK (media_grams >= 0),
            registered_media_grams INTEGER NOT NULL
                CHECK (registered_media_grams > 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            last_service_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE milling_runs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            mill_id INTEGER NOT NULL REFERENCES ball_mills(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            glaze_id INTEGER NOT NULL REFERENCES glazes(id),
            run_on TEXT NOT NULL,
            dry_grams INTEGER NOT NULL CHECK (dry_grams > 0),
            water_ml INTEGER NOT NULL CHECK (water_ml > 0),
            media_grams INTEGER NOT NULL CHECK (media_grams >= 0),
            fill_pct INTEGER NOT NULL CHECK (fill_pct BETWEEN 33 AND 67),
            duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
            sieve_mesh INTEGER NOT NULL DEFAULT 100
                CHECK (sieve_mesh BETWEEN 30 AND 400),
            residue_tenths_pct INTEGER NOT NULL
                CHECK (residue_tenths_pct BETWEEN 0 AND 1000),
            verdict TEXT NOT NULL
                CHECK (verdict IN ('fine', 'acceptable', 'coarse')),
            iron_sensitive INTEGER NOT NULL DEFAULT 0
                CHECK (iron_sensitive IN (0, 1)),
            media_wear_grams INTEGER NOT NULL DEFAULT 0
                CHECK (media_wear_grams >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE ball_mill_services (
            id INTEGER PRIMARY KEY,
            mill_id INTEGER NOT NULL REFERENCES ball_mills(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('media_topup', 'lining', 'belt', 'cleaning',
                    'repair')),
            serviced_on TEXT NOT NULL,
            media_added_grams INTEGER NOT NULL DEFAULT 0
                CHECK (media_added_grams >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v74: wood ash batches, wash cycles, draws and melt tests.
    [
        """
        CREATE TABLE ash_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            species TEXT NOT NULL
                CHECK (species IN ('oak', 'pine', 'ash', 'birch', 'fruitwood',
                    'mixed', 'straw', 'other')),
            source TEXT NOT NULL,
            collected_on TEXT NOT NULL,
            raw_grams INTEGER NOT NULL CHECK (raw_grams > 0),
            charcoal_pct_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (charcoal_pct_tenths BETWEEN 0 AND 400),
            status TEXT NOT NULL DEFAULT 'collected'
                CHECK (status IN ('collected', 'washing', 'ready', 'exhausted',
                    'discarded')),
            dried_grams INTEGER CHECK (dried_grams IS NULL OR dried_grams > 0),
            remaining_grams INTEGER NOT NULL DEFAULT 0
                CHECK (remaining_grams >= 0),
            ready_on TEXT,
            ppe_checked INTEGER NOT NULL DEFAULT 0 CHECK (ppe_checked IN (0, 1)),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE ash_wash_cycles (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES ash_batches(id),
            cycle_no INTEGER NOT NULL CHECK (cycle_no > 0),
            washed_on TEXT NOT NULL,
            water_litres INTEGER NOT NULL CHECK (water_litres > 0),
            soak_hours INTEGER NOT NULL CHECK (soak_hours > 0),
            ph_tenths INTEGER NOT NULL CHECK (ph_tenths BETWEEN 40 AND 140),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (batch_id, cycle_no)
        )
        """,
        """
        CREATE TABLE ash_draws (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES ash_batches(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            grams INTEGER NOT NULL CHECK (grams > 0),
            drawn_on TEXT NOT NULL,
            purpose TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE ash_melt_tests (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES ash_batches(id),
            cone TEXT NOT NULL,
            cone_rank INTEGER NOT NULL,
            verdict TEXT NOT NULL
                CHECK (verdict IN ('glossy', 'matte', 'dry', 'crawled', 'ran',
                    'crystalline')),
            ash_pct_tenths INTEGER NOT NULL
                CHECK (ash_pct_tenths BETWEEN 10 AND 1000),
            tested_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v75: terra sigillata batches, siphons, draws and burnish tests.
    [
        """
        CREATE TABLE sig_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            clay_name TEXT NOT NULL,
            colour TEXT NOT NULL,
            clay_grams INTEGER NOT NULL CHECK (clay_grams > 0),
            water_ml INTEGER NOT NULL CHECK (water_ml > 0),
            deflocculant TEXT NOT NULL
                CHECK (deflocculant IN ('soda_ash', 'sodium_silicate',
                    'darvan', 'calgon', 'none')),
            defloc_grams_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (defloc_grams_tenths >= 0),
            status TEXT NOT NULL DEFAULT 'mixed'
                CHECK (status IN ('mixed', 'settling', 'ready', 'exhausted',
                    'spoiled', 'discarded')),
            yield_ml INTEGER NOT NULL DEFAULT 0 CHECK (yield_ml >= 0),
            remaining_ml INTEGER NOT NULL DEFAULT 0 CHECK (remaining_ml >= 0),
            diluted_ml INTEGER NOT NULL DEFAULT 0 CHECK (diluted_ml >= 0),
            mixed_on TEXT NOT NULL,
            ready_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE sig_siphons (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES sig_batches(id),
            siphon_no INTEGER NOT NULL CHECK (siphon_no > 0),
            layer TEXT NOT NULL CHECK (layer IN ('top', 'middle')),
            volume_ml INTEGER NOT NULL CHECK (volume_ml > 0),
            sg_hundredths INTEGER NOT NULL
                CHECK (sg_hundredths BETWEEN 105 AND 135),
            settle_hours INTEGER NOT NULL CHECK (settle_hours > 0),
            siphoned_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (batch_id, siphon_no),
            UNIQUE (batch_id, layer)
        )
        """,
        """
        CREATE TABLE sig_draws (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES sig_batches(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            ml INTEGER NOT NULL CHECK (ml > 0),
            drawn_on TEXT NOT NULL,
            purpose TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE sig_burnish_tests (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES sig_batches(id),
            coats INTEGER NOT NULL CHECK (coats BETWEEN 1 AND 12),
            sheen INTEGER NOT NULL CHECK (sheen BETWEEN 0 AND 10),
            cone TEXT NOT NULL,
            cone_rank INTEGER NOT NULL,
            verdict TEXT NOT NULL
                CHECK (verdict IN ('mirror', 'satin', 'matte', 'patchy',
                    'cracked', 'peeled', 'dull')),
            tested_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v76: soda vapour sessions, introductions, results, inspections.
    [
        """
        CREATE TABLE soda_sessions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kiln_id INTEGER NOT NULL REFERENCES kilns(id),
            agent TEXT NOT NULL
                CHECK (agent IN ('soda_ash', 'sodium_bicarbonate', 'salt',
                    'soda_salt_mix')),
            target_cone TEXT NOT NULL,
            target_cone_rank INTEGER NOT NULL,
            planned_charge_grams INTEGER NOT NULL
                CHECK (planned_charge_grams > 0),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'firing', 'fired',
                    'inspected', 'cancelled')),
            wadding_checked INTEGER NOT NULL DEFAULT 0
                CHECK (wadding_checked IN (0, 1)),
            ventilation_checked INTEGER NOT NULL DEFAULT 0
                CHECK (ventilation_checked IN (0, 1)),
            planned_on TEXT NOT NULL,
            fired_on TEXT,
            inspected_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE soda_introductions (
            id INTEGER PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES soda_sessions(id),
            intro_no INTEGER NOT NULL CHECK (intro_no > 0),
            method TEXT NOT NULL
                CHECK (method IN ('spray', 'burrito', 'boat', 'cup', 'toss')),
            grams INTEGER NOT NULL CHECK (grams > 0),
            temp_c INTEGER NOT NULL CHECK (temp_c BETWEEN 800 AND 1500),
            port TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (session_id, intro_no)
        )
        """,
        """
        CREATE TABLE soda_results (
            id INTEGER PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES soda_sessions(id),
            member_id INTEGER REFERENCES members(id),
            piece_label TEXT NOT NULL,
            surface TEXT NOT NULL
                CHECK (surface IN ('flashing', 'orange_peel', 'glossy',
                    'matte', 'dry_grey', 'runny', 'blistered')),
            position TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE soda_inspections (
            id INTEGER PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES soda_sessions(id),
            corrosion_rating INTEGER NOT NULL
                CHECK (corrosion_rating BETWEEN 0 AND 5),
            wash_applied INTEGER NOT NULL DEFAULT 0
                CHECK (wash_applied IN (0, 1)),
            inspected_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v77: spray booths, spraying sessions and filter changes.
    [
        """
        CREATE TABLE spray_booths (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            filter_type TEXT NOT NULL
                CHECK (filter_type IN ('pleated', 'baffle', 'water_wash',
                    'hepa')),
            fan_cfm INTEGER NOT NULL CHECK (fan_cfm > 0),
            filter_interval_minutes INTEGER NOT NULL
                CHECK (filter_interval_minutes > 0),
            filter_minutes INTEGER NOT NULL DEFAULT 0
                CHECK (filter_minutes >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            installed_on TEXT,
            last_filter_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE spray_sessions (
            id INTEGER PRIMARY KEY,
            booth_id INTEGER NOT NULL REFERENCES spray_booths(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            glaze_name TEXT NOT NULL,
            gun TEXT NOT NULL
                CHECK (gun IN ('hvlp', 'venturi', 'airbrush',
                    'pressure_pot')),
            pressure_bar_tenths INTEGER NOT NULL
                CHECK (pressure_bar_tenths > 0),
            sg_hundredths INTEGER NOT NULL
                CHECK (sg_hundredths BETWEEN 100 AND 200),
            coats INTEGER NOT NULL CHECK (coats BETWEEN 1 AND 10),
            pieces INTEGER NOT NULL CHECK (pieces > 0),
            minutes INTEGER NOT NULL CHECK (minutes > 0),
            glaze_used_grams INTEGER NOT NULL CHECK (glaze_used_grams > 0),
            reclaim_grams INTEGER NOT NULL DEFAULT 0
                CHECK (reclaim_grams >= 0),
            respirator_checked INTEGER NOT NULL DEFAULT 0
                CHECK (respirator_checked IN (0, 1)),
            sprayed_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE spray_filter_changes (
            id INTEGER PRIMARY KEY,
            booth_id INTEGER NOT NULL REFERENCES spray_booths(id),
            changed_on TEXT NOT NULL,
            loaded_minutes INTEGER NOT NULL CHECK (loaded_minutes >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v78: wedging stations, sessions and surface renewals.
    [
        """
        CREATE TABLE wedge_stations (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            surface TEXT NOT NULL
                CHECK (surface IN ('canvas', 'plaster', 'wood', 'concrete')),
            renewal_interval_grams INTEGER NOT NULL
                CHECK (renewal_interval_grams > 0),
            grams_since_renewal INTEGER NOT NULL DEFAULT 0
                CHECK (grams_since_renewal >= 0),
            wire_cutter INTEGER NOT NULL DEFAULT 1
                CHECK (wire_cutter IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            installed_on TEXT,
            last_renewal_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE wedge_sessions (
            id INTEGER PRIMARY KEY,
            station_id INTEGER NOT NULL REFERENCES wedge_stations(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            clay_name TEXT NOT NULL,
            method TEXT NOT NULL
                CHECK (method IN ('spiral', 'rams_head', 'cut_and_slam')),
            purpose TEXT NOT NULL
                CHECK (purpose IN ('throwing', 'handbuilding', 'slab')),
            input_grams INTEGER NOT NULL CHECK (input_grams > 0),
            output_grams INTEGER NOT NULL CHECK (output_grams > 0),
            moisture_before_tenths INTEGER NOT NULL
                CHECK (moisture_before_tenths BETWEEN 50 AND 450),
            moisture_after_tenths INTEGER NOT NULL
                CHECK (moisture_after_tenths BETWEEN 50 AND 450),
            cuts INTEGER NOT NULL CHECK (cuts > 0),
            air_pockets INTEGER NOT NULL DEFAULT 0
                CHECK (air_pockets >= 0),
            minutes INTEGER NOT NULL CHECK (minutes > 0),
            wedged_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE wedge_surface_renewals (
            id INTEGER PRIMARY KEY,
            station_id INTEGER NOT NULL REFERENCES wedge_stations(id),
            renewed_on TEXT NOT NULL,
            loaded_grams INTEGER NOT NULL CHECK (loaded_grams >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v79: kiln wash batches, shelf applications and inspections.
    [
        """
        CREATE TABLE wash_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            alumina_tenths INTEGER NOT NULL
                CHECK (alumina_tenths BETWEEN 0 AND 1000),
            kaolin_tenths INTEGER NOT NULL
                CHECK (kaolin_tenths BETWEEN 0 AND 1000),
            silica_tenths INTEGER NOT NULL
                CHECK (silica_tenths BETWEEN 0 AND 1000),
            cone TEXT NOT NULL,
            cone_rank INTEGER NOT NULL CHECK (cone_rank >= 0),
            sg_hundredths INTEGER NOT NULL
                CHECK (sg_hundredths BETWEEN 100 AND 200),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'contaminated', 'retired')),
            mixed_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE wash_applications (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES wash_batches(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            shelf_code TEXT NOT NULL,
            coats INTEGER NOT NULL CHECK (coats BETWEEN 2 AND 4),
            dry_hours INTEGER NOT NULL CHECK (dry_hours > 0),
            firings INTEGER NOT NULL DEFAULT 0 CHECK (firings >= 0),
            applied_on TEXT NOT NULL,
            ready_on TEXT NOT NULL,
            retired_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE wash_inspections (
            id INTEGER PRIMARY KEY,
            application_id INTEGER NOT NULL
                REFERENCES wash_applications(id),
            result TEXT NOT NULL
                CHECK (result IN ('sound', 'thin', 'flaking',
                    'glaze_fused')),
            firings_at_inspection INTEGER NOT NULL
                CHECK (firings_at_inspection >= 0),
            inspected_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v80: handbuilding forms, drape sessions and services.
    [
        """
        CREATE TABLE hand_forms (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL
                CHECK (kind IN ('hump', 'slump', 'drape', 'press')),
            material TEXT NOT NULL
                CHECK (material IN ('foam', 'wood', 'plaster', 'bisque')),
            diameter_mm INTEGER NOT NULL CHECK (diameter_mm > 0),
            depth_mm INTEGER NOT NULL CHECK (depth_mm > 0),
            service_interval_uses INTEGER NOT NULL
                CHECK (service_interval_uses > 0),
            uses_since_service INTEGER NOT NULL DEFAULT 0
                CHECK (uses_since_service >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            acquired_on TEXT,
            last_service_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE form_sessions (
            id INTEGER PRIMARY KEY,
            form_id INTEGER NOT NULL REFERENCES hand_forms(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            clay_name TEXT NOT NULL,
            slab_thickness_mm INTEGER NOT NULL
                CHECK (slab_thickness_mm > 0),
            moisture_tenths INTEGER NOT NULL
                CHECK (moisture_tenths BETWEEN 50 AND 450),
            shrinkage_tenths INTEGER NOT NULL
                CHECK (shrinkage_tenths BETWEEN 0 AND 250),
            finished_diameter_mm INTEGER NOT NULL
                CHECK (finished_diameter_mm > 0),
            release_agent TEXT NOT NULL
                CHECK (release_agent IN ('none', 'cornstarch', 'talc',
                    'canvas', 'plastic')),
            dwell_hours INTEGER NOT NULL CHECK (dwell_hours > 0),
            outcome TEXT NOT NULL
                CHECK (outcome IN ('clean', 'cracked', 'warped', 'stuck')),
            laid_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE form_services (
            id INTEGER PRIMARY KEY,
            form_id INTEGER NOT NULL REFERENCES hand_forms(id),
            serviced_on TEXT NOT NULL,
            uses_at_service INTEGER NOT NULL CHECK (uses_at_service >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v81: trimming chucks, trim sessions and services.
    [
        """
        CREATE TABLE trim_chucks (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL
                CHECK (kind IN ('cylinder', 'cone', 'pad', 'grip')),
            material TEXT NOT NULL
                CHECK (material IN ('clay', 'foam', 'rubber', 'wood')),
            diameter_mm INTEGER NOT NULL CHECK (diameter_mm > 0),
            height_mm INTEGER NOT NULL CHECK (height_mm > 0),
            service_interval_uses INTEGER NOT NULL
                CHECK (service_interval_uses > 0),
            uses_since_service INTEGER NOT NULL DEFAULT 0
                CHECK (uses_since_service >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            acquired_on TEXT,
            last_service_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE trim_sessions (
            id INTEGER PRIMARY KEY,
            chuck_id INTEGER NOT NULL REFERENCES trim_chucks(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            ware_form TEXT NOT NULL,
            rim_diameter_mm INTEGER NOT NULL
                CHECK (rim_diameter_mm > 0),
            moisture_tenths INTEGER NOT NULL
                CHECK (moisture_tenths BETWEEN 50 AND 450),
            tool TEXT NOT NULL
                CHECK (tool IN ('loop', 'wire', 'knife', 'sponge')),
            foot TEXT NOT NULL
                CHECK (foot IN ('flat', 'foot_ring', 'bevel',
                    'recessed')),
            foot_depth_mm INTEGER NOT NULL
                CHECK (foot_depth_mm BETWEEN 0 AND 30),
            shavings_grams INTEGER NOT NULL
                CHECK (shavings_grams >= 0),
            minutes INTEGER NOT NULL CHECK (minutes > 0),
            outcome TEXT NOT NULL
                CHECK (outcome IN ('clean', 'chattered',
                    'through_wall', 'off_center', 'cracked')),
            trimmed_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE trim_services (
            id INTEGER PRIMARY KEY,
            chuck_id INTEGER NOT NULL REFERENCES trim_chucks(id),
            serviced_on TEXT NOT NULL,
            uses_at_service INTEGER NOT NULL CHECK (uses_at_service >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v82: pit firing sites, firings and cleanings.
    [
        """
        CREATE TABLE pit_sites (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL
                CHECK (kind IN ('pit', 'trench', 'barrel')),
            lining TEXT NOT NULL
                CHECK (lining IN ('none', 'brick', 'sand', 'steel')),
            diameter_mm INTEGER NOT NULL CHECK (diameter_mm > 0),
            depth_mm INTEGER NOT NULL CHECK (depth_mm > 0),
            clearance_m INTEGER NOT NULL CHECK (clearance_m >= 0),
            capacity_pieces INTEGER NOT NULL
                CHECK (capacity_pieces > 0),
            cleaning_interval_firings INTEGER NOT NULL
                CHECK (cleaning_interval_firings > 0),
            firings_since_cleaning INTEGER NOT NULL DEFAULT 0
                CHECK (firings_since_cleaning >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            acquired_on TEXT,
            last_cleaned_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE pit_firings (
            id INTEGER PRIMARY KEY,
            site_id INTEGER NOT NULL REFERENCES pit_sites(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            fuel TEXT NOT NULL
                CHECK (fuel IN ('wood', 'sawdust', 'straw',
                    'charcoal', 'mixed')),
            fuel_kg_tenths INTEGER NOT NULL
                CHECK (fuel_kg_tenths > 0),
            pieces INTEGER NOT NULL CHECK (pieces > 0),
            ware_use TEXT NOT NULL
                CHECK (ware_use IN ('decorative', 'garden', 'food')),
            peak_temp_c INTEGER NOT NULL CHECK (peak_temp_c > 0),
            duration_hours INTEGER NOT NULL
                CHECK (duration_hours > 0),
            weather TEXT NOT NULL
                CHECK (weather IN ('dry', 'damp', 'rain')),
            wind TEXT NOT NULL
                CHECK (wind IN ('calm', 'light', 'strong')),
            outcome TEXT NOT NULL
                CHECK (outcome IN ('flashed', 'smoked',
                    'flashed_smoked', 'cracked', 'underfired')),
            fired_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE pit_cleanings (
            id INTEGER PRIMARY KEY,
            site_id INTEGER NOT NULL REFERENCES pit_sites(id),
            cleaned_on TEXT NOT NULL,
            firings_at_cleaning INTEGER NOT NULL
                CHECK (firings_at_cleaning >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v83: filter presses, press cycles and cloth services.
    [
        """
        CREATE TABLE filter_presses (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            plates INTEGER NOT NULL CHECK (plates > 0),
            plate_mm INTEGER NOT NULL CHECK (plate_mm > 0),
            max_pressure_tenths INTEGER NOT NULL
                CHECK (max_pressure_tenths > 0),
            cloth TEXT NOT NULL
                CHECK (cloth IN ('cotton', 'polypropylene',
                    'canvas')),
            service_interval_cycles INTEGER NOT NULL
                CHECK (service_interval_cycles > 0),
            cycles_since_service INTEGER NOT NULL DEFAULT 0
                CHECK (cycles_since_service >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            acquired_on TEXT,
            last_service_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE press_cycles (
            id INTEGER PRIMARY KEY,
            press_id INTEGER NOT NULL REFERENCES filter_presses(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            clay_name TEXT NOT NULL,
            slurry_litres_tenths INTEGER NOT NULL
                CHECK (slurry_litres_tenths > 0),
            solids_tenths INTEGER NOT NULL
                CHECK (solids_tenths BETWEEN 50 AND 900),
            pressure_tenths INTEGER NOT NULL
                CHECK (pressure_tenths > 0),
            minutes INTEGER NOT NULL CHECK (minutes > 0),
            cake_kg_tenths INTEGER NOT NULL
                CHECK (cake_kg_tenths > 0),
            cake_moisture_tenths INTEGER NOT NULL
                CHECK (cake_moisture_tenths BETWEEN 50 AND 600),
            recovery_pct INTEGER NOT NULL
                CHECK (recovery_pct BETWEEN 0 AND 200),
            outcome TEXT NOT NULL
                CHECK (outcome IN ('firm', 'soft', 'cracked',
                    'cloth_blinded')),
            pressed_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE press_services (
            id INTEGER PRIMARY KEY,
            press_id INTEGER NOT NULL REFERENCES filter_presses(id),
            serviced_on TEXT NOT NULL,
            cycles_at_service INTEGER NOT NULL
                CHECK (cycles_at_service >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v84: pugmills, pug runs and mill services.
    [
        """
        CREATE TABLE pugmills (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            barrel_mm INTEGER NOT NULL CHECK (barrel_mm > 0),
            motor_kw_tenths INTEGER NOT NULL
                CHECK (motor_kw_tenths > 0),
            deairing INTEGER NOT NULL DEFAULT 0
                CHECK (deairing IN (0, 1)),
            max_throughput_kg_h INTEGER NOT NULL
                CHECK (max_throughput_kg_h > 0),
            service_interval_kg_tenths INTEGER NOT NULL
                CHECK (service_interval_kg_tenths > 0),
            kg_since_service_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (kg_since_service_tenths >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            acquired_on TEXT,
            last_service_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE pug_runs (
            id INTEGER PRIMARY KEY,
            mill_id INTEGER NOT NULL REFERENCES pugmills(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            clay_name TEXT NOT NULL,
            input_kg_tenths INTEGER NOT NULL
                CHECK (input_kg_tenths > 0),
            input_moisture_tenths INTEGER NOT NULL
                CHECK (input_moisture_tenths BETWEEN 50 AND 600),
            output_kg_tenths INTEGER NOT NULL
                CHECK (output_kg_tenths > 0),
            output_moisture_tenths INTEGER NOT NULL
                CHECK (output_moisture_tenths BETWEEN 50 AND 600),
            vacuum_kpa_tenths INTEGER NOT NULL
                CHECK (vacuum_kpa_tenths BETWEEN 0 AND 950),
            minutes INTEGER NOT NULL CHECK (minutes > 0),
            air_pockets INTEGER NOT NULL CHECK (air_pockets >= 0),
            recovery_pct INTEGER NOT NULL
                CHECK (recovery_pct BETWEEN 0 AND 200),
            throughput_kg_h INTEGER NOT NULL
                CHECK (throughput_kg_h >= 0),
            outcome TEXT NOT NULL
                CHECK (outcome IN ('smooth', 'laminated',
                    'air_pockets', 'too_wet', 'too_dry')),
            ran_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE pug_services (
            id INTEGER PRIMARY KEY,
            mill_id INTEGER NOT NULL REFERENCES pugmills(id),
            serviced_on TEXT NOT NULL,
            kg_at_service_tenths INTEGER NOT NULL
                CHECK (kg_at_service_tenths >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v85: blungers, blunge batches and blunger services.
    [
        """
        CREATE TABLE blungers (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            tank_litres INTEGER NOT NULL CHECK (tank_litres > 0),
            blade TEXT NOT NULL
                CHECK (blade IN ('propeller', 'paddle')),
            motor_kw_tenths INTEGER NOT NULL
                CHECK (motor_kw_tenths > 0),
            max_solids_tenths INTEGER NOT NULL
                CHECK (max_solids_tenths BETWEEN 100 AND 900),
            service_interval_batches INTEGER NOT NULL
                CHECK (service_interval_batches > 0),
            batches_since_service INTEGER NOT NULL DEFAULT 0
                CHECK (batches_since_service >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            acquired_on TEXT,
            last_service_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE blunge_batches (
            id INTEGER PRIMARY KEY,
            blunger_id INTEGER NOT NULL REFERENCES blungers(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            clay_name TEXT NOT NULL,
            dry_kg_tenths INTEGER NOT NULL CHECK (dry_kg_tenths > 0),
            water_litres_tenths INTEGER NOT NULL
                CHECK (water_litres_tenths > 0),
            deflocculant_g INTEGER NOT NULL
                CHECK (deflocculant_g >= 0),
            minutes INTEGER NOT NULL CHECK (minutes > 0),
            specific_gravity_hundredths INTEGER NOT NULL
                CHECK (specific_gravity_hundredths BETWEEN 100 AND 200),
            sieve_residue_tenths INTEGER NOT NULL
                CHECK (sieve_residue_tenths >= 0),
            solids_tenths INTEGER NOT NULL
                CHECK (solids_tenths BETWEEN 50 AND 900),
            dose_g_per_kg_tenths INTEGER NOT NULL
                CHECK (dose_g_per_kg_tenths >= 0),
            outcome TEXT NOT NULL
                CHECK (outcome IN ('smooth', 'lumpy',
                    'over_deflocculated', 'settled')),
            batched_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE blunger_services (
            id INTEGER PRIMARY KEY,
            blunger_id INTEGER NOT NULL REFERENCES blungers(id),
            serviced_on TEXT NOT NULL,
            batches_at_service INTEGER NOT NULL
                CHECK (batches_at_service >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v86: sieves, sieve runs and sieve services.
    [
        """
        CREATE TABLE sieves (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            mesh INTEGER NOT NULL CHECK (mesh BETWEEN 20 AND 200),
            diameter_cm INTEGER NOT NULL
                CHECK (diameter_cm BETWEEN 15 AND 60),
            material TEXT NOT NULL
                CHECK (material IN ('stainless', 'nylon', 'brass')),
            frame TEXT NOT NULL
                CHECK (frame IN ('wood', 'plastic', 'steel')),
            service_interval_runs INTEGER NOT NULL
                CHECK (service_interval_runs > 0),
            runs_since_service INTEGER NOT NULL DEFAULT 0
                CHECK (runs_since_service >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            acquired_on TEXT,
            last_service_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE sieve_runs (
            id INTEGER PRIMARY KEY,
            sieve_id INTEGER NOT NULL REFERENCES sieves(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            material_name TEXT NOT NULL,
            kind TEXT NOT NULL
                CHECK (kind IN ('glaze', 'slip', 'clay')),
            input_kg_tenths INTEGER NOT NULL
                CHECK (input_kg_tenths > 0),
            residue_g INTEGER NOT NULL CHECK (residue_g >= 0),
            residue_tenths_pct INTEGER NOT NULL
                CHECK (residue_tenths_pct >= 0),
            minutes INTEGER NOT NULL CHECK (minutes > 0),
            passes INTEGER NOT NULL CHECK (passes BETWEEN 1 AND 5),
            outcome TEXT NOT NULL
                CHECK (outcome IN ('clean', 'slow', 'blinded')),
            ran_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE sieve_services (
            id INTEGER PRIMARY KEY,
            sieve_id INTEGER NOT NULL REFERENCES sieves(id),
            serviced_on TEXT NOT NULL,
            runs_at_service INTEGER NOT NULL
                CHECK (runs_at_service >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v87: clay traps, trap inspections and trap cleanings.
    [
        """
        CREATE TABLE clay_traps (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            capacity_litres INTEGER NOT NULL
                CHECK (capacity_litres BETWEEN 20 AND 500),
            chambers INTEGER NOT NULL CHECK (chambers BETWEEN 1 AND 3),
            material TEXT NOT NULL
                CHECK (material IN ('plastic', 'steel', 'concrete')),
            sinks_served INTEGER NOT NULL
                CHECK (sinks_served BETWEEN 1 AND 12),
            service_interval_inspections INTEGER NOT NULL
                CHECK (service_interval_inspections > 0),
            inspections_since_cleaning INTEGER NOT NULL DEFAULT 0
                CHECK (inspections_since_cleaning >= 0),
            last_sediment_pct INTEGER NOT NULL DEFAULT 0
                CHECK (last_sediment_pct BETWEEN 0 AND 100),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            acquired_on TEXT,
            last_cleaned_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE trap_inspections (
            id INTEGER PRIMARY KEY,
            clay_trap_id INTEGER NOT NULL REFERENCES clay_traps(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            sediment_pct INTEGER NOT NULL
                CHECK (sediment_pct BETWEEN 0 AND 100),
            sediment_litres_tenths INTEGER NOT NULL
                CHECK (sediment_litres_tenths >= 0),
            turbidity_ntu INTEGER NOT NULL CHECK (turbidity_ntu >= 0),
            ph_tenths INTEGER NOT NULL
                CHECK (ph_tenths BETWEEN 0 AND 140),
            flow TEXT NOT NULL
                CHECK (flow IN ('free', 'slow', 'blocked')),
            outcome TEXT NOT NULL
                CHECK (outcome IN ('clear', 'cloudy', 'overdue')),
            inspected_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE trap_cleanings (
            id INTEGER PRIMARY KEY,
            clay_trap_id INTEGER NOT NULL REFERENCES clay_traps(id),
            cleaned_on TEXT NOT NULL,
            sediment_kg_tenths INTEGER NOT NULL
                CHECK (sediment_kg_tenths >= 0),
            disposal TEXT NOT NULL
                CHECK (disposal IN ('reclaim', 'landfill',
                    'hazardous')),
            inspections_at_cleaning INTEGER NOT NULL
                CHECK (inspections_at_cleaning >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v88: saggars, saggar firings and saggar repairs.
    [
        """
        CREATE TABLE saggars (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            diameter_cm INTEGER NOT NULL
                CHECK (diameter_cm BETWEEN 10 AND 80),
            height_cm INTEGER NOT NULL
                CHECK (height_cm BETWEEN 5 AND 60),
            wall_mm INTEGER NOT NULL CHECK (wall_mm BETWEEN 5 AND 30),
            clay_type TEXT NOT NULL
                CHECK (clay_type IN ('stoneware', 'porcelain',
                    'refractory')),
            max_cone INTEGER NOT NULL CHECK (max_cone BETWEEN 1 AND 14),
            service_interval_firings INTEGER NOT NULL
                CHECK (service_interval_firings > 0),
            firings_since_service INTEGER NOT NULL DEFAULT 0
                CHECK (firings_since_service >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'maintenance', 'retired')),
            acquired_on TEXT,
            last_fired_on TEXT,
            last_serviced_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE saggar_firings (
            id INTEGER PRIMARY KEY,
            saggar_id INTEGER NOT NULL REFERENCES saggars(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            cone INTEGER NOT NULL CHECK (cone BETWEEN 1 AND 14),
            atmosphere TEXT NOT NULL
                CHECK (atmosphere IN ('oxidation', 'reduction',
                    'soda', 'salt', 'wood')),
            outcome TEXT NOT NULL
                CHECK (outcome IN ('sound', 'cracked', 'warped',
                    'failed')),
            pieces_protected INTEGER NOT NULL
                CHECK (pieces_protected >= 0),
            fired_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE saggar_repairs (
            id INTEGER PRIMARY KEY,
            saggar_id INTEGER NOT NULL REFERENCES saggars(id),
            serviced_on TEXT NOT NULL,
            kind TEXT NOT NULL
                CHECK (kind IN ('kiln_wash', 'patch', 'grind')),
            material_kg_tenths INTEGER NOT NULL
                CHECK (material_kg_tenths >= 0),
            firings_at_service INTEGER NOT NULL
                CHECK (firings_at_service >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
    # v89: grog batches, grog gradings and grog issues.
    [
        """
        CREATE TABLE grog_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            source TEXT NOT NULL
                CHECK (source IN ('bisque_scrap', 'glaze_scrap',
                    'purchased', 'waster')),
            fired_cone INTEGER NOT NULL
                CHECK (fired_cone BETWEEN 1 AND 14),
            input_kg_tenths INTEGER NOT NULL
                CHECK (input_kg_tenths BETWEEN 10 AND 50000),
            crusher TEXT NOT NULL
                CHECK (crusher IN ('hammer', 'jaw', 'roller',
                    'hand', 'none')),
            food_safe INTEGER NOT NULL DEFAULT 0
                CHECK (food_safe IN (0, 1)),
            graded_kg_tenths INTEGER NOT NULL DEFAULT 0
                CHECK (graded_kg_tenths >= 0),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'graded', 'depleted',
                    'retired')),
            acquired_on TEXT,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE grog_grades (
            id INTEGER PRIMARY KEY,
            grog_batch_id INTEGER NOT NULL REFERENCES grog_batches(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            mesh TEXT NOT NULL
                CHECK (mesh IN ('coarse', 'medium', 'fine', 'dust')),
            kg_tenths INTEGER NOT NULL CHECK (kg_tenths > 0),
            graded_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE grog_issues (
            id INTEGER PRIMARY KEY,
            grog_batch_id INTEGER NOT NULL REFERENCES grog_batches(id),
            mesh TEXT NOT NULL
                CHECK (mesh IN ('coarse', 'medium', 'fine', 'dust')),
            kg_tenths INTEGER NOT NULL CHECK (kg_tenths > 0),
            purpose TEXT NOT NULL
                CHECK (purpose IN ('body_blend', 'sculpture',
                    'raku', 'tiles')),
            issued_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
    ],
]

SCHEMA_VERSION = len(MIGRATIONS)

TABLES = frozenset(
    {
        "audit_log",
        "members",
        "clays",
        "invoices",
        "invoice_lines",
        "payments",
        "glazes",
        "glaze_ingredients",
        "pieces",
        "piece_events",
        "kilns",
        "schedules",
        "schedule_segments",
        "loads",
        "load_items",
        "firings",
        "firing_faults",
        "resources",
        "bookings",
        "passes",
        "shelves",
        "shelf_rentals",
        "shelf_pieces",
        "commissions",
        "commission_pieces",
        "materials",
        "material_movements",
        "reclaim_batches",
        "reclaim_contributions",
        "reclaim_uses",
        "maintenance_tasks",
        "safety_checks",
        "venues",
        "consignments",
        "retail_sales",
        "test_tiles",
        "tile_defects",
        "exhibitions",
        "exhibition_entries",
        "firing_readings",
        "cone_packs",
        "furniture",
        "furniture_uses",
        "membership_plans",
        "memberships",
        "membership_freezes",
        "membership_charges",
        "glaze_buckets",
        "bucket_events",
        "cost_sheets",
        "gift_cards",
        "gift_card_events",
        "chemical_register",
        "cleaning_logs",
        "waitlist_entries",
        "supplier_deliveries",
        "material_lots",
        "delivery_lines",
        "stocktake_sessions",
        "stocktake_lines",
        "external_firing_jobs",
        "external_firing_events",
        "shipments",
        "shipment_pieces",
        "shipment_packing",
        "shipment_events",
        "repair_jobs",
        "repair_materials",
        "repair_events",
        "quality_inspections",
        "quality_flaws",
        "firing_energy",
        "meter_readings",
        "energy_allocations",
        "ware_sets",
        "ware_set_targets",
        "ware_set_items",
        "studio_tools",
        "tool_loans",
        "wholesale_accounts",
        "wholesale_orders",
        "wholesale_order_items",
        "wholesale_invoices",
        "wholesale_payments",
        "waste_drums",
        "waste_additions",
        "waste_inspections",
        "waste_manifests",
        "waste_manifest_drums",
        "courses",
        "course_sessions",
        "course_enrollments",
        "course_attendance",
        "plaster_molds",
        "slip_batches",
        "casting_pours",
        "casting_defects",
        "layaway_plans",
        "layaway_installments",
        "layaway_payments",
        "residencies",
        "residency_periods",
        "residency_damage",
        "clay_batches",
        "lab_tests",
        "credit_packs",
        "credit_ledger",
        "operator_certs",
        "cert_events",
        "cert_practice",
        "damage_claims",
        "claim_events",
        "access_fobs",
        "fob_zones",
        "access_events",
        "ware_returns",
        "mentorships",
        "mentorship_milestones",
        "mentorship_periods",
        "mentorship_hours",
        "mentorship_reviews",
        "private_parties",
        "party_addons",
        "party_staff",
        "party_events",
        "provenance_records",
        "provenance_events",
        "provenance_appraisals",
        "volunteers",
        "volunteer_shifts",
        "volunteer_signups",
        "volunteer_credit_ledger",
        "oxide_profiles",
        "oxide_profile_oxides",
        "glaze_analyses",
        "glaze_analysis_oxides",
        "kiln_element_zones",
        "element_readings",
        "queue_entries",
        "queue_events",
        "abandoned_cases",
        "abandoned_events",
        "auctions",
        "auction_bids",
        "auction_events",
        "colour_targets",
        "colour_readings",
        "blend_experiments",
        "blend_points",
        "clay_blends",
        "clay_blend_components",
        "clay_blend_batches",
        "clay_blend_draws",
        "damp_boxes",
        "damp_placements",
        "damp_readings",
        "damp_events",
        "catalogue_shoots",
        "catalogue_photos",
        "catalogue_listings",
        "catalogue_listing_events",
        "watch_shifts",
        "watch_checkins",
        "lining_inspections",
        "relining_projects",
        "relining_events",
        "decoration_sessions",
        "decoration_steps",
        "stoke_events",
        "thermocouples",
        "calibrations",
        "assembly_jobs",
        "production_runs",
        "production_entries",
        "decal_applications",
        "decals",
        "fuel_events",
        "fuel_tanks",
        "bat_assignments",
        "bat_inspections",
        "ware_bats",
        "raku_sessions",
        "raku_pieces",
        "wild_clay_batches",
        "wild_clay_steps",
        "wild_clay_tests",
        "wild_clay_draws",
        "extruder_dies",
        "extrusion_runs",
        "slab_rollers",
        "slab_runs",
        "slab_roller_services",
        "ball_mills",
        "milling_runs",
        "ball_mill_services",
        "ash_batches",
        "ash_wash_cycles",
        "ash_draws",
        "ash_melt_tests",
        "sig_batches",
        "sig_siphons",
        "sig_draws",
        "sig_burnish_tests",
        "soda_sessions",
        "soda_introductions",
        "soda_results",
        "soda_inspections",
        "spray_booths",
        "spray_sessions",
        "spray_filter_changes",
        "wedge_stations",
        "wedge_sessions",
        "wedge_surface_renewals",
        "wash_batches",
        "wash_applications",
        "wash_inspections",
        "hand_forms",
        "form_sessions",
        "form_services",
        "trim_chucks",
        "trim_sessions",
        "trim_services",
        "pit_sites",
        "pit_firings",
        "pit_cleanings",
        "filter_presses",
        "press_cycles",
        "press_services",
        "pugmills",
        "pug_runs",
        "pug_services",
        "blungers",
        "blunge_batches",
        "blunger_services",
        "sieves",
        "sieve_runs",
        "sieve_services",
        "clay_traps",
        "trap_inspections",
        "trap_cleanings",
        "saggars",
        "saggar_firings",
        "saggar_repairs",
        "grog_batches",
        "grog_grades",
        "grog_issues",
    }
)
