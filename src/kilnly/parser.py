"""Argument parser construction.

Global options (--db, --actor, --json) may appear before the command;
each subcommand carries only its own options. Mutations require an
actor, from --actor or the KILNLY_ACTOR environment variable, so the
audit trail always names who made a change.
"""

from __future__ import annotations

import argparse

from . import (
    parser_commerce,
    parser_core,
    parser_glazes,
    parser_kilns,
    parser_materials,
    parser_studio,
    parser_ware,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kilnly",
        description=(
            "Pottery studio and kiln firing operations: clay bodies,"
            " glazes, ware, kilns, firings, members and billing."
        ),
    )
    parser.add_argument(
        "--db",
        default="",
        help="database path (default: $KILNLY_DB or kilnly.db)",
    )
    parser.add_argument(
        "--actor",
        default="",
        help="who is making changes (or $KILNLY_ACTOR); required to mutate",
    )
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="log each command and its outcome to stderr",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("init", help="create or migrate the database")
    parser_core.register(commands)
    parser_glazes.register(commands)
    parser_ware.register(commands)
    parser_kilns.register(commands)
    parser_studio.register(commands)
    parser_materials.register(commands)
    parser_commerce.register(commands)
    return parser
