"""Parser registrars: every command survives the thematic split."""

import argparse
import inspect
import unittest

from kilnly import (
    parser_commerce,
    parser_core,
    parser_glazes,
    parser_kilns,
    parser_materials,
    parser_studio,
    parser_ware,
)
from kilnly.parser import build_parser

MODULES = [
    parser_core,
    parser_glazes,
    parser_ware,
    parser_kilns,
    parser_studio,
    parser_materials,
    parser_commerce,
]


class ParserModulesTest(unittest.TestCase):
    def test_all_commands_registered(self) -> None:
        parser = build_parser()
        action = next(
            a for a in parser._actions if isinstance(a, argparse._SubParsersAction)
        )
        for name in (
            "init",
            "member",
            "kiln",
            "grog",
            "digest",
            "audit",
            "period",
            "planner",
            "statement",
            "faults",
            "retention",
        ):
            self.assertIn(name, action.choices)

    def test_every_command_has_a_handler(self) -> None:
        from kilnly.cli import HANDLERS

        parser = build_parser()
        action = next(
            a for a in parser._actions if isinstance(a, argparse._SubParsersAction)
        )
        # init is handled in cli.main before handler dispatch.
        self.assertEqual(set(action.choices) - {"init"}, set(HANDLERS))

    def test_representative_commands_parse(self) -> None:
        parser = build_parser()
        self.assertEqual(parser.parse_args(["member", "list"]).command, "member")
        self.assertEqual(parser.parse_args(["sieve", "list"]).command, "sieve")
        self.assertEqual(parser.parse_args(["digest"]).command, "digest")

    def test_no_registrar_is_a_god_file(self) -> None:
        for module in MODULES:
            lines = len(inspect.getsource(module).splitlines())
            self.assertLess(lines, 1000, module.__name__)


if __name__ == "__main__":
    unittest.main()
