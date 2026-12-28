# ruff: noqa: INP001, T201, E402 — a script: it reports on stdout and imports the package after fixing sys.path
"""Regenerate ``contract/``: what the web UI and the backend meet at (ADR 0078, epic a2kay-bde0).

``contract/schema.json`` is the JSON schema of every reply the UI reads, built from the pydantic wire models
(:mod:`a2kay.wire.models`); ``contract/samples/<call>.json`` is one real reply per call, taken over a throwaway
fictional vault through the owner API's own call path; ``contract/kinds.json`` is the shipped kind names, sorted
(ADR 0082: the UI never names an installed kind, so it learns the list here).

``just contract`` rewrites them; ``--out DIR`` writes them to ``DIR/contract`` instead and touches nothing in the
repo (the gate's ``generated-contract`` step compares that with what is committed). Neither side reads the other's
source: the UI's tests read ``contract/``, and ``tests/tools/contract/test_contract.py`` holds the backend side.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import TypedDict, cast

import httpx

ROOT = Path(__file__).resolve().parents[2]  # backend/
sys.path.insert(0, str(ROOT / "src"))

from page_tsv import Page
from pydantic import TypeAdapter
from ruamel.yaml import YAML

from a2kay.app import Components, build_components, init_vault
from a2kay.core.vault.vault_config import config_path
from a2kay.mcp.server import owner_api
from a2kay.services.search.embed import FAKE_MODELS_ENV
from a2kay.wire.models import (
    ActivityResult,
    EntityRead,
    FindPage,
    HealthResult,
    HistoryStatusResult,
    InstanceInfo,
    IntroResult,
    JobStatusReport,
    JobSummary,
    KindLinksResult,
    OverviewResult,
    ProblemsDigest,
    RecentRow,
    SearchPage,
    UiModel,
    ValidateVaultReport,
    WalkResult,
)

type Schema = dict[str, object]  # one JSON-schema node
type Call = dict[str, str | int | bool]  # a call's arguments, as the owner API takes them
Document = TypedDict(
    "Document",
    {
        "$schema": str,
        "title": str,
        "description": str,
        "type": str,
        "properties": dict[str, Schema],
        "$defs": dict[str, Schema],
    },
)

CONTRACT = ROOT.parent / "contract"  # the repo's: the file the backend and the frontend share
BOOTSTRAP = ROOT / "src" / "a2kay" / "bootstrap"

#: Each call the UI makes, by its owner-API name: the type of its reply, and the arguments the sample is taken with.
#: A verb that answers a list answers the array itself, as its return type says (an empty one is ``[]``).
CALLS: dict[str, tuple[type[object], Call]] = {
    "admin_health": (HealthResult, {}),
    "admin_history_status": (HistoryStatusResult, {}),
    "admin_instance_info": (InstanceInfo, {}),
    "admin_job_status": (JobStatusReport, {}),  # `name` is the first of admin_list_jobs
    "admin_list_jobs": (list[JobSummary], {}),
    "admin_problems": (ProblemsDigest, {}),
    "entity_read": (EntityRead, {"ref": "project/acme-rollout", "full": True}),
    "graph_activity": (ActivityResult, {}),
    "graph_contains": (list[dict[str, object]], {"type": "project", "id": "acme-rollout", "transitive": False}),
    "graph_doctor": (ValidateVaultReport, {}),
    "graph_kind_links": (KindLinksResult, {}),
    "graph_overview": (OverviewResult, {"limit": 50}),
    "graph_pending": (list[dict[str, object]], {}),
    "graph_query": (FindPage, {"type": "project", "limit": 25}),
    "graph_recent": (Page[RecentRow], {"limit": 10}),
    "graph_validate_vault": (ValidateVaultReport, {}),
    "graph_walk": (WalkResult, {"type": "project", "id": "acme-rollout", "steps": 1}),
    "meta_intro": (IntroResult, {}),
    "ontology_ui": (UiModel, {}),
    "search_search": (SearchPage, {"query": "rollout", "limit": 5}),
}


#: A call the owner API refuses, by the name its sample file takes: the verb, the arguments, and the status the reply must carry.
#: The reply is the typed problem every refused call answers (`ErrorEnvelope` in `contract/openapi.json`). It is taken over a
#: vault that enforces sensitivity (ADR 0077), where a private entity is named and never shown: no title, no fields, no body.
REFUSALS: dict[str, tuple[str, Call, int]] = {
    "entity_read_withheld": ("entity_read", {"ref": "person/ada-quill"}, 403),
}


def build_schema() -> Document:
    """One JSON schema whose ``properties`` are the calls and whose ``$defs`` are the models they share."""
    defs: dict[str, Schema] = {}
    properties: dict[str, Schema] = {}
    for call, (model, _) in sorted(CALLS.items()):
        entry = TypeAdapter(model).json_schema(mode="serialization", ref_template="#/$defs/{model}")
        defs.update(entry.pop("$defs", {}))
        properties[call] = entry
    return _lean_schema(
        {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "a2kay owner API replies",
            "description": "Generated by tools/contract/contract.py from a2kay.wire.models; do not edit.",
            "type": "object",
            "properties": properties,
            "$defs": defs,
        }
    )


def _at_least_one(schema: Schema, key: str) -> bool:
    bound = schema.get(key, 0)
    return isinstance(bound, int) and bound >= 1


def _can_be_empty(schema: Schema, defs: dict[str, Schema]) -> bool:
    """Whether a value of this schema can be one the wire leaves out (``None``, ``""``, ``[]``, ``{}``, ``lean_wire.is_empty``).

    ``0`` and ``false`` are present values: a number, an integer, a boolean and an enum of words are never left out."""
    ref = schema.get("$ref")
    if isinstance(ref, str):
        return _can_be_empty(defs[ref.rsplit("/", 1)[-1]], defs)
    if "anyOf" in schema or "oneOf" in schema:
        branches = cast("list[Schema]", schema.get("anyOf", schema.get("oneOf", [])))
        return any(_can_be_empty(branch, defs) for branch in branches)
    if _at_least_one(schema, "minLength") or _at_least_one(schema, "minItems"):  # declared never empty
        return False
    if "const" in schema or "enum" in schema:
        words = cast("list[object]", schema.get("enum", []))
        return None in words or "" in words or schema.get("const") in (None, "")
    return schema.get("type") in ("string", "array", "object", "null") or "type" not in schema


def _lean_schema(schema: Document) -> Document:
    """``schema`` as the wire is: a field whose value can be empty is not ``required``, since the reply leaves an empty value out
    (a2kay-wl94.22: an absent key means empty). A model says what a field is; the wire says when it is not sent."""
    defs = schema["$defs"]
    _lean_nodes([*defs.values(), *schema["properties"].values()], defs)
    return schema


def _lean_nodes(nodes: list[Schema], defs: dict[str, Schema]) -> None:
    for node in nodes:
        properties = cast("dict[str, Schema]", node.get("properties", {}))
        kept = [name for name in cast("list[str]", node.get("required", [])) if not _can_be_empty(properties[name], defs)]
        if kept:
            node["required"] = kept
        else:
            node.pop("required", None)


def _reachable(node: object, schemas: dict[str, Schema], seen: set[str]) -> None:
    """Add to ``seen`` the name of every component schema ``node`` refers to, directly or through another."""
    if isinstance(node, dict):
        children = cast("dict[str, object]", node)
        ref = children.get("$ref")
        if isinstance(ref, str) and (name := ref.rsplit("/", 1)[-1]) not in seen:
            seen.add(name)
            _reachable(schemas[name], schemas, seen)
        for value in children.values():
            _reachable(value, schemas, seen)
    elif isinstance(node, list):
        for item in cast("list[object]", node):
            _reachable(item, schemas, seen)


def _lean_openapi(document: Schema) -> None:
    """The same rule for the reply models of an OpenAPI document: every schema a ``200`` response reaches. A request schema
    (``*_args``) and the error envelope are not replies: what they require, they require."""
    schemas = cast("dict[str, Schema]", cast("Schema", document["components"])["schemas"])
    reachable: set[str] = set()
    for operations in cast("dict[str, Schema]", document["paths"]).values():
        for operation in cast("dict[str, Schema]", operations).values():
            _reachable(cast("Schema", operation["responses"])["200"], schemas, reachable)
    _lean_nodes([schemas[name] for name in sorted(reachable)], schemas)


def build_kinds() -> list[str]:
    """The names of the kinds a2kay ships, the core's and every bundled plugin's, sorted."""
    yaml = YAML(typ="safe")
    files = [*BOOTSTRAP.glob("core/ontology/*.yml"), *BOOTSTRAP.glob("plugins/*/ontology/*.yml")]
    return sorted({str(yaml.load(file.read_text(encoding="utf-8"))["name"]) for file in files})


def _open(root: Path, *, sensitivity: bool = False) -> Components:
    os.environ[FAKE_MODELS_ENV] = "1"
    init_vault("kay-demo", vault_root=root / "vault", config_root=root / "config")
    if sensitivity:
        with config_path(root / "vault").open("a", encoding="utf-8") as config:
            config.write("sensitivity: on\n")
    return build_components("kay-demo", vault_root=root / "vault", config_root=root / "config")


def _fill(c: Components) -> None:
    """A small fictional vault: a project with children, linked notes and a person."""
    e = c.entity_router
    robin = asyncio.run(e.create(type_="person", title="Robin Vale")).ref
    asyncio.run(
        e.create(type_="project", title="Acme Rollout", body="Move the Acme warehouse to the new schedule. Owner: [[" + robin + "]].\n")
    )
    asyncio.run(e.create(type_="project", title="Fabrikam Pilot", body="A pilot beside [[project/acme-rollout]].\n"))
    for title in ("Use one manifest", "Drop the pilot"):
        asyncio.run(
            e.create(
                type_="decision",
                fields={"decided_by": robin, "source_lost": "fixture"},
                title=title,
                parent="project/acme-rollout",
                body="Decided with Robin Vale.\n",
            )
        )


def _replies(c: Components) -> dict[str, object]:
    """Each call of :data:`CALLS` asked of the owner API over HTTP, as the UI asks it; a call it refuses stops the build."""

    async def ask() -> dict[str, object]:
        async def inner(*_: object) -> None:
            return None

        api = await owner_api(c, inner)
        arguments = {name: dict(args) for name, (_, args) in CALLS.items()}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://a2kay.test") as http:
            spec = (await http.get("/openapi.json")).json()

            async def call(name: str, args: Call) -> object:
                if "get" in spec["paths"][f"/v1/{name}"]:
                    reply = await http.get(f"/v1/{name}", params=args)
                else:
                    reply = await http.post(f"/v1/{name}", json=args)
                if not reply.is_success:
                    msg = f"{name} failed over the throwaway vault: {reply.text}"
                    raise RuntimeError(msg)
                return reply.json()

            jobs = cast("list[dict[str, str]]", await call("admin_list_jobs", {}))
            if not jobs:
                msg = f"no job to take a job status of: {jobs}"
                raise RuntimeError(msg)
            arguments["admin_job_status"] = {"name": jobs[0]["name"]}
            return {name: await call(name, args) for name, args in arguments.items()}

    return asyncio.run(ask())


def build_openapi() -> str:
    """The OpenAPI 3.1 document the owner API serves at ``/openapi.json`` (mcp-http); the UI's types and valibot schemas come from it."""

    async def fetch(c: Components) -> str:
        async def inner(*_: object) -> None:
            return None

        api = await owner_api(c, inner)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://a2kay.test") as http:
            return (await http.get("/openapi.json")).text

    with tempfile.TemporaryDirectory() as tmp:
        document = json.loads(asyncio.run(fetch(_open(Path(tmp)))))
    _lean_openapi(cast("Schema", document))
    document["info"]["version"] = "0"  # the running build's own, which a committed copy leaves out
    return _text(document)


def _refusals(c: Components) -> dict[str, object]:
    """Each call of :data:`REFUSALS` asked of the owner API; a reply with another status than the one named stops the build."""

    async def ask() -> dict[str, object]:
        async def inner(*_: object) -> None:
            return None

        api = await owner_api(c, inner)
        replies: dict[str, object] = {}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://a2kay.test") as http:
            for name, (verb, args, status) in REFUSALS.items():
                reply = await http.get(f"/v1/{verb}", params=args)
                if reply.status_code != status:
                    msg = f"{name}: {verb} answered {reply.status_code}, not {status}: {reply.text}"
                    raise RuntimeError(msg)
                replies[name] = reply.json()
        return replies

    return asyncio.run(ask())


def build_samples() -> dict[str, object]:
    """A real reply to each call, over a throwaway vault, by the owner API's own call path; then each refusal, over one that
    enforces sensitivity."""
    with tempfile.TemporaryDirectory() as tmp:
        c = _open(Path(tmp))
        _fill(c)
        samples = _replies(c)
    with tempfile.TemporaryDirectory() as strict:
        c = _open(Path(strict), sensitivity=True)
        asyncio.run(c.entity_router.create(type_="person", title="Ada Quill", fields={"sensitivity": "private"}))
        samples |= _refusals(c)
    return _steady(samples, Path(tmp))


#: What a reply holds that differs from one run to the next, and what a sample shows in its place.
_STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)")
_DAY = re.compile(r"\d{4}-\d\d-\d\d")
_MONTH = re.compile(r'"\d{4}-\d{2}"(?=:)')  # the activity sample is keyed by the month the vault was written in
_VERSION = re.compile(r'("version": ")[0-9a-f]{8}(")')
_BUILD = re.compile(r'("build": ")[^"]*(")')


def _steady(replies: dict[str, object], root: Path) -> dict[str, object]:
    """``replies`` with this run's own marks replaced, so two runs give the same bytes: the throwaway folder's path,
    every timestamp and day (the vault was written just now), each entity version (a hash of its stamped file) and the
    build identity (a commit and a hash of the sources)."""
    text = json.dumps(replies, ensure_ascii=False)
    for path in {str(root), str(root.resolve())}:
        text = text.replace(path.replace("\\", "\\\\"), "/example")
    text = _STAMP.sub("2026-01-15T09:30:00Z", text)
    text = _DAY.sub("2026-01-15", text)
    text = _MONTH.sub('"2026-01"', text)
    text = _VERSION.sub(r"\g<1>0a1b2c3d\g<2>", text)
    text = _BUILD.sub(r"\g<1>0.0.0+example\g<2>", text)
    steady: dict[str, object] = json.loads(text)
    # Rows written in the same second tie on recency: the sample lists them by ref.
    rows = cast("dict[str, list[dict[str, str]]]", steady["graph_recent"])["items"]
    rows.sort(key=lambda row: row["ref"])
    return steady


def _text(value: object) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write(directory: Path, schema: Document, kinds: list[str], samples: dict[str, object], openapi: str) -> None:
    """The contract's files under ``directory``, replacing any there."""
    shutil.rmtree(directory / "samples", ignore_errors=True)
    (directory / "samples").mkdir(parents=True)
    (directory / "schema.json").write_text(_text(schema), encoding="utf-8")
    (directory / "kinds.json").write_text(_text(kinds), encoding="utf-8")
    (directory / "openapi.json").write_text(openapi, encoding="utf-8")
    for call, reply in samples.items():
        (directory / "samples" / f"{call}.json").write_text(_text(reply), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write DIR/contract instead of the repo's contract/ (the gate's drift check)")
    args = parser.parse_args(argv)
    schema, kinds, samples, openapi = build_schema(), build_kinds(), build_samples(), build_openapi()
    write(args.out / "contract" if args.out else CONTRACT, schema, kinds, samples, openapi)
    print(f"wrote contract/: {len(samples)} samples, {len(kinds)} kinds")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
