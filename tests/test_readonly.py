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

    def test_classification_is_substantial(self) -> None:
        pairs = all_pairs()
        self.assertGreater(len(pairs), 1000)
        # Roughly half the surface reads; a collapse here means the
        # set drifted from the parser it describes.
        self.assertGreater(len(READ_ONLY), 400)
        self.assertLess(len(READ_ONLY), len(pairs))


if __name__ == "__main__":
    unittest.main()
