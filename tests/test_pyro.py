import os
import tempfile
import unittest

from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_glazed_piece,
    seed_kiln,
    seed_member,
    seed_schedule,
)

from kilnly import cli, firings, loads, pyro, schedules
from kilnly.errors import CompatibilityError, TransitionError, ValidationError


class PyroTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        seed_member(self.store)
        seed_clay(self.store)
        seed_glaze(self.store)
        seed_kiln(self.store)
        seed_schedule(self.store)
        seed_glazed_piece(self.store, code="P1")
        loads.add_load(
            self.store, ACTOR, code="G1", kiln_ref="K1", schedule_ref="GLAZE6"
        )
        loads.add_piece(self.store, ACTOR, "G1", piece_ref="P1", on="2026-03-12")
        loads.mark_ready(self.store, ACTOR, "G1")
        firings.start_firing(
            self.store, ACTOR, code="F1", load_ref="G1", started_on="2026-03-13"
        )

    def tearDown(self):
        self.store.close()

    def test_expected_temp_replays_schedule(self):
        segments = schedules.get_schedule(self.store, "GLAZE6")["segments"]
        self.assertEqual(pyro.expected_temp_c(segments, 0), 25)
        self.assertEqual(pyro.expected_temp_c(segments, 60), 105)
        # Inside the candling hold at 120C.
        self.assertEqual(pyro.expected_temp_c(segments, 90), 120)
        # Long past the end the reference stays at the peak.
        self.assertEqual(pyro.expected_temp_c(segments, 5000), 1222)
        with self.assertRaises(ValidationError):
            pyro.expected_temp_c(segments, -1)

    def test_reading_plausibility_rules(self):
        reading = pyro.add_reading(
            self.store, ACTOR, "F1", elapsed_minutes=60, temp_c=110
        )
        self.assertEqual(reading["zone"], "middle")
        # Duplicate zone/minute is a conflict.
        with self.assertRaises(Exception) as ctx:
            pyro.add_reading(self.store, ACTOR, "F1", elapsed_minutes=60, temp_c=111)
        self.assertEqual(ctx.exception.exit_code, 1)
        # An impossible jump from the neighbouring reading is refused.
        with self.assertRaises(CompatibilityError):
            pyro.add_reading(self.store, ACTOR, "F1", elapsed_minutes=70, temp_c=900)
        # Hotter than the kiln's rated cone allows is a sensor fault.
        with self.assertRaises(CompatibilityError):
            pyro.add_reading(self.store, ACTOR, "F1", elapsed_minutes=600, temp_c=1400)
        with self.assertRaises(ValidationError):
            pyro.add_reading(self.store, ACTOR, "F1", elapsed_minutes=-5, temp_c=100)
        with self.assertRaises(ValidationError):
            pyro.add_reading(
                self.store, ACTOR, "F1", elapsed_minutes=10, temp_c=100, zone="roof"
            )
        rows = pyro.list_readings(self.store, "F1", zone="middle")
        self.assertEqual(len(rows), 1)
        self.assertEqual(pyro.list_readings(self.store, "F1", zone="top"), [])

    def test_readings_stop_when_firing_ends(self):
        pyro.add_reading(self.store, ACTOR, "F1", elapsed_minutes=60, temp_c=110)
        firings.begin_cooling(self.store, ACTOR, "F1")
        # Cooling is still live: the kiln is still measurable.
        pyro.add_reading(self.store, ACTOR, "F1", elapsed_minutes=700, temp_c=900)
        firings.complete_firing(
            self.store, ACTOR, "F1", witness_cone="6", finished_on="2026-03-14"
        )
        with self.assertRaises(TransitionError):
            pyro.add_reading(self.store, ACTOR, "F1", elapsed_minutes=800, temp_c=500)

    def test_curve_verdicts(self):
        report = pyro.curve_report(self.store, "F1")
        self.assertEqual(report["verdict"], "no_readings")
        self.assertIsNone(report["peak_c"])
        # On-schedule middle readings.
        pyro.add_reading(self.store, ACTOR, "F1", elapsed_minutes=60, temp_c=108)
        pyro.add_reading(self.store, ACTOR, "F1", elapsed_minutes=300, temp_c=620)
        report = pyro.curve_report(self.store, "F1")
        self.assertEqual(report["verdict"], "on_schedule")
        self.assertEqual(report["zones"]["middle"]["readings"], 2)
        self.assertEqual(report["peak_zone"], "middle")

    def test_curve_running_hot_and_uneven(self):
        # Top zone far above prescription, bottom far below: uneven.
        pyro.add_reading(
            self.store, ACTOR, "F1", elapsed_minutes=300, temp_c=800, zone="top"
        )
        pyro.add_reading(
            self.store, ACTOR, "F1", elapsed_minutes=300, temp_c=450, zone="bottom"
        )
        report = pyro.curve_report(self.store, "F1")
        self.assertEqual(report["verdict"], "uneven")
        self.assertGreater(report["zone_spread_c"], 40)

    def test_curve_stall_detection(self):
        pyro.add_reading(self.store, ACTOR, "F1", elapsed_minutes=200, temp_c=400)
        pyro.add_reading(self.store, ACTOR, "F1", elapsed_minutes=260, temp_c=360)
        report = pyro.curve_report(self.store, "F1")
        self.assertEqual(report["zones"]["middle"]["stalls"], 1)
        self.assertEqual(report["verdict"], "running_cold")

    def test_cone_pack_placement_rules(self):
        pack = pyro.add_cone_pack(self.store, ACTOR, "F1", shelf_no=2)
        self.assertEqual(
            (pack["guide_cone"], pack["target_cone"], pack["guard_cone"]),
            ("5", "6", "7"),
        )
        self.assertEqual(pack["verdict"], "unrecorded")
        with self.assertRaises(Exception) as ctx:
            pyro.add_cone_pack(self.store, ACTOR, "F1", shelf_no=2)
        self.assertEqual(ctx.exception.exit_code, 1)
        with self.assertRaises(ValidationError):
            pyro.add_cone_pack(self.store, ACTOR, "F1", shelf_no=99)
        # A pack aimed two cones off the schedule says nothing.
        with self.assertRaises(CompatibilityError):
            pyro.add_cone_pack(self.store, ACTOR, "F1", shelf_no=1, target_cone="8")
        near = pyro.add_cone_pack(self.store, ACTOR, "F1", shelf_no=1, target_cone="5")
        self.assertEqual(near["guard_cone"], "6")
        self.assertEqual(len(pyro.list_cone_packs(self.store, "F1")), 2)

    def test_cone_pack_recording_and_verdicts(self):
        for shelf in (1, 2, 3, 4):
            pyro.add_cone_pack(self.store, ACTOR, "F1", shelf_no=shelf)
        # Nobody reads cones at peak temperature.
        with self.assertRaises(TransitionError):
            pyro.record_cone_pack(
                self.store,
                ACTOR,
                "F1",
                shelf_no=1,
                guide_state="touching",
                target_state="touching",
                guard_state="standing",
            )
        firings.begin_cooling(self.store, ACTOR, "F1")
        # Bending out of order is a misread pack.
        with self.assertRaises(CompatibilityError):
            pyro.record_cone_pack(
                self.store,
                ACTOR,
                "F1",
                shelf_no=1,
                guide_state="standing",
                target_state="touching",
                guard_state="standing",
            )
        under = pyro.record_cone_pack(
            self.store,
            ACTOR,
            "F1",
            shelf_no=1,
            guide_state="tipping",
            target_state="standing",
            guard_state="standing",
            on="2026-03-14",
        )
        self.assertEqual(under["verdict"], "under")
        nearly = pyro.record_cone_pack(
            self.store,
            ACTOR,
            "F1",
            shelf_no=2,
            guide_state="touching",
            target_state="tipping",
            guard_state="standing",
        )
        self.assertEqual(nearly["verdict"], "nearly")
        on = pyro.record_cone_pack(
            self.store,
            ACTOR,
            "F1",
            shelf_no=3,
            guide_state="melted",
            target_state="touching",
            guard_state="tipping",
        )
        self.assertEqual(on["verdict"], "on")
        over = pyro.record_cone_pack(
            self.store,
            ACTOR,
            "F1",
            shelf_no=4,
            guide_state="melted",
            target_state="melted",
            guard_state="touching",
        )
        self.assertEqual(over["verdict"], "over")
        # Cone evidence is not rewritten.
        with self.assertRaises(TransitionError):
            pyro.record_cone_pack(
                self.store,
                ACTOR,
                "F1",
                shelf_no=4,
                guide_state="melted",
                target_state="touching",
                guard_state="standing",
            )
        with self.assertRaises(ValidationError):
            pyro.record_cone_pack(
                self.store,
                ACTOR,
                "F1",
                shelf_no=9,
                guide_state="touching",
                target_state="touching",
                guard_state="standing",
            )
        report = pyro.uniformity_report(self.store, "F1")
        self.assertEqual(report["verdict"], "uneven")
        self.assertEqual(report["hottest_shelf"], 4)
        self.assertEqual(report["coldest_shelf"], 1)
        self.assertEqual(report["spread"], 3)

    def test_uniformity_even_and_unrecorded(self):
        report = pyro.uniformity_report(self.store, "F1")
        self.assertEqual(report["verdict"], "unrecorded")
        pyro.add_cone_pack(self.store, ACTOR, "F1", shelf_no=1)
        pyro.add_cone_pack(self.store, ACTOR, "F1", shelf_no=2)
        firings.begin_cooling(self.store, ACTOR, "F1")
        for shelf in (1, 2):
            pyro.record_cone_pack(
                self.store,
                ACTOR,
                "F1",
                shelf_no=shelf,
                guide_state="melted",
                target_state="touching",
                guard_state="standing",
            )
        report = pyro.uniformity_report(self.store, "F1")
        self.assertEqual(report["verdict"], "even")
        self.assertEqual(report["spread"], 0)

    def test_cli_reading_and_curve(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "studio.db")
            base = ["--db", db, "--actor", "desk"]
            self.assertEqual(cli.main(base + ["init"]), 0)
            # Seed through the domain layer on the same file.
            from kilnly.store import Store

            with Store(db) as store:
                seed_member(store)
                seed_clay(store)
                seed_glaze(store)
                seed_kiln(store)
                seed_schedule(store)
                seed_glazed_piece(store, code="P1")
                loads.add_load(
                    store, ACTOR, code="G1", kiln_ref="K1", schedule_ref="GLAZE6"
                )
                loads.add_piece(store, ACTOR, "G1", piece_ref="P1", on="2026-03-12")
                loads.mark_ready(store, ACTOR, "G1")
                firings.start_firing(
                    store, ACTOR, code="F1", load_ref="G1", started_on="2026-03-13"
                )
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "firing",
                        "add-reading",
                        "F1",
                        "--elapsed",
                        "60",
                        "--temp",
                        "110",
                    ]
                ),
                0,
            )
            self.assertEqual(cli.main(base + ["--json", "firing", "curve", "F1"]), 0)
            self.assertEqual(
                cli.main(base + ["firing", "add-cone-pack", "F1", "--shelf", "1"]),
                0,
            )
            self.assertEqual(cli.main(base + ["firing", "uniformity", "F1"]), 0)
            self.assertEqual(cli.main(base + ["firing", "readings", "F1"]), 0)
            self.assertEqual(cli.main(base + ["firing", "cone-packs", "F1"]), 0)


if __name__ == "__main__":
    unittest.main()
