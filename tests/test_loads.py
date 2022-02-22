import unittest

from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_drying_piece,
    seed_glaze,
    seed_glazed_piece,
    seed_kiln,
    seed_member,
    seed_piece,
    seed_schedule,
)

from kilnly import billing, cli, loads, pieces
from kilnly.errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)


class LoadTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        seed_member(self.store)
        seed_member(self.store, code="M2", name="Omar Clay")
        seed_clay(self.store)
        seed_glaze(self.store)
        seed_kiln(self.store)
        seed_schedule(self.store)
        seed_bisque_schedule(self.store)

    def tearDown(self):
        self.store.close()

    def test_bisque_load_packing_and_fees(self):
        seed_drying_piece(self.store, code="P1")
        seed_drying_piece(self.store, code="P2", member_ref="M2")
        load = loads.add_load(
            self.store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04"
        )
        self.assertEqual(load["status"], "planned")
        # Still drying on 2026-03-03 (6mm walls need 3 days from 03-02).
        with self.assertRaises(TransitionError):
            loads.add_piece(
                self.store, ACTOR, "L1", piece_ref="P1", shelf_no=1, on="2026-03-03"
            )
        load = loads.add_piece(
            self.store, ACTOR, "L1", piece_ref="P1", shelf_no=1, on="2026-03-06"
        )
        load = loads.add_piece(
            self.store, ACTOR, "L1", piece_ref="P2", shelf_no=2, on="2026-03-06"
        )
        self.assertEqual(load["piece_count"], 2)
        self.assertGreater(load["total_fee_cents"], 600)
        report = loads.packing_report(self.store, "L1")
        self.assertEqual(len(report["members"]), 2)
        self.assertEqual(report["shelves"][0]["piece_count"], 1)
        self.assertTrue(any("empty" in w for w in report["warnings"]))
        load = loads.mark_ready(self.store, ACTOR, "L1")
        self.assertEqual(load["status"], "ready")
        with self.assertRaises(TransitionError):
            loads.add_piece(self.store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")

    def test_glaze_load_cone_and_stage_rules(self):
        seed_glazed_piece(self.store, code="P1")
        seed_drying_piece(self.store, code="P2")
        loads.add_load(
            self.store, ACTOR, code="G1", kiln_ref="K1", schedule_ref="GLAZE6"
        )
        # Drying ware cannot join a glaze load.
        with self.assertRaises(TransitionError):
            loads.add_piece(self.store, ACTOR, "G1", piece_ref="P2", on="2026-03-12")
        load = loads.add_piece(self.store, ACTOR, "G1", piece_ref="P1", on="2026-03-12")
        self.assertEqual(
            load["items"][0]["fee_cents"],
            loads.firing_fee_cents(pieces.get_piece(self.store, "P1"), "glaze"),
        )
        # The same piece cannot be packed into a second open load.
        loads.add_load(
            self.store, ACTOR, code="G2", kiln_ref="K1", schedule_ref="GLAZE6"
        )
        with self.assertRaises(ConflictError):
            loads.add_piece(self.store, ACTOR, "G2", piece_ref="P1", on="2026-03-12")
        # Cancelling the first load frees the piece.
        loads.cancel_load(self.store, ACTOR, "G1")
        load = loads.add_piece(self.store, ACTOR, "G2", piece_ref="P1", on="2026-03-12")
        self.assertEqual(load["piece_count"], 1)
        with self.assertRaises(TransitionError):
            loads.cancel_load(self.store, ACTOR, "G1")

    def test_shelf_packing_limits(self):
        loads.add_load(
            self.store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04"
        )
        # Too tall for one 162mm layer, too wide for a 500mm shelf.
        seed_drying_piece(self.store, code="TALL", height_mm=200)
        with self.assertRaises(CompatibilityError):
            loads.add_piece(self.store, ACTOR, "L1", piece_ref="TALL", on="2026-03-06")
        seed_drying_piece(self.store, code="WIDE", diameter_mm=490)
        with self.assertRaises(CompatibilityError):
            loads.add_piece(self.store, ACTOR, "L1", piece_ref="WIDE", on="2026-03-06")
        seed_drying_piece(self.store, code="P1")
        with self.assertRaises(ValidationError):
            loads.add_piece(
                self.store, ACTOR, "L1", piece_ref="P1", shelf_no=9, on="2026-03-06"
            )
        # Fill shelf 1 with wide plates until the area budget refuses.
        for index in range(6):
            seed_drying_piece(
                self.store, code=f"PL{index}", diameter_mm=200, height_mm=30
            )
        packed = 0
        for index in range(6):
            try:
                loads.add_piece(
                    self.store,
                    ACTOR,
                    "L1",
                    piece_ref=f"PL{index}",
                    shelf_no=1,
                    on="2026-03-06",
                )
                packed += 1
            except ConflictError:
                break
        self.assertLess(packed, 6)
        self.assertGreaterEqual(packed, 3)

    def test_cone_mismatch_refused(self):
        # A cone-10 clay in a cone-6 glaze load would stay porous.
        seed_clay(
            self.store,
            code="PORC10",
            name="Porcelain",
            cone_min="9",
            cone_max="10",
        )
        seed_glaze(
            self.store, code="CEL10", name="Celadon", cone_min="9", cone_max="10"
        )
        seed_piece(self.store, code="PX", clay_ref="PORC10")
        pieces.advance(self.store, ACTOR, "PX", "dry", on="2026-03-02")
        pieces.advance(self.store, ACTOR, "PX", "bisque", on="2026-03-10")
        pieces.advance(
            self.store, ACTOR, "PX", "glaze", glaze_ref="CEL10", on="2026-03-11"
        )
        loads.add_load(
            self.store, ACTOR, code="G1", kiln_ref="K1", schedule_ref="GLAZE6"
        )
        with self.assertRaises(CompatibilityError):
            loads.add_piece(self.store, ACTOR, "G1", piece_ref="PX", on="2026-03-12")

    def test_invoice_fees_once_only(self):
        seed_drying_piece(self.store, code="P1")
        seed_drying_piece(self.store, code="P2", member_ref="M2")
        loads.add_load(
            self.store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04"
        )
        loads.add_piece(self.store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
        loads.add_piece(
            self.store, ACTOR, "L1", piece_ref="P2", shelf_no=2, on="2026-03-06"
        )
        with self.assertRaises(TransitionError):
            loads.invoice_fees(self.store, ACTOR, "L1")
        loads.mark_ready(self.store, ACTOR, "L1")
        invoices = loads.invoice_fees(self.store, ACTOR, "L1")
        self.assertEqual(len(invoices), 2)
        self.assertTrue(all(i["total_cents"] > 0 for i in invoices))
        with self.assertRaises(ConflictError):
            loads.invoice_fees(self.store, ACTOR, "L1")
        # The failed retry left no orphan drafts.
        self.assertEqual(len(billing.list_invoices(self.store)), 2)

    def test_remove_and_empty_ready(self):
        seed_drying_piece(self.store, code="P1")
        loads.add_load(
            self.store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04"
        )
        with self.assertRaises(TransitionError):
            loads.mark_ready(self.store, ACTOR, "L1")
        loads.add_piece(self.store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
        load = loads.remove_piece(self.store, ACTOR, "L1", piece_ref="P1")
        self.assertEqual(load["piece_count"], 0)
        with self.assertRaises(NotFoundError):
            loads.remove_piece(self.store, ACTOR, "L1", piece_ref="P1")
        self.assertEqual(len(loads.list_loads(self.store, kiln_ref="K1")), 1)
        with self.assertRaises(ConflictError):
            loads.add_load(
                self.store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04"
            )

    def test_load_cli(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "studio.db")
            base = ["--db", db, "--actor", "desk"]
            self.assertEqual(cli.main(base + ["init"]), 0)
            self.assertEqual(
                cli.main(base + ["member", "add", "M1", "--name", "Maya"]), 0
            )
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "clay",
                        "add",
                        "STONE6",
                        "--name",
                        "Stoneware",
                        "--cone-min",
                        "5",
                        "--cone-max",
                        "6",
                        "--shrinkage",
                        "12.5",
                        "--absorption",
                        "1.5",
                    ]
                ),
                0,
            )
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "kiln",
                        "add",
                        "K1",
                        "--name",
                        "Main",
                        "--power-watts",
                        "7000",
                    ]
                ),
                0,
            )
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "schedule",
                        "add",
                        "B04",
                        "--name",
                        "Bisque",
                        "--cone",
                        "04",
                        "--kind",
                        "bisque",
                    ]
                ),
                0,
            )
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "schedule",
                        "add-segment",
                        "B04",
                        "--ramp",
                        "100",
                        "--target",
                        "1060",
                        "--hold",
                        "10",
                    ]
                ),
                0,
            )
            self.assertEqual(cli.main(base + ["schedule", "activate", "B04"]), 0)
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "piece",
                        "add",
                        "P1",
                        "--member",
                        "M1",
                        "--clay",
                        "STONE6",
                        "--on",
                        "2026-03-01",
                    ]
                ),
                0,
            )
            self.assertEqual(
                cli.main(base + ["piece", "dry", "P1", "--on", "2026-03-02"]), 0
            )
            self.assertEqual(
                cli.main(
                    base + ["load", "add", "L1", "--kiln", "K1", "--schedule", "B04"]
                ),
                0,
            )
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "load",
                        "add-piece",
                        "L1",
                        "--piece",
                        "P1",
                        "--on",
                        "2026-03-06",
                    ]
                ),
                0,
            )
            self.assertEqual(cli.main(base + ["load", "packing", "L1"]), 0)
            self.assertEqual(cli.main(base + ["load", "ready", "L1"]), 0)
            self.assertEqual(cli.main(base + ["load", "invoice-fees", "L1"]), 0)
            self.assertEqual(cli.main(["--db", db, "load", "list"]), 0)
            # Read-only load commands need no actor.
            self.assertEqual(cli.main(["--db", db, "load", "show", "L1"]), 0)


if __name__ == "__main__":
    unittest.main()
