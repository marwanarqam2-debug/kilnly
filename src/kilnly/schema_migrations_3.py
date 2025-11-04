"""Schema migrations v45-v66 (append-only; never edit shipped DDL)."""

from __future__ import annotations

MIGRATIONS_3: list[list[str]] = [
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
]
