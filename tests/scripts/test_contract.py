"""scripts/contract.py: the committed contract the web UI and the backend meet at (ADR 0078, epic a2kay-bde0).

`contract/` holds a JSON schema of every reply the UI reads, one sample reply per call, and the
shipped kind names. The samples are real replies over a throwaway vault, so a sample that
validates is a real reply that validates, and a wire model that changes without
`just contract` makes the committed files differ from what the code builds."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import jsonschema
import pytest

if TYPE_CHECKING:
    from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "contract.py"
COMMITTED = ROOT / "contract"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("contract", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["contract"] = module
    spec.loader.exec_module(module)
    return module


pytestmark = pytest.mark.bundled_jobs  # the shipped jobs are part of a real reply, as the script sees them
contract = _load()


@pytest.fixture(scope="module")
def built() -> dict[str, Any]:
    """Everything the contract holds, built once from the code: schema, kinds, and a real reply per call."""
    return {"schema": contract.build_schema(), "kinds": contract.build_kinds(), "samples": contract.build_samples()}


def _validate(schema: dict[str, Any], call: str, reply: Any) -> None:
    jsonschema.validate(reply, {"$ref": f"#/properties/{call}", "$defs": schema["$defs"], "properties": schema["properties"]})


def test_every_call_has_a_schema_entry_and_a_sample(built: dict[str, Any]) -> None:
    calls = set(contract.CALLS)
    assert set(built["schema"]["properties"]) == calls
    assert set(built["samples"]) == calls


def test_a_real_reply_validates_against_its_schema_entry(built: dict[str, Any]) -> None:
    for call, reply in built["samples"].items():
        _validate(built["schema"], call, reply)


def test_the_schema_refuses_a_reply_of_the_wrong_shape(built: dict[str, Any]) -> None:
    with pytest.raises(jsonschema.ValidationError):
        _validate(built["schema"], "graph_overview", {"nodes": "not a list"})


def test_a_field_the_wire_can_leave_out_is_not_required(built: dict[str, Any]) -> None:
    """The reply leaves out an empty value; `0`, `false` and a word out of a fixed few are sent."""
    defs = built["schema"]["$defs"]
    assert "required" not in built["schema"]["properties"]["admin_history_status"]  # a report and a path list: each may be empty
    kept = {name for node in defs.values() for name in node.get("required", [])}
    assert kept  # something is still required, or the schema checks nothing


def test_the_kinds_are_the_shipped_ones_sorted(built: dict[str, Any]) -> None:
    kinds = built["kinds"]
    assert kinds == sorted(set(kinds))
    assert {"project", "person", "decision", "ask", "profile"} <= set(kinds)


def test_the_committed_contract_is_what_the_code_builds(built: dict[str, Any], tmp_path: Path) -> None:
    """A wire model, a shipped kind or a verb's reply that changed without `just contract` shows here."""
    contract.write(tmp_path, built["schema"], built["kinds"], built["samples"])
    assert contract.drift(COMMITTED, tmp_path) == []


def test_the_schema_is_the_same_every_time(built: dict[str, Any]) -> None:
    """The samples are the same across runs too: the committed files, written by an earlier run in another folder, equal this build."""
    assert contract.build_schema() == built["schema"]


def test_drift_names_each_file_that_differs(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "kinds.json").write_text("[]\n")
    (tmp_path / "b" / "kinds.json").write_text('["x"]\n')
    (tmp_path / "b" / "extra.json").write_text("{}\n")
    assert contract.drift(tmp_path / "a", tmp_path / "b") == ["extra.json", "kinds.json"]


def test_the_samples_hold_no_real_data(built: dict[str, Any]) -> None:
    text = json.dumps(built["samples"])
    assert "/Users/" not in text
    assert "/home/" not in text
    assert not re.search(r"\.g[0-9a-f]{7,}", text)  # a build identity names the commit: the file would change with every commit


def test_help_prints_usage_and_an_unknown_flag_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """`scripts/contract.py --help` exits 0 and prints its usage; an unknown flag exits 2; neither writes `contract/`."""
    before = {p.name: p.read_bytes() for p in COMMITTED.iterdir() if p.is_file()}
    for argv, code in ((["--help"], 0), (["--bogus"], 2)):
        with pytest.raises(SystemExit) as exited:
            contract.main(argv)
        assert exited.value.code == code
    assert "usage:" in capsys.readouterr().out
    assert {p.name: p.read_bytes() for p in COMMITTED.iterdir() if p.is_file()} == before
