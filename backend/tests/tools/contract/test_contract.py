"""tools/contract/contract.py: the committed contract the web UI and the backend meet at (ADR 0078, epic a2kay-bde0).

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
from typing import TYPE_CHECKING, TypedDict, cast

import jsonschema
import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import ModuleType

ROOT = Path(__file__).resolve().parents[3]  # backend/
SCRIPT = ROOT / "tools" / "contract" / "contract.py"
COMMITTED = ROOT.parent / "contract"  # the repo's, shared with frontend/


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("contract", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["contract"] = module
    spec.loader.exec_module(module)
    return module


Schema = TypedDict("Schema", {"properties": dict[str, dict[str, object]], "$defs": dict[str, dict[str, object]]})


class Built(TypedDict):
    schema: Schema
    kinds: list[str]
    samples: dict[str, object]


pytestmark = pytest.mark.bundled_jobs  # the shipped jobs are part of a real reply, as the script sees them
contract = _load()


@pytest.fixture(scope="module")
def built() -> Built:
    """Everything the contract holds, built once from the code: schema, kinds, and a real reply per call."""
    return {"schema": contract.build_schema(), "kinds": contract.build_kinds(), "samples": contract.build_samples()}


def _validate(schema: Schema, call: str, reply: object) -> None:
    jsonschema.validate(reply, {"$ref": f"#/properties/{call}", "$defs": schema["$defs"], "properties": schema["properties"]})


def test_every_call_has_a_schema_entry_and_a_sample(built: Built) -> None:
    calls = set(contract.CALLS)
    assert set(built["schema"]["properties"]) == calls
    assert set(built["samples"]) == calls | set(contract.REFUSALS)


def test_a_real_reply_validates_against_its_schema_entry(built: Built) -> None:
    for call, reply in built["samples"].items():
        if call not in contract.REFUSALS:
            _validate(built["schema"], call, reply)


def test_a_private_entity_is_named_by_the_ref_asked_and_never_shown(built: Built) -> None:
    """entity_read of a private ref (a2kay-lsdg.19): a typed refusal that carries the ref the caller sent, no title,
    fields or body, and is shaped as the problem every refused call answers."""
    reply = cast("dict[str, object]", built["samples"]["entity_read_withheld"])
    assert reply["code"] == "private_withheld"
    assert reply["details"] == {"ref": "person/ada-quill"}
    assert not {"title", "fields", "body", "links", "ancestors"} & set(reply)
    envelope = json.loads(contract.build_openapi())["components"]["schemas"]["ErrorEnvelope"]
    assert set(cast("list[str]", envelope.get("required", []))) <= set(reply)


def test_the_schema_refuses_a_reply_of_the_wrong_shape(built: Built) -> None:
    with pytest.raises(jsonschema.ValidationError):
        _validate(built["schema"], "graph_overview", {"nodes": "not a list"})


def test_a_field_the_wire_can_leave_out_is_not_required(built: Built) -> None:
    """The reply leaves out an empty value; `0`, `false` and a word out of a fixed few are sent."""
    defs = built["schema"]["$defs"]
    assert "required" not in built["schema"]["properties"]["admin_history_status"]  # a report and a path list: each may be empty
    kept = {name for node in defs.values() for name in cast("list[str]", node.get("required", []))}
    assert kept  # something is still required, or the schema checks nothing


def _at(node: object, *keys: str) -> object:
    for key in keys:
        node = cast("dict[str, object]", node)[key]
    return node


def test_a_real_reply_validates_against_the_openapis_200_schema(built: Built) -> None:
    """The UI's valibot schemas are generated from the OpenAPI, so a real reply must fit its 200 schema: the wire leaves empty values
    out, and the document says so. A request schema keeps what it requires, and so does the error envelope."""
    document: object = json.loads(contract.build_openapi())
    components = _at(document, "components")
    for call, reply in built["samples"].items():
        if call in contract.REFUSALS:  # a refusal is the typed problem every refused call answers, not the 200 reply
            error = cast("dict[str, object]", _at(components, "schemas", "ErrorEnvelope"))
            jsonschema.validate(reply, {**error, "components": components})
            continue
        operation = next(iter(cast("dict[str, object]", _at(document, "paths", f"/v1/{call}")).values()))
        schema = cast("dict[str, object]", _at(operation, "responses", "200", "content", "application/json", "schema"))
        jsonschema.validate(reply, {**schema, "components": components})
    assert _at(components, "schemas", "entity_read_args", "required")
    assert _at(components, "schemas", "ErrorEnvelope", "required") == ["code", "message", "retryable"]


def test_the_kinds_are_the_shipped_ones_sorted(built: Built) -> None:
    kinds = built["kinds"]
    assert kinds == sorted(set(kinds))
    assert {"project", "person", "decision", "ask", "profile"} <= set(kinds)


def test_the_schema_is_the_same_every_time(built: Built) -> None:
    """The samples are the same across runs too: the committed files, written by an earlier run in another folder, equal this build."""
    assert contract.build_schema() == built["schema"]


def test_the_samples_hold_no_real_data(built: Built) -> None:
    text = json.dumps(built["samples"])
    assert "/Users/" not in text
    assert "/home/" not in text
    assert not re.search(r"\.g[0-9a-f]{7,}", text)  # a build identity names the commit: the file would change with every commit


def test_help_prints_usage_and_an_unknown_flag_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """`tools/contract/contract.py --help` exits 0 and prints its usage; an unknown flag exits 2; neither writes `contract/`."""
    before = {p.name: p.read_bytes() for p in COMMITTED.iterdir() if p.is_file()}
    for argv, code in ((["--help"], 0), (["--bogus"], 2)):
        with pytest.raises(SystemExit) as exited:
            contract.main(argv)
        assert exited.value.code == code
    assert "usage:" in capsys.readouterr().out
    assert {p.name: p.read_bytes() for p in COMMITTED.iterdir() if p.is_file()} == before


#: Where a reply is open on purpose: JSON pointer of the schema node, and why. A new open object is a decision, not an accident.
OPEN_OBJECTS = {
    "/properties/entity_read/properties/fields": "an entity's own fields: vault YAML of its kind, read through the ontology (ADR 0082)",
    "/properties/graph_query/properties/filter/anyOf/0": "how each argument was read: an echo of the caller's own arguments",
    "/properties/graph_contains/items": "a contains row: a verb that answers rows of any kind's fields (not yet modelled)",
    "/properties/graph_pending/items": "a pending row: a verb that answers rows of any kind's fields (not yet modelled)",
    "/$defs/UiKind/properties/ui/anyOf/0": "a kind's `ui` hints block, which the meta-schema checks (ADR 0082) and the UI may ignore",
}


def _walk(node: object, path: str = "") -> Iterator[tuple[str, object]]:
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, f"{path}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk(value, f"{path}/{index}")


def test_no_union_of_objects_without_a_discriminator_and_no_open_object_unlisted(built: Built) -> None:
    """A client cannot narrow `A | B` of two objects without a tag, and `additionalProperties: true` types a reply as anything
    (a2kay-rer8). `T | null` is no union of objects."""
    loose: list[str] = []
    open_: set[str] = set()
    for path, node in _walk(built["schema"]):
        if not isinstance(node, dict):
            continue
        for key in ("anyOf", "oneOf"):
            objects = [b for b in node.get(key, []) if b.get("type") != "null" and ("$ref" in b or b.get("type") == "object")]
            if len(objects) > 1 and "discriminator" not in node:
                loose.append(path)
        if node.get("additionalProperties") is True:
            open_.add(path)
    assert not loose
    assert open_ == set(OPEN_OBJECTS)  # also fails when an entry no longer matches anything: the list stays honest


def test_a_reply_that_depends_on_the_arguments_is_not_one_opaque_schema(built: Built) -> None:
    """`entity_read` and `graph_query` once had `{}` for a schema (a serializer annotated `-> Any` hides its model)."""
    for call in ("entity_read", "graph_query"):
        assert built["schema"]["properties"][call].get("properties"), call
