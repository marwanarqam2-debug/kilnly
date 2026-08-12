"""Every CLI command is classified read-only or mutating, never neither."""

import argparse
import unittest

from kilnly.parser import build_parser
from kilnly.readonly import READ_ONLY


def all_pairs() -> set[tuple[str, str]]:
    parser = build_parser()
    top = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    pairs = set()
    for command, sub in top.choices.items():
        nested = [a for a in sub._actions if isinstance(a, argparse._SubParsersAction)]
        if nested:
            pairs.update((command, name) for name in nested[0].choices)
        else:
            pairs.add((command, ""))
    return pairs


class ReadOnlyTest(unittest.TestCase):
    def test_read_only_pairs_exist_in_parser(self) -> None:
        self.assertLessEqual(READ_ONLY, all_pairs())

    def test_known_reads_are_read_only(self) -> None:
        for pair in (
            ("member", "list"),
            ("invoice", "list"),
            ("retention", "report"),
            ("faults", "report"),
            ("digest", ""),
        ):
            self.assertIn(pair, READ_ONLY)

    def test_known_mutations_are_not_read_only(self) -> None:
        # A mutating command classified read-only would run without an
        # actor and skip its audit row; pin the dangerous direction.
        for pair in (
            ("member", "add"),
            ("invoice", "pay"),
            ("piece", "trim"),
            ("kiln", "add"),
            ("period", "close"),
        ):
            self.assertIn(pair, all_pairs())
            self.assertNotIn(pair, READ_ONLY)


if __name__ == "__main__":
    unittest.main()
