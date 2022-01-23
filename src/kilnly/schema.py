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
    }
)
