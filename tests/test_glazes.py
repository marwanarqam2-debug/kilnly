import unittest

from helpers import ACTOR, make_store, seed_clay, seed_glaze

from kilnly import glazes
from kilnly.errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)


class GlazeRecipeTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()

    def tearDown(self):
        self.store.close()

    def _draft(self):
        return glazes.add_glaze(
            self.store,
            ACTOR,
            code="ASH",
            name="Wood ash",
            cone_min="9",
            cone_max="10",
            finish="matte",
        )

    def test_recipe_must_sum_to_100_to_activate(self):
        self._draft()
        glazes.add_ingredient(self.store, ACTOR, "ASH", material="wood ash", pct=50)
        with self.assertRaises(TransitionError):
            glazes.activate_glaze(self.store, ACTOR, "ASH")
        with self.assertRaises(ValidationError):
            glazes.add_ingredient(self.store, ACTOR, "ASH", material="clay", pct=50.1)
        with self.assertRaises(ConflictError):
            glazes.add_ingredient(self.store, ACTOR, "ASH", material="wood ash", pct=10)
        glaze = glazes.add_ingredient(
            self.store, ACTOR, "ASH", material="ball clay", pct=50
        )
        self.assertEqual(glaze["recipe_tenths"], 1000)
        glaze = glazes.activate_glaze(self.store, ACTOR, "ASH")
        self.assertEqual(glaze["status"], "active")
        with self.assertRaises(TransitionError):
            glazes.add_ingredient(self.store, ACTOR, "ASH", material="silica", pct=1)
        with self.assertRaises(TransitionError):
            glazes.remove_ingredient(self.store, ACTOR, "ASH", material="wood ash")

    def test_remove_and_retire(self):
        self._draft()
        glazes.add_ingredient(self.store, ACTOR, "ASH", material="wood ash", pct=50)
        with self.assertRaises(NotFoundError):
            glazes.remove_ingredient(self.store, ACTOR, "ASH", material="silica")
        glaze = glazes.remove_ingredient(self.store, ACTOR, "ASH", material="wood ash")
        self.assertEqual(glaze["recipe_tenths"], 0)
        glazes.retire_glaze(self.store, ACTOR, "ASH")
        with self.assertRaises(TransitionError):
            glazes.retire_glaze(self.store, ACTOR, "ASH")
        with self.assertRaises(TransitionError):
            glazes.require_active(self.store, "ASH")

    def test_invalid_glaze_inputs(self):
        with self.assertRaises(ValidationError):
            glazes.add_glaze(
                self.store,
                ACTOR,
                code="X",
                name="X",
                cone_min="6",
                cone_max="04",
            )
        seed_glaze(self.store)
        with self.assertRaises(ConflictError):
            seed_glaze(self.store)
        self.assertEqual(len(glazes.list_glazes(self.store, cone="6")), 1)
        self.assertEqual(len(glazes.list_glazes(self.store, food_safe=True)), 1)
        self.assertEqual(len(glazes.list_glazes(self.store, status="draft")), 0)


class GlazeUseTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        seed_clay(self.store)
        seed_glaze(self.store)

    def tearDown(self):
        self.store.close()

    def test_scale_batch_sums_exactly(self):
        batch = glazes.scale_batch(self.store, "TENMOKU", total_grams=333)
        self.assertEqual(sum(line["grams"] for line in batch["lines"]), 333)
        by_material = {line["material"]: line["grams"] for line in batch["lines"]}
        self.assertEqual(by_material["potash feldspar"], 150)
        with self.assertRaises(ValidationError):
            glazes.scale_batch(self.store, "TENMOKU", total_grams=0)

    def test_check_against_clay(self):
        verdict = glazes.check_against_clay(self.store, "TENMOKU", "STONE6")
        self.assertTrue(verdict["compatible"])
        self.assertEqual(verdict["common_cone_min"], "5")
        self.assertTrue(verdict["food_safe_in_practice"])
        seed_clay(
            self.store,
            code="EARTHEN",
            cone_min="06",
            cone_max="04",
            shrinkage=8,
            absorption=12,
        )
        verdict = glazes.check_against_clay(self.store, "TENMOKU", "EARTHEN")
        self.assertFalse(verdict["compatible"])
        self.assertFalse(verdict["food_safe_in_practice"])
        with self.assertRaises(CompatibilityError):
            glazes.require_compatible(self.store, "TENMOKU", "EARTHEN")

    def test_porous_body_food_warning(self):
        seed_clay(
            self.store,
            code="POROUS6",
            cone_min="5",
            cone_max="6",
            absorption=4.5,
        )
        verdict = glazes.check_against_clay(self.store, "TENMOKU", "POROUS6")
        self.assertTrue(verdict["compatible"])
        self.assertFalse(verdict["food_safe_in_practice"])
        self.assertTrue(verdict["warnings"])

    def test_layers(self):
        seed_glaze(
            self.store,
            code="CELADON",
            name="Celadon",
            finish="satin",
            food_safe=False,
        )
        verdict = glazes.check_layers(
            self.store, ["TENMOKU", "CELADON"], cone="6", food_ware=True
        )
        self.assertFalse(verdict["compatible"])  # top layer not food-safe
        verdict = glazes.check_layers(
            self.store, ["CELADON", "TENMOKU"], cone="6", food_ware=True
        )
        self.assertTrue(verdict["compatible"])
        verdict = glazes.check_layers(self.store, ["CELADON", "TENMOKU"], cone="10")
        self.assertFalse(verdict["compatible"])
        with self.assertRaises(ValidationError):
            glazes.check_layers(self.store, ["TENMOKU"])


class GlazeCliTests(unittest.TestCase):
    def test_glaze_commands(self):
        import tempfile
        from pathlib import Path

        from kilnly.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "g.db")

            def run(*argv):
                return main(["--db", db, "--actor", ACTOR, *argv])

            self.assertEqual(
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
                ),
                0,
            )
            self.assertEqual(
                run(
                    "glaze",
                    "add",
                    "TENMOKU",
                    "--name",
                    "Tenmoku",
                    "--cone-min",
                    "5",
                    "--cone-max",
                    "6",
                    "--food-safe",
                ),
                0,
            )
            self.assertEqual(
                run(
                    "glaze",
                    "add-ingredient",
                    "TENMOKU",
                    "--material",
                    "feldspar",
                    "--pct",
                    "60",
                    "--role",
                    "flux",
                ),
                0,
            )
            self.assertEqual(
                run(
                    "glaze",
                    "add-ingredient",
                    "TENMOKU",
                    "--material",
                    "silica",
                    "--pct",
                    "40",
                ),
                0,
            )
            self.assertEqual(run("glaze", "activate", "TENMOKU"), 0)
            self.assertEqual(run("glaze", "show", "TENMOKU"), 0)
            self.assertEqual(run("glaze", "list", "--cone", "6"), 0)
            self.assertEqual(run("glaze", "scale", "TENMOKU", "--grams", "500"), 0)
            self.assertEqual(run("glaze", "check", "TENMOKU", "--clay", "STONE6"), 0)
            self.assertEqual(
                run("glaze", "layers", "TENMOKU", "TENMOKU", "--cone", "6", "--food"), 0
            )
            self.assertEqual(run("glaze", "retire", "TENMOKU"), 0)
