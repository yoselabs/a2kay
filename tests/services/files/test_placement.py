"""Where an entity's file goes (``services/files/placement.py``): the month folder of a kind whose id
carries no date is read from its first time field (ADR 0055)."""

from __future__ import annotations

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.services.files.placement import EntityPlacement

_KIND = EntityType(
    id=IdSpec(type="slug"),
    name="remark",
    root_pattern="Remarks/{yyyy}/{mm}/{slug}.md",
    file_pattern="{parent_path}/remarks/{yyyy}/{mm}/{slug}.md",
    shape="leaf",
    time="date",
    fields=(FieldSpec(name="date", type="datetime", required=True),),
)


@pytest.mark.parametrize(
    ("date", "folder"),
    [
        ("2026-10-09", ("2026", "10")),
        ("2026-10-31T23:30:00-05:00", ("2026", "10")),  # the month as written, not shifted to UTC
        ("2026-01-01T00:10:00+03:00", ("2026", "01")),
    ],
)
def test_a_slug_kinds_month_folder_is_the_calendar_month_of_its_time_field(date: str, folder: tuple[str, str]) -> None:
    args = EntityPlacement.fill_args(_KIND, id_="gauge-high", title="Gauge high", parent_path=None, fields={"date": date})
    assert (args["yyyy"], args["mm"]) == folder
    assert _KIND.placement.path_for(args) == f"Remarks/{folder[0]}/{folder[1]}/gauge-high.md"


def test_without_its_time_field_no_month_is_guessed() -> None:
    args = EntityPlacement.fill_args(_KIND, id_="gauge-high", title="Gauge high", parent_path="Projects/7", fields={})
    assert "yyyy" not in args
