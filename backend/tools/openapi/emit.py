# ruff: noqa: INP001, SLF001 — a throwaway script of tools/: not a package, and it reuses the contract script's and the server's own private helpers
"""Throwaway (bead a2kay-m41t): the OpenAPI 3.1 document of three verbs, built from the verb registry.

One operation per verb overload: ``entity_read(ref=...)`` answers an ``EntityRead`` and ``entity_read(refs=[...])`` a
``ReadBatchResult``, so the second becomes ``entity_read_batch`` and a client never has to narrow a reply by hand.
Inputs come from the tool's own parameter schema (what MCP validates), replies from the return annotation in
serialization mode, then the contract's lean pass (a member the wire leaves out is not ``required``)."""

from __future__ import annotations

import importlib.util
import inspect
import json
import sys
import typing
from pathlib import Path
from typing import Any

from a2effect.envelope import ErrorEnvelope
from fastmcp.tools import FunctionTool
from pydantic import TypeAdapter

ROOT = Path(__file__).resolve().parents[2]  # backend/
VERBS = ("entity_read", "graph_query", "entity_update")
BATCH_SUFFIX = "_batch"
CONTRACT_SCRIPT = ROOT / "tools" / "contract" / "contract.py"
_REF = "#/components/schemas/{model}"


def _contract() -> Any:
    spec = importlib.util.spec_from_file_location("contract", CONTRACT_SCRIPT)
    if spec is None or spec.loader is None:
        raise ImportError(CONTRACT_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("contract", module)
    spec.loader.exec_module(module)
    return module


def _wire_name(python_name: str) -> str:
    """``type_`` is ``type`` on the wire (a python keyword's alias)."""
    return python_name.removesuffix("_")


def _input(tool_schema: dict[str, Any], overload: Any | None) -> dict[str, Any]:
    """The tool's argument object, narrowed to one overload's own parameters when there is one."""
    schema = json.loads(json.dumps(tool_schema))
    if overload is None:
        return schema
    params = {p.name: p for p in inspect.signature(overload).parameters.values() if p.name != "self"}
    wire = {_wire_name(name): p for name, p in params.items()}
    schema["properties"] = {k: v for k, v in schema["properties"].items() if k in wire}
    schema["required"] = sorted(k for k, p in wire.items() if p.default is inspect.Parameter.empty and k in schema["properties"])
    for name in schema["required"]:  # the overload takes it as a value, never None
        branches = schema["properties"][name].get("anyOf")
        if branches:
            kept = [b for b in branches if b != {"type": "null"}]
            schema["properties"][name] = {k: v for k, v in schema["properties"][name].items() if k not in ("anyOf", "default")} | (
                kept[0] if len(kept) == 1 else {"anyOf": kept}
            )
    # An overload that pins a parameter to None (``refs: None = None``) does not take it.
    for name, p in wire.items():
        if p.annotation in (None, "None") and name in schema["properties"]:
            del schema["properties"][name]
    return schema


def _operations(fn: Any, name: str) -> list[tuple[str, dict[str, Any], Any]]:
    """``(operation id, input schema, return type)`` per overload of ``fn``, or the one signature when it has none."""
    tool = FunctionTool.from_function(fn, name=name)
    overloads = typing.get_overloads(getattr(fn, "__func__", fn))
    if not overloads:
        return [(name, _input(tool.parameters, None), typing.get_type_hints(fn)["return"])]
    return [
        (name if index == 0 else name + BATCH_SUFFIX, _input(tool.parameters, o), typing.get_type_hints(o)["return"])
        for index, o in enumerate(overloads)
    ]


def build_spec(descriptors: list[Any]) -> dict[str, Any]:
    """The document for the ``descriptors`` named in :data:`VERBS`, byte-stable once dumped with sorted keys."""
    schemas: dict[str, Any] = {"ErrorEnvelope": ErrorEnvelope.model_json_schema(ref_template=_REF)}
    schemas.update(schemas["ErrorEnvelope"].pop("$defs", {}))
    paths: dict[str, Any] = {}
    for desc in sorted((d for d in descriptors if d.name in VERBS), key=lambda d: d.name):
        for op_id, args, returns in _operations(desc.fn, desc.name):
            schemas.update(args.pop("$defs", {}))
            reply = TypeAdapter(returns).json_schema(mode="serialization", ref_template=_REF)
            schemas.update(reply.pop("$defs", {}))
            if "$ref" not in reply and "title" in reply:  # a model at the root of the reply is a component like any other
                schemas[reply["title"]] = reply
                reply = {"$ref": _REF.format(model=reply["title"])}
            schemas[f"{op_id}_args"] = args
            problem = {
                "description": "A typed error",
                "content": {"application/problem+json": {"schema": {"$ref": _REF.format(model="ErrorEnvelope")}}},
            }
            paths[f"/api/{op_id}"] = {
                "post": {
                    "operationId": op_id,
                    "description": inspect.getdoc(desc.fn) or "",
                    "x-a2kay-read-only": desc.hints.read_only,
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": _REF.format(model=f"{op_id}_args")}}},
                    },
                    "responses": {
                        "200": {"description": "The verb's reply", "content": {"application/json": {"schema": reply}}},
                        "4XX": problem,
                        "5XX": problem,
                    },
                }
            }
    for node in schemas.values():  # ``type`` and ``id`` of a model with a ``ref`` are read from it and never sent
        props = node.get("properties", {})
        if "ref" in props:
            props.pop("type", None)
            props.pop("id", None)
            node["required"] = [name for name in node.get("required", []) if name in props]
    text = json.dumps(_lean(schemas)).replace("#/$defs/", "#/components/schemas/")
    return {
        "openapi": "3.1.0",
        "info": {"title": "a2kay owner API (experiment)", "version": "0"},
        "paths": paths,
        "components": {"schemas": json.loads(text)},
    }


def _lean(schemas: dict[str, Any]) -> dict[str, Any]:
    """The contract's own pass: a member whose value the wire leaves out when empty is not ``required``."""
    original = json.loads(json.dumps(schemas))
    leaned: dict[str, Any] = _contract()._lean_schema({"$defs": schemas, "properties": {}})["$defs"]
    # A request's required argument is required whatever its type: only a reply is lean.
    return {name: original[name] if name.endswith("_args") else node for name, node in leaned.items()}


def dumps(spec: dict[str, Any]) -> str:
    return json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
