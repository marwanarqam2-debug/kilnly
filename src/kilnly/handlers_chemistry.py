"""CLI handlers for glaze chemistry."""

from __future__ import annotations

import argparse
from typing import Any

from . import chemistry, render
from .errors import ValidationError
from .store import Store

Result = tuple[Any, str]


def _parse_oxides(pairs: list[str]) -> dict[str, float]:
    oxides: dict[str, float] = {}
    for pair in pairs:
        if "=" not in pair:
            raise ValidationError(f"oxide must look like SiO2=65.0: {pair!r}")
        oxide, _, pct = pair.partition("=")
        try:
            oxides[oxide.strip()] = float(pct)
        except ValueError:
            raise ValidationError(f"oxide percent must be a number: {pair!r}") from None
    return oxides


def chemistry_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "profile-add":
        row = chemistry.add_profile(
            store,
            actor,
            code=args.code,
            material=args.material,
            oxides=_parse_oxides(args.oxide or []),
            loi=float(args.loi),
            supplier=args.supplier,
            notes=args.notes,
        )
        return row, render.oxide_profile_text(row)
    if args.subcommand == "profile-show":
        row = chemistry.get_profile(store, args.ref)
        return row, render.oxide_profile_text(row)
    if args.subcommand == "profile-list":
        rows = chemistry.list_profiles(store, status=args.status)
        return rows, render.listing(
            [render.oxide_profile_line(row) for row in rows], "no oxide profiles"
        )
    if args.subcommand == "profile-retire":
        row = chemistry.retire_profile(store, actor, args.ref)
        return row, render.oxide_profile_text(row)
    if args.subcommand == "analyze":
        result = chemistry.analyze_glaze(store, args.glaze, cone=args.cone)
        return result, render.analysis_text(result)
    if args.subcommand == "what-if":
        result = chemistry.what_if(
            store,
            args.glaze,
            replace_material=args.replace,
            with_material=args.with_material,
            cone=args.cone,
        )
        return result, render.what_if_text(result)
    if args.subcommand == "record":
        row = chemistry.record_analysis(
            store,
            actor,
            args.glaze,
            cone=args.cone,
            on=args.on or None,
            note=args.note,
        )
        return row, render.analysis_text(row)
    if args.subcommand == "analysis-show":
        row = chemistry.get_analysis(store, args.analysis_id)
        return row, render.analysis_text(row)
    if args.subcommand == "analysis-list":
        rows = chemistry.list_analyses(
            store, glaze_ref=args.glaze, verdict=args.verdict
        )
        return rows, render.listing(
            [render.analysis_line(row) for row in rows], "no glaze analyses"
        )
    if args.subcommand == "compare":
        result = chemistry.compare_analyses(store, args.first, args.second)
        return result, render.compare_analyses_text(result)
    summary = chemistry.chemistry_summary(store)
    return summary, render.chemistry_summary_text(summary)
