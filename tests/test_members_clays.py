import unittest

from helpers import ACTOR, make_store, seed_clay, seed_member

from kilnly import clays, members
from kilnly.errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)


class MemberTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()

    def tearDown(self):
        self.store.close()

    def test_add_show_list(self):
        member = seed_member(self.store, email="maya@example.com", kind="teacher")
        self.assertEqual(member["status"], "active")
        self.assertEqual(members.get_member(self.store, "M1")["id"], member["id"])
        self.assertEqual(members.get_member(self.store, member["id"])["code"], "M1")
        seed_member(self.store, code="M2", kind="student")
        self.assertEqual(len(members.list_members(self.store)), 2)
        self.assertEqual(len(members.list_members(self.store, kind="student")), 1)
        self.assertEqual(len(members.list_members(self.store, status="active")), 2)

    def test_duplicate_code_conflicts(self):
        seed_member(self.store)
        with self.assertRaises(ConflictError):
            seed_member(self.store)

    def test_invalid_inputs(self):
        with self.assertRaises(ValidationError):
            seed_member(self.store, code="bad code")
        with self.assertRaises(ValidationError):
            seed_member(self.store, email="nope")
        with self.assertRaises(ValidationError):
            seed_member(self.store, kind="boss")
        with self.assertRaises(NotFoundError):
            members.get_member(self.store, "GHOST")

    def test_status_machine(self):
        seed_member(self.store)
        with self.assertRaises(TransitionError):
            members.change_status(self.store, ACTOR, "M1", "reactivate")
        members.change_status(self.store, ACTOR, "M1", "suspend")
        with self.assertRaises(TransitionError):
            members.require_active(self.store, "M1")
        members.change_status(self.store, ACTOR, "M1", "reactivate")
        self.assertEqual(members.require_active(self.store, "M1")["code"], "M1")
        members.change_status(self.store, ACTOR, "M1", "leave")
        with self.assertRaises(TransitionError):
            members.change_status(self.store, ACTOR, "M1", "reactivate")
        with self.assertRaises(TransitionError):
            members.change_status(self.store, ACTOR, "M1", "dance")


class ClayTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()

    def tearDown(self):
        self.store.close()

    def test_add_and_cone_coverage(self):
        clay = seed_clay(self.store)
        self.assertTrue(clays.covers_cone(clay, "5"))
        self.assertTrue(clays.covers_cone(clay, "6"))
        self.assertFalse(clays.covers_cone(clay, "04"))
        self.assertFalse(clays.covers_cone(clay, "10"))
        seed_clay(
            self.store,
            code="EARTHEN",
            cone_min="06",
            cone_max="04",
            shrinkage=8,
            absorption=12,
        )
        self.assertEqual(
            [c["code"] for c in clays.list_clays(self.store, cone="04")],
            ["EARTHEN"],
        )
        self.assertEqual(len(clays.list_clays(self.store)), 2)

    def test_inverted_range_and_bad_values(self):
        with self.assertRaises(ValidationError):
            seed_clay(self.store, cone_min="6", cone_max="04")
        with self.assertRaises(ValidationError):
            seed_clay(self.store, shrinkage=45)
        with self.assertRaises(ValidationError):
            seed_clay(self.store, absorption=-1)
        with self.assertRaises(ValidationError):
            seed_clay(self.store, price_cents_per_kg=-5)
        seed_clay(self.store)
        with self.assertRaises(ConflictError):
            seed_clay(self.store)

    def test_discontinue_and_wet_size(self):
        clay = seed_clay(self.store)
        # 12.5% shrinkage: a 100mm fired mug starts at ~114.3mm wet.
        self.assertAlmostEqual(clays.wet_size_for_fired(clay, 100), 114.2857, 3)
        with self.assertRaises(ValidationError):
            clays.wet_size_for_fired(clay, 0)
        clays.discontinue_clay(self.store, ACTOR, "STONE6")
        self.assertEqual(len(clays.list_clays(self.store, status="active")), 0)
        with self.assertRaises(TransitionError):
            clays.discontinue_clay(self.store, ACTOR, "STONE6")
        with self.assertRaises(NotFoundError):
            clays.get_clay(self.store, "GHOST")


if __name__ == "__main__":
    unittest.main()
