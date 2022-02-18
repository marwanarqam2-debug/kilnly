import unittest

from helpers import ACTOR, make_store, seed_kiln, seed_schedule

from kilnly import kilns, schedules
from kilnly.errors import (
    CompatibilityError,
    ConflictError,
    TransitionError,
    ValidationError,
)


class KilnTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()

    def tearDown(self):
        self.store.close()

    def test_add_and_fuel_rules(self):
        kiln = seed_kiln(self.store)
        self.assertEqual(kiln["service_due_on"], "2026-06-01")
        with self.assertRaises(ConflictError):
            seed_kiln(self.store)
        with self.assertRaises(ValidationError):
            seed_kiln(self.store, code="K2", power_watts=0)
        with self.assertRaises(ValidationError):
            seed_kiln(self.store, code="K3", fuel="gas", power_watts=5000)
        gas = seed_kiln(self.store, code="K4", fuel="gas", power_watts=0)
        self.assertEqual(gas["fuel"], "gas")
        self.assertEqual(len(kilns.list_kilns(self.store, fuel="gas")), 1)

    def test_status_and_service(self):
        seed_kiln(self.store)
        kilns.change_status(self.store, ACTOR, "K1", "maintenance")
        with self.assertRaises(TransitionError):
            kilns.require_active(self.store, "K1")
        kilns.record_service(self.store, ACTOR, "K1", on="2026-01-15")
        kiln = kilns.change_status(self.store, ACTOR, "K1", "activate")
        self.assertEqual(kiln["service_due_on"], "2027-01-15")
        due = kilns.service_due(self.store, on="2027-02-01")
        self.assertEqual(due[0]["code"], "K1")
        self.assertGreater(due[0]["overdue_days"], 0)
        kilns.change_status(self.store, ACTOR, "K1", "retire")
        with self.assertRaises(TransitionError):
            kilns.record_service(self.store, ACTOR, "K1")
        self.assertEqual(kilns.service_due(self.store, on="2027-02-01"), [])


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        seed_kiln(self.store)

    def tearDown(self):
        self.store.close()

    def test_duration_and_activation(self):
        schedule = seed_schedule(self.store)
        self.assertEqual(schedule["peak_c"], 1222)
        # 95/80h + 30m + 880/150h + 222/60h + 15m = 690 minutes.
        self.assertEqual(schedule["duration_minutes"], 690)
        with self.assertRaises(TransitionError):
            schedules.add_segment(
                self.store,
                ACTOR,
                "GLAZE6",
                ramp_c_per_hour=50,
                target_c=1300,
            )

    def test_peak_must_match_cone(self):
        schedules.add_schedule(
            self.store,
            ACTOR,
            code="FAKE6",
            name="Fake cone 6",
            target_cone="6",
        )
        schedules.add_segment(
            self.store, ACTOR, "FAKE6", ramp_c_per_hour=150, target_c=1000
        )
        with self.assertRaises(TransitionError):
            schedules.activate_schedule(self.store, ACTOR, "FAKE6")
        schedules.remove_last_segment(self.store, ACTOR, "FAKE6")
        with self.assertRaises(TransitionError):
            schedules.activate_schedule(self.store, ACTOR, "FAKE6")

    def test_segment_direction_rules(self):
        schedules.add_schedule(
            self.store,
            ACTOR,
            code="BISQUE04",
            name="Bisque",
            target_cone="04",
            kind="bisque",
        )
        with self.assertRaises(ValidationError):
            schedules.add_segment(
                self.store,
                ACTOR,
                "BISQUE04",
                ramp_c_per_hour=-100,
                target_c=900,
            )
        schedules.add_segment(
            self.store, ACTOR, "BISQUE04", ramp_c_per_hour=100, target_c=600
        )
        with self.assertRaises(ValidationError):
            schedules.add_segment(
                self.store,
                ACTOR,
                "BISQUE04",
                ramp_c_per_hour=100,
                target_c=300,
            )
        schedules.add_segment(
            self.store,
            ACTOR,
            "BISQUE04",
            ramp_c_per_hour=80,
            target_c=1060,
            hold_minutes=10,
        )
        schedule = schedules.activate_schedule(self.store, ACTOR, "BISQUE04")
        self.assertEqual(schedule["status"], "active")

    def test_kiln_compatibility_and_energy(self):
        seed_schedule(self.store)
        seed_kiln(
            self.store,
            code="LOW",
            name="Low-fire",
            max_cone="04",
            power_watts=3000,
        )
        with self.assertRaises(CompatibilityError):
            schedules.check_kiln_can_run(self.store, "GLAZE6", "LOW")
        estimate = schedules.energy_estimate(
            self.store, "GLAZE6", "K1", rate_cents_per_kwh=30
        )
        # 7kW * 11.5h * 0.65 duty = 52.3 kWh.
        self.assertEqual(estimate["estimated_kwh_tenths"], 523)
        self.assertEqual(estimate["estimated_cost_cents"], 1570)
        seed_kiln(self.store, code="GAS", fuel="gas", power_watts=0)
        with self.assertRaises(ValidationError):
            schedules.energy_estimate(self.store, "GLAZE6", "GAS")


class KilnScheduleCliTests(unittest.TestCase):
    def test_commands(self):
        import tempfile
        from pathlib import Path

        from kilnly.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "k.db")

            def run(*argv):
                return main(["--db", db, "--actor", ACTOR, *argv])

            self.assertEqual(
                run(
                    "kiln",
                    "add",
                    "K1",
                    "--name",
                    "Main",
                    "--power-watts",
                    "7000",
                    "--installed",
                    "2025-06-01",
                ),
                0,
            )
            self.assertEqual(run("kiln", "list"), 0)
            self.assertEqual(run("kiln", "show", "K1"), 0)
            self.assertEqual(run("kiln", "service-due", "--on", "2026-07-01"), 0)
            self.assertEqual(
                run("schedule", "add", "GLAZE6", "--name", "Cone 6", "--cone", "6"), 0
            )
            self.assertEqual(
                run(
                    "schedule",
                    "add-segment",
                    "GLAZE6",
                    "--ramp",
                    "150",
                    "--target",
                    "1222",
                    "--hold",
                    "15",
                ),
                0,
            )
            self.assertEqual(run("schedule", "activate", "GLAZE6"), 0)
            self.assertEqual(run("schedule", "show", "GLAZE6"), 0)
            self.assertEqual(run("schedule", "list"), 0)
            self.assertEqual(
                run("schedule", "energy", "GLAZE6", "--kiln", "K1", "--rate", "30"), 0
            )
            self.assertEqual(run("kiln", "maintenance", "K1"), 0)
            self.assertEqual(run("kiln", "activate", "K1"), 0)
