import unittest
from datetime import date

from kilnly.errors import ValidationError
from kilnly.values import (
    cone_label,
    cone_rank,
    format_money,
    format_tenths,
    optional_email,
    parse_date,
    parse_money,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
    require_text,
)


class ConeTests(unittest.TestCase):
    def test_zero_cones_fire_cooler_than_numbered(self):
        self.assertLess(cone_rank("022"), cone_rank("06"))
        self.assertLess(cone_rank("06"), cone_rank("01"))
        self.assertLess(cone_rank("01"), cone_rank("1"))
        self.assertLess(cone_rank("6"), cone_rank("10"))
        self.assertLess(cone_rank("10"), cone_rank("14"))

    def test_label_round_trip(self):
        for label in ("022", "04", "01", "1", "6", "14"):
            self.assertEqual(cone_label(cone_rank(label)), label)

    def test_unknown_cones_rejected(self):
        for bad in ("0", "15", "023", "cone6", "", "6.5"):
            with self.assertRaises(ValidationError):
                cone_rank(bad)

    def test_rank_out_of_range(self):
        with self.assertRaises(ValidationError):
            cone_label(999)


class MoneyTests(unittest.TestCase):
    def test_parse_and_format(self):
        self.assertEqual(parse_money("12"), 1200)
        self.assertEqual(parse_money("12.5"), 1250)
        self.assertEqual(parse_money("$12.50"), 1250)
        self.assertEqual(parse_money("-3.25"), -325)
        self.assertEqual(parse_money(700), 700)
        self.assertEqual(format_money(1250), "$12.50")
        self.assertEqual(format_money(-325), "-$3.25")
        self.assertEqual(format_money(5), "$0.05")

    def test_bad_money_rejected(self):
        for bad in ("abc", "1.234", "", "1,000", ".5"):
            with self.assertRaises(ValidationError):
                parse_money(bad)


class TenthsTests(unittest.TestCase):
    def test_parse_and_format(self):
        self.assertEqual(parse_tenths("12.5", "x"), 125)
        self.assertEqual(parse_tenths(5, "x"), 50)
        self.assertEqual(format_tenths(125), "12.5%")
        self.assertEqual(format_tenths(50), "5.0%")

    def test_too_precise_rejected(self):
        with self.assertRaises(ValidationError):
            parse_tenths("12.55", "x")
        with self.assertRaises(ValidationError):
            parse_tenths("wet", "x")


class TextTests(unittest.TestCase):
    def test_require_text_and_code(self):
        self.assertEqual(require_text("  hi ", "x"), "hi")
        with self.assertRaises(ValidationError):
            require_text("   ", "x")
        self.assertEqual(require_code("M-1_a"), "M-1_a")
        for bad in ("-M1", "M 1", "M/1", ""):
            with self.assertRaises(ValidationError):
                require_code(bad)

    def test_email(self):
        self.assertEqual(optional_email(""), "")
        self.assertEqual(optional_email("a@b.co"), "a@b.co")
        with self.assertRaises(ValidationError):
            optional_email("not-an-email")

    def test_dates_choices_ranges(self):
        self.assertEqual(parse_date("2026-02-03"), date(2026, 2, 3))
        self.assertEqual(parse_date(date(2026, 2, 3)), date(2026, 2, 3))
        with self.assertRaises(ValidationError):
            parse_date("03/02/2026")
        self.assertEqual(require_choice("MEMBER", ("member",), "k"), "member")
        with self.assertRaises(ValidationError):
            require_choice("boss", ("member",), "k")
        self.assertEqual(require_range(5, 1, 10, "x"), 5)
        with self.assertRaises(ValidationError):
            require_range(11, 1, 10, "x")


if __name__ == "__main__":
    unittest.main()
