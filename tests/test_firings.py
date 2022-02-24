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
    seed_schedule,
)

from kilnly import cli, firings, kilns, loads, pieces
from kilnly.errors import ConflictError, TransitionError, ValidationError


class FiringTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        seed_member(self.store)
        seed_clay(self.store)
        seed_glaze(self.store)
        seed_kiln(self.store)
        seed_schedule(self.store)
        seed_bisque_schedule(self.store)

    def tearDown(self):
        self.store.close()

    def _ready_bisque_load(self, code="L1", piece="P1"):
        seed_drying_piece(self.store, code=piece)
        loads.add_load(
            self.store, ACTOR, code=code, kiln_ref="K1", schedule_ref="BISQUE04"
        )
        loads.add_piece(self.store, ACTOR, code, piece_ref=piece, on="2026-03-06")
        loads.mark_ready(self.store, ACTOR, code)

    def test_bisque_firing_advances_pieces(self):
        self._ready_bisque_load()
        firing = firings.start_firing(
            self.store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
        )
        self.assertEqual(firing["status"], "firing")
        self.assertEqual(loads.get_load(self.store, "L1")["status"], "firing")
        with self.assertRaises(TransitionError):
            firings.add_fault(self.store, ACTOR, "F1", kind="cracking")
        firings.begin_cooling(self.store, ACTOR, "F1")
        with self.assertRaises(ValidationError):
            firings.complete_firing(self.store, ACTOR, "F1", witness_cone="")
        firing = firings.complete_firing(
            self.store,
            ACTOR,
            "F1",
            witness_cone="04",
            peak_c=1062,
            finished_on="2026-03-08",
        )
        self.assertEqual(firing["status"], "completed")
        self.assertEqual(firing["advanced"], 1)
        self.assertEqual(firing["witness"]["verdict"], "on_target")
        self.assertEqual(pieces.get_piece(self.store, "P1")["status"], "bisque_fired")
        self.assertEqual(loads.get_load(self.store, "L1")["status"], "fired")

    def test_glaze_firing_and_witness_verdicts(self):
        seed_glazed_piece(self.store, code="P1")
        loads.add_load(
            self.store, ACTOR, code="G1", kiln_ref="K1", schedule_ref="GLAZE6"
        )
        loads.add_piece(self.store, ACTOR, "G1", piece_ref="P1", on="2026-03-12")
        loads.mark_ready(self.store, ACTOR, "G1")
        firings.start_firing(
            self.store, ACTOR, code="F1", load_ref="G1", started_on="2026-03-13"
        )
        firing = firings.complete_firing(
            self.store,
            ACTOR,
            "F1",
            witness_cone="4",
            finished_on="2026-03-14",
        )
        self.assertEqual(firing["witness"]["verdict"], "underfired")
        self.assertEqual(firing["witness"]["cone_difference"], -2)
        self.assertEqual(pieces.get_piece(self.store, "P1")["status"], "glaze_fired")
        self.assertEqual(firings.witness_assessment("6", "8")["verdict"], "overfired")
        self.assertEqual(
            firings.witness_assessment("6", "5")["verdict"], "within_one_cone"
        )
        self.assertEqual(firings.witness_assessment("6", None)["verdict"], "unrecorded")

    def test_one_firing_per_kiln_and_maintenance_block(self):
        self._ready_bisque_load(code="L1", piece="P1")
        self._ready_bisque_load(code="L2", piece="P2")
        firings.start_firing(
            self.store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
        )
        with self.assertRaises(ConflictError):
            firings.start_firing(
                self.store, ACTOR, code="F2", load_ref="L2", started_on="2026-03-07"
            )
        # A planned (not ready) load cannot be fired.
        loads.add_load(
            self.store, ACTOR, code="L3", kiln_ref="K1", schedule_ref="BISQUE04"
        )
        with self.assertRaises(TransitionError):
            firings.start_firing(self.store, ACTOR, code="F3", load_ref="L3")
        firings.end_firing_early(
            self.store,
            ACTOR,
            "F1",
            outcome="failed",
            finished_on="2026-03-07",
            notes="element burnout",
        )
        # Failed firing returns the load to ready; ware is unchanged.
        self.assertEqual(loads.get_load(self.store, "L1")["status"], "ready")
        self.assertEqual(pieces.get_piece(self.store, "P1")["status"], "drying")
        # Kiln in maintenance cannot start the retry.
        kilns.change_status(self.store, ACTOR, "K1", "maintenance")
        with self.assertRaises(TransitionError):
            firings.start_firing(self.store, ACTOR, code="F4", load_ref="L1")
        kilns.change_status(self.store, ACTOR, "K1", "activate")
        firing = firings.start_firing(
            self.store, ACTOR, code="F4", load_ref="L1", started_on="2026-03-09"
        )
        self.assertEqual(firing["status"], "firing")
        firings.end_firing_early(
            self.store, ACTOR, "F4", outcome="aborted", finished_on="2026-03-09"
        )
        stats = firings.kiln_stats(self.store, "K1")
        self.assertEqual(stats["by_status"], {"failed": 1, "aborted": 1})

    def test_faults_and_ruined_piece(self):
        self._ready_bisque_load()
        seed_drying_piece(self.store, code="P9")
        firings.start_firing(
            self.store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
        )
        firings.complete_firing(
            self.store,
            ACTOR,
            "F1",
            witness_cone="03",
            finished_on="2026-03-08",
        )
        with self.assertRaises(ValidationError):
            firings.add_fault(self.store, ACTOR, "F1", kind="cracking", piece_ref="P9")
        firing = firings.add_fault(
            self.store,
            ACTOR,
            "F1",
            kind="bloating",
            severity="ruined",
            piece_ref="P1",
            note="bloated base",
            on="2026-03-08",
        )
        self.assertEqual(len(firing["faults"]), 1)
        self.assertEqual(pieces.get_piece(self.store, "P1")["status"], "broken")
        firing = firings.add_fault(
            self.store, ACTOR, "F1", kind="overfire", severity="major"
        )
        self.assertEqual(len(firing["faults"]), 2)
        stats = firings.kiln_stats(self.store, "K1")
        self.assertEqual(stats["completed"], 1)
        self.assertEqual(stats["ruined_pieces"], 1)
        self.assertEqual(stats["faults_per_completed"], 2.0)
        self.assertEqual(len(firings.list_firings(self.store, status="completed")), 1)

    def test_firing_cli(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "studio.db")
            base = ["--db", db, "--actor", "desk"]
            for argv in (
                ["init"],
                ["member", "add", "M1", "--name", "Maya"],
                [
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
                ],
                ["kiln", "add", "K1", "--name", "Main", "--power-watts", "7000"],
                [
                    "schedule",
                    "add",
                    "B04",
                    "--name",
                    "Bisque",
                    "--cone",
                    "04",
                    "--kind",
                    "bisque",
                ],
                [
                    "schedule",
                    "add-segment",
                    "B04",
                    "--ramp",
                    "100",
                    "--target",
                    "1060",
                    "--hold",
                    "10",
                ],
                ["schedule", "activate", "B04"],
                [
                    "piece",
                    "add",
                    "P1",
                    "--member",
                    "M1",
                    "--clay",
                    "STONE6",
                    "--on",
                    "2026-03-01",
                ],
                ["piece", "dry", "P1", "--on", "2026-03-02"],
                ["load", "add", "L1", "--kiln", "K1", "--schedule", "B04"],
                ["load", "add-piece", "L1", "--piece", "P1", "--on", "2026-03-06"],
                ["load", "ready", "L1"],
                ["firing", "start", "F1", "--load", "L1", "--on", "2026-03-07"],
                ["firing", "cooling", "F1"],
                [
                    "firing",
                    "complete",
                    "F1",
                    "--witness-cone",
                    "04",
                    "--peak",
                    "1062",
                    "--on",
                    "2026-03-08",
                ],
                [
                    "firing",
                    "add-fault",
                    "F1",
                    "--kind",
                    "pinholing",
                    "--piece",
                    "P1",
                ],
            ):
                self.assertEqual(cli.main(base + argv), 0, argv)
            self.assertEqual(cli.main(["--db", db, "firing", "show", "F1"]), 0)
            self.assertEqual(cli.main(["--db", db, "firing", "list"]), 0)
            self.assertEqual(
                cli.main(["--db", db, "firing", "stats", "--kiln", "K1"]), 0
            )


if __name__ == "__main__":
    unittest.main()
