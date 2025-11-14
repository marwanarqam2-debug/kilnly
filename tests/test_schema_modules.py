"""Schema parts concatenate to the full append-only migration chain."""

import unittest

from kilnly.schema import MIGRATIONS, SCHEMA_VERSION, TABLES
from kilnly.schema_migrations_1 import MIGRATIONS_1
from kilnly.schema_migrations_2 import MIGRATIONS_2
from kilnly.schema_migrations_3 import MIGRATIONS_3
from kilnly.schema_migrations_4 import MIGRATIONS_4

PARTS = [MIGRATIONS_1, MIGRATIONS_2, MIGRATIONS_3, MIGRATIONS_4]


class SchemaModulesTest(unittest.TestCase):
    def test_parts_concatenate_in_order(self) -> None:
        joined = [m for part in PARTS for m in part]
        self.assertEqual(joined, MIGRATIONS)
        self.assertEqual(SCHEMA_VERSION, len(MIGRATIONS))
        for part in PARTS:
            self.assertTrue(part)
            for migration in part:
                self.assertTrue(migration)

    def test_tables_cover_migrations(self) -> None:
        self.assertGreater(len(TABLES), 200)
        self.assertIn("audit_log", TABLES)


if __name__ == "__main__":
    unittest.main()
