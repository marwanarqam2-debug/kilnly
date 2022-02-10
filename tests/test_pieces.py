import unittest

from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_member,
    seed_piece,
)

from kilnly import members, pieces
from kilnly.errors import (
    CompatibilityError,
    ConflictError,
    TransitionError,
    ValidationError,
)


class PieceLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        seed_member(self.store)
        seed_clay(self.store)
        seed_glaze(self.store)

    def tearDown(self):
        self.store.close()

    def test_full_lifecycle_to_sold(self):
        seed_piece(self.store)
        pieces.advance(self.store, ACTOR, "P1", "trim", on="2026-03-03")
        piece = pieces.advance(self.store, ACTOR, "P1", "dry", on="2026-03-03")
        # 6mm walls: 2 + 6//5 = 3 drying days.
        self.assertEqual(piece["bisque_ready_on"], "2026-03-06")
        with self.assertRaises(TransitionError):
            pieces.advance(self.store, ACTOR, "P1", "bisque", on="2026-03-05")
        pieces.advance(self.store, ACTOR, "P1", "bisque", on="2026-03-06")
        piece = pieces.advance(
            self.store,
            ACTOR,
            "P1",
            "glaze",
            glaze_ref="TENMOKU",
            on="2026-03-07",
        )
        self.assertEqual(piece["glaze_code"], "TENMOKU")
        pieces.advance(self.store, ACTOR, "P1", "glaze-fire", on="2026-03-09")
        pieces.advance(
            self.store,
            ACTOR,
            "P1",
            "finish",
            price_cents=4500,
            on="2026-03-10",
        )
        piece = pieces.advance(
            self.store,
            ACTOR,
            "P1",
            "sell",
            buyer="Gallery walk-in",
            on="2026-03-12",
        )
        self.assertEqual(piece["status"], "sold")
        self.assertEqual(piece["sold_price_cents"], 4500)
        history = pieces.piece_history(self.store, "P1")
        self.assertEqual(
            [event["to_status"] for event in history],
            [
                "thrown",
                "trimmed",
                "drying",
                "bisque_fired",
                "glazed",
                "glaze_fired",
                "finished",
                "sold",
            ],
        )
        with self.assertRaises(TransitionError):
            pieces.advance(self.store, ACTOR, "P1", "break")

    def test_trim_window_and_thickness_drying(self):
        seed_piece(self.store, code="THICK", thickness_mm=20)
        with self.assertRaises(TransitionError):
            pieces.advance(self.store, ACTOR, "THICK", "trim", on="2026-03-20")
        piece = pieces.advance(self.store, ACTOR, "THICK", "dry", on="2026-03-20")
        # 20mm walls: 2 + 4 = 6 drying days.
        self.assertEqual(piece["bisque_ready_on"], "2026-03-26")
        report = pieces.drying_report(self.store, on="2026-03-24")
        self.assertFalse(report[0]["ready"])
        report = pieces.drying_report(self.store, on="2026-03-26")
        self.assertTrue(report[0]["ready"])

    def test_glaze_rules(self):
        seed_glaze(self.store, code="LEADRED", name="Lead red", food_safe=False)
        seed_piece(self.store)
        pieces.advance(self.store, ACTOR, "P1", "dry", on="2026-03-02")
        pieces.advance(self.store, ACTOR, "P1", "bisque", on="2026-03-06")
        # Food ware refuses a non-food-safe glaze.
        with self.assertRaises(CompatibilityError):
            pieces.advance(self.store, ACTOR, "P1", "glaze", glaze_ref="LEADRED")
        with self.assertRaises(ValidationError):
            pieces.advance(self.store, ACTOR, "P1", "glaze")

    def test_break_and_reclaim(self):
        seed_piece(self.store, code="WET")
        piece = pieces.advance(self.store, ACTOR, "WET", "reclaim")
        self.assertEqual(piece["status"], "reclaimed")
        seed_piece(self.store, code="DRY")
        pieces.advance(self.store, ACTOR, "DRY", "dry", on="2026-03-02")
        pieces.advance(self.store, ACTOR, "DRY", "bisque", on="2026-03-06")
        with self.assertRaises(TransitionError):
            pieces.advance(self.store, ACTOR, "DRY", "reclaim")
        piece = pieces.advance(
            self.store, ACTOR, "DRY", "break", note="cracked in bisque"
        )
        self.assertEqual(piece["status"], "broken")

    def test_creation_rules(self):
        members.change_status(self.store, ACTOR, "M1", "suspend")
        with self.assertRaises(TransitionError):
            seed_piece(self.store)
        members.change_status(self.store, ACTOR, "M1", "reactivate")
        with self.assertRaises(ValidationError):
            seed_piece(self.store, thickness_mm=100)
        seed_piece(self.store)
        with self.assertRaises(ConflictError):
            seed_piece(self.store)
        self.assertEqual(len(pieces.list_pieces(self.store, status="thrown")), 1)
        self.assertEqual(len(pieces.list_pieces(self.store, member_ref="M1")), 1)
        self.assertEqual(len(pieces.list_pieces(self.store, clay_ref="STONE6")), 1)
        with self.assertRaises(TransitionError):
            pieces.advance(self.store, ACTOR, "P1", "dance")


class PieceCliTests(unittest.TestCase):
    def test_piece_commands(self):
        import tempfile
        from pathlib import Path

        from kilnly.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "p.db")

            def run(*argv):
                return main(["--db", db, "--actor", ACTOR, *argv])

            run("member", "add", "M1", "--name", "Maya")
            run(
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
            )
            self.assertEqual(
                run(
                    "piece",
                    "add",
                    "P1",
                    "--member",
                    "M1",
                    "--clay",
                    "STONE6",
                    "--food",
                    "--on",
                    "2026-03-01",
                ),
                0,
            )
            self.assertEqual(run("piece", "trim", "P1", "--on", "2026-03-02"), 0)
            self.assertEqual(run("piece", "dry", "P1", "--on", "2026-03-02"), 0)
            self.assertEqual(run("piece", "drying", "--on", "2026-03-04"), 0)
            self.assertEqual(run("piece", "show", "P1"), 0)
            self.assertEqual(run("piece", "list", "--status", "drying"), 0)
            self.assertEqual(run("piece", "history", "P1"), 0)
            # Too early to bisque: negative answer.
            self.assertEqual(run("piece", "bisque", "P1", "--on", "2026-03-03"), 1)
