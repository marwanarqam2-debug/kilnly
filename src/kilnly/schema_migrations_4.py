"""Schema migrations v67-v88 (append-only; never edit shipped DDL)."""

from __future__ import annotations

MIGRATIONS_4: list[list[str]] = [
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
    # v89: accounting periods and their close snapshots.
    [
        """
        CREATE TABLE accounting_periods (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'closed')),
            closed_on TEXT,
            closed_by TEXT NOT NULL DEFAULT '',
            reopen_count INTEGER NOT NULL DEFAULT 0
                CHECK (reopen_count >= 0),
            last_reopened_on TEXT,
            last_reopen_reason TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (ends_on >= starts_on)
        )
        """,
        """
        CREATE TABLE period_snapshots (
            id INTEGER PRIMARY KEY,
            period_id INTEGER NOT NULL REFERENCES accounting_periods(id),
            invoiced_cents INTEGER NOT NULL CHECK (invoiced_cents >= 0),
            collected_cents INTEGER NOT NULL CHECK (collected_cents >= 0),
            retail_cents INTEGER NOT NULL CHECK (retail_cents >= 0),
            gift_card_liability_cents INTEGER NOT NULL
                CHECK (gift_card_liability_cents >= 0),
            receivables_cents INTEGER NOT NULL
                CHECK (receivables_cents >= 0),
            invoice_count INTEGER NOT NULL CHECK (invoice_count >= 0),
            payment_count INTEGER NOT NULL CHECK (payment_count >= 0),
            retail_count INTEGER NOT NULL CHECK (retail_count >= 0),
            warnings_count INTEGER NOT NULL DEFAULT 0
                CHECK (warnings_count >= 0),
            captured_on TEXT NOT NULL,
            captured_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ],
]
