"""The doctor's exit code (ADR 0072): which findings never fail it."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.cli.render import WORK_DOWN, exit_for, print_server_result, render, render_error
from a2kay.core.typed_errors import ReferencedRequiredError, UnknownSectionError, ambiguous_ref

if TYPE_CHECKING:
    import pytest

_ADR = next((Path(__file__).parents[2] / "docs" / "adr").glob("0072-*.md"))
_DOCTOR = ("graph", "doctor")


def _decided_work_down() -> set[str]:
    """The codes ADR 0072's table decides as work-down, normalize or removed."""
    codes: set[str] = set()
    for raw in _ADR.read_text().splitlines():
        line = raw.strip()
        cells = [c.strip() for c in line.strip("|").split("|")]
        if line.startswith("|") and len(cells) == 4 and re.search(r"work-down|normalize|removed", cells[2]):
            codes |= set(re.findall(r"[a-z_]+", cells[0].replace("**", "")))
    return codes


def test_the_codes_that_never_fail_the_doctor_are_ones_the_adr_decides_as_work_down() -> None:
    assert _decided_work_down() >= WORK_DOWN


def _report(check: str, severity: str) -> dict[str, object]:
    return {"schema_findings": [{"check": check, "severity": severity}]}


def test_a_work_down_warn_exits_0_and_any_other_warn_or_block_exits_1() -> None:
    assert exit_for(_DOCTOR, _report("duplicate_body", "warn")) == 0
    assert exit_for(_DOCTOR, _report("shadowed_name", "info")) == 0
    assert exit_for(_DOCTOR, _report("thread_missing", "warn")) == 0
    assert exit_for(_DOCTOR, _report("unplaced_file", "warn")) == 1
    assert exit_for(_DOCTOR, _report("near_duplicate", "warn")) == 1
    assert exit_for(_DOCTOR, _report("duplicate_alias", "block")) == 1
    assert exit_for(_DOCTOR, {"broken_refs": [{"link_text": "x"}]}) == 1


def test_an_error_lists_its_candidates_one_ref_and_title_per_line(capsys: pytest.CaptureFixture[str]) -> None:
    exc = ambiguous_ref("Acme", [{"ref": "person/51", "title": "Acme"}, {"ref": "project/50", "title": "Acme Dock"}], argument="ref")

    assert render_error(exc) == 2

    err = capsys.readouterr().err
    assert "  person/51  Acme\n" in err
    assert "  project/50  Acme Dock\n" in err
    assert "Details:" not in err


def test_an_error_prints_the_details_its_message_does_not_name(capsys: pytest.CaptureFixture[str]) -> None:
    render_error(UnknownSectionError("unknown_section: x", details={"section": "x", "allowed": ["plan", "notes"]}))

    assert 'Details: {"section":"x","allowed":["plan","notes"]}' in capsys.readouterr().err


def test_long_details_are_cut(capsys: pytest.CaptureFixture[str]) -> None:
    render_error(ReferencedRequiredError("referenced_required", details={"links": ["project/" + "x" * 50] * 100}))

    err = capsys.readouterr().err
    assert err.rstrip().endswith("… (cut)")
    assert len(err) < 2_500


def test_notices_go_to_stderr_after_the_result(capsys: pytest.CaptureFixture[str]) -> None:
    code = print_server_result(("graph", "query"), is_error=False, structured=None, text='{"total":0}', notices=["2 open asks — look"])

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == '{"total":0}\n'
    assert captured.err == "2 open asks — look\n"


_PAGE = {"items": [{"ref": "project/7", "title": "Harbor"}, {"ref": "project/8", "title": "Quay"}], "total": 2}


def test_render_sends_a_row_list_as_tsv_and_json_pins_the_objects() -> None:
    """a2kay-6cwt.16: the command line prints what an agent's MCP reply carries; ``--json`` keeps the objects."""
    tsv = json.loads(render(_PAGE, tsv=True))
    assert tsv["_items_format"] == "tsv"
    assert tsv["items"] == "ref\ttitle\nproject/7\tHarbor\nproject/8\tQuay\n"
    assert json.loads(render(_PAGE, tsv=False)) == _PAGE


def test_a_result_that_is_no_row_list_prints_the_same_either_way() -> None:
    result = {"state": "ok", "count": 3}
    assert render(result, tsv=True) == render(result, tsv=False)


def test_a_server_result_prints_as_tsv_unless_json_is_pinned(capsys: pytest.CaptureFixture[str]) -> None:
    text = json.dumps(_PAGE)
    print_server_result(("graph", "query"), is_error=False, structured=None, text=text)
    assert json.loads(capsys.readouterr().out)["_items_format"] == "tsv"
    print_server_result(("graph", "query"), is_error=False, structured=None, text=text, as_json=True)
    assert json.loads(capsys.readouterr().out) == _PAGE
