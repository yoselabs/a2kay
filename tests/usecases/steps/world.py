"""Given: the world before the scenario (STEPS.md)."""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
from typing import TYPE_CHECKING, Any

from pytest_bdd import given, parsers, when
from ruamel.yaml import YAML

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.services.files.attachments import ATTACH_DIRS_ENV, ATTACH_SCRATCH_GLOBS_ENV
from a2kay.services.search import chunk, embed
from a2kay.services.search import index as search_index
from tests._vault import install_fixture_plugin

if TYPE_CHECKING:
    from tests.usecases.conftest import Agent

_FILLER_WORDS = "plain filler words keep this part of the body long enough to be cut "
_FILLER = re.compile(r"<filler (\d+)>")
_MIB = 1024 * 1024


@given(parsers.parse('the next action review fails at "{stage}"'))
def _review_failure(agent: Agent, stage: str) -> None:
    assert stage in {"task index", "review decision"}
    store = agent.c.entity_router._store
    method = "_applied" if stage == "task index" else "save"
    original = getattr(store, method)
    armed = True

    def fail_once(*args: Any, **kwargs: Any) -> Any:
        nonlocal armed
        target = (
            any(path.startswith("Tasks/") for path in kwargs.get("changed", ()))
            if stage == "task index"
            else bool(args) and args[0].type == "conversation"
        )
        if armed and target:
            armed = False
            msg = f"injected action review failure at {stage}"
            raise RuntimeError(msg)
        return original(*args, **kwargs)

    agent.monkeypatch.setattr(store, method, fail_once)


def filler(size: int) -> str:
    """`size` characters of filler words, with no line break."""
    return (_FILLER_WORDS * (size // len(_FILLER_WORDS) + 1))[:size]


@given(parsers.re(r"a fresh vault served over MCP(?P<git>, with its history in git)?(?P<sensitivity>, with sensitivity on)?$"))
def _fresh(agent: Agent, git: str | None, sensitivity: str | None) -> None:
    # Every vault is under git; the longer phrase only says the scenario reads its history. The vault
    # enforces sensitivity only when its config.yml says so (off by default), so a scenario about
    # private or restricted content asks for it.
    agent.fresh(sensitivity=sensitivity is not None)
    assert agent.ok("find", {})["total"] == 0


@given(parsers.parse('a fresh vault served over MCP with the test plugin "{plugin}"'))
def _fresh_with_plugin(agent: Agent, plugin: str) -> None:
    # The plugin's aspects are in the vault before the server opens, as an installed plugin's are.
    agent.fresh(plugins=(plugin,))
    assert agent.ok("find", {})["total"] == 0


@given("the search index is not built")
def _index_cold(agent: Agent) -> None:
    # The world builds the index before a text find, as serve's warm service has by the time an agent asks;
    # this keeps it cold, so the find meets what a cold start shows. The first refused find starts the
    # build; it is held until "finishes building", or a tiny vault is built before the next find asks.
    indexes = agent.c.retrieval._indexes  # the world holds the build: the one place a test reaches it
    assert indexes is not None
    release, ensure = threading.Event(), indexes.ensure

    def held() -> None:
        release.wait(30)
        ensure()

    indexes.ensure = held
    agent.extra["cold_index"] = True
    agent.extra["hold_build"] = release
    agent.cleanups.append(release.set)


@when("the server stops while the search index builds")
def _stop_mid_build(agent: Agent) -> None:
    # The held build is let go just after the shutdown begins, so the stores close while it runs.
    held = agent.extra.pop("hold_build")
    threading.Timer(0.2, held.set).start()
    agent.stop()


@when("the search index finishes building")
def _index_built(agent: Agent) -> None:
    agent.warm_index()


@given(parsers.re(r"the search index embeds (?P<amount>one chunk|every chunk)"))
@when(parsers.re(r"the search index embeds (?P<amount>one chunk|every chunk)"))
def _index_embeds(agent: Agent, amount: str) -> None:
    agent.embed(1 if amount == "one chunk" else None)


@given("the embedder counts the texts it computes")
def _embedder_counts(agent: Agent) -> None:
    agent.count_embeds()


@when("the owner deletes the search index and keeps the embed cache")
def _delete_index(agent: Agent) -> None:
    # The index file is derived: losing it (damage, a rebuild) must not cost the embeddings, which the cache holds.
    layout = agent.c.layout
    agent.stop()
    for leftover in layout.search_db.parent.glob(f"{layout.search_db.name}*"):
        leftover.unlink()
    assert layout.embed_cache.exists()


@when("the embed cache is emptied")
def _empty_cache(agent: Agent) -> None:
    layout = agent.c.layout
    agent.stop()
    for leftover in layout.embed_cache.parent.glob(f"{layout.embed_cache.name}*"):
        leftover.unlink()


@when(parsers.parse('the embedding model is replaced by "{name}"'))
def _model_replaced(agent: Agent, name: str) -> None:
    # The built marker names the model: a different model is a different index, so the server's next start rebuilds.
    agent.stop()
    agent.monkeypatch.setattr(embed, "MODEL_NAME", name)
    marker = f"{name}:{embed.EMBED_DIM}:{search_index.SCHEMA_VERSION}:{search_index.FTS_CONFIG}"
    agent.monkeypatch.setattr(search_index, "BUILT_MARKER", marker)


@when("the chunk window is narrowed")
def _window_narrowed(agent: Agent) -> None:
    # A new chunking is new chunk texts: those, and only those, are new to the embedder.
    agent.monkeypatch.setattr(chunk, "CHUNK_CHARS", 40)
    agent.monkeypatch.setattr(chunk, "CHUNK_OVERLAP", 5)


@when("the search index is rebuilt from the vault")
def _index_rebuilt(agent: Agent) -> None:
    out = agent.c.search.build(agent.vault, agent.c.ontology.schemas)
    assert out is not None


@given(parsers.parse('the owner removes the test plugin "{plugin}"'))
@when(parsers.parse('the owner removes the test plugin "{plugin}"'))
def _remove_plugin(agent: Agent, plugin: str) -> None:
    # Deleting a plugin's aspect files is removing it; the server reloads its ontology on the change.
    for aspect in agent.c.layout.aspects_dir.glob(f"{plugin}.*.yml"):
        aspect.unlink()
    agent.c.ontology.load()


@given(parsers.parse('the owner installs the test plugin "{plugin}"'))
@when(parsers.parse('the owner installs the test plugin "{plugin}"'))
def _install_plugin(agent: Agent, plugin: str) -> None:
    install_fixture_plugin(agent.c.layout, plugin)
    agent.c.ontology.load()


@given("a fresh vault served over MCP, reachable from other machines")
def _fresh_remote(agent: Agent) -> None:
    # Served on an address other hosts reach, so the server cannot read the client's files.
    agent.fresh()
    agent.serve(transport="http", host="0.0.0.0")
    assert agent.ok("find", {})["total"] == 0


_JUDGEMENT_RECORDS: dict[str, tuple[str, ...]] = {
    "decision": ("derived_from", "source_lost"),
    "question": ("derived_from", "source_lost"),
    "assessment": ("evidence", "derived_from", "source_lost"),
    "option": ("evidence", "derived_from", "source_lost"),
}


def with_provenance(args: dict[str, Any]) -> dict[str, Any]:
    """A fixture judgement that names no record gets `source_lost: "fixture"` (ADR 0065): a Given sets
    up the world and is not about provenance. A scenario about provenance sends its own `create`."""
    needs = _JUDGEMENT_RECORDS.get(str(args.get("type")))
    fields = args.get("fields")
    if needs is None or (isinstance(fields, dict) and any(name in fields for name in needs)):
        return args
    return {**args, "fields": {**(fields if isinstance(fields, dict) else {}), "source_lost": "fixture"}}


@given(parsers.parse('a {type_} "{title}" with id "{id_}" and body:'))
def _entity(agent: Agent, type_: str, title: str, id_: str, docstring: str) -> None:
    agent.ok("create", with_provenance({"type": type_, "id": id_, "title": title, "body": docstring + "\n"}))


@given(parsers.re(r'an? (?P<type_>\w+) "(?P<title>[^"]+)" with id "(?P<id_>[^"]+)" and a long body:'))
def _long_entity(agent: Agent, type_: str, title: str, id_: str, docstring: str) -> None:
    body = _FILLER.sub(lambda m: filler(int(m.group(1))), docstring) + "\n"
    out = agent.ok("create", with_provenance({"type": type_, "id": id_, "title": title, "body": body}))
    agent.bodies[str(out["ref"])] = body


@given(parsers.re(r'an? (?P<type_>\w+) "(?P<title>[^"]+)" with:'))
def _entity_with(agent: Agent, type_: str, title: str, docstring: str) -> None:
    args: dict[str, Any] = {"type": type_, "title": title, **json.loads(docstring)}
    if "body" not in args and "attach" not in args and agent.expects_body(type_):
        args["body"] = f"Notes on {title}.\n"  # a Given sets up the world; a kind that expects a body gets one
    agent.ok("create", agent.prepare("create", with_provenance(args)))


@given(parsers.parse('a local file "{name}" containing:'))
@when(parsers.parse('the local file "{name}" now contains:'))
def _local_file(agent: Agent, name: str, docstring: str) -> None:
    (agent.files / name).write_text(docstring + "\n")


@given(parsers.parse('a local file "{name}" outside the attach folders containing:'))
def _outside_file(agent: Agent, name: str, docstring: str) -> None:
    # The desk is the only folder a file may be attached from; this one sits beside it.
    agent.monkeypatch.setenv(ATTACH_DIRS_ENV, str(agent.files))
    path = agent.elsewhere / name
    path.write_text(docstring + "\n")
    agent.local_paths[name] = path


@given(parsers.parse('a local file "{name}" in an agent scratchpad containing:'))
def _scratchpad_file(agent: Agent, name: str, docstring: str) -> None:
    # An agent's session scratch folder, beside the desk: only its pattern lets the server read it.
    pad = agent.elsewhere / "claude-1000" / "-home-agent-project" / "d769deaf-session" / "scratchpad"
    pad.mkdir(parents=True)
    agent.monkeypatch.setenv(ATTACH_DIRS_ENV, str(agent.files))
    agent.monkeypatch.setenv(ATTACH_SCRATCH_GLOBS_ENV, str(agent.elsewhere / "claude-*" / "*" / "*" / "scratchpad"))
    (pad / name).write_text(docstring + "\n")
    agent.local_paths[name] = pad / name


def _home_file(agent: Agent, relative: str, name: str, docstring: str) -> None:
    # A home folder of its own beside the desk, so the patterns that start at `~` can be told apart.
    home = agent.elsewhere / "home"
    agent.monkeypatch.setenv("HOME", str(home))
    agent.monkeypatch.setenv(ATTACH_DIRS_ENV, str(agent.files))
    folder = home / relative
    folder.mkdir(parents=True)
    (folder / name).write_text(docstring + "\n")
    agent.local_paths[name] = folder / name


@given(parsers.parse('a local file "{name}" in a Codex worktree containing:'))
def _codex_worktree_file(agent: Agent, name: str, docstring: str) -> None:
    _home_file(agent, ".codex/worktrees/4c25/a2kay", name, docstring)


@given(parsers.parse('a local file "{name}" in the Codex folder outside its worktrees containing:'))
def _codex_other_file(agent: Agent, name: str, docstring: str) -> None:
    _home_file(agent, ".codex/sessions", name, docstring)


@given(parsers.parse('a local file "{name}" in the home folder\'s .ssh containing:'))
def _ssh_file(agent: Agent, name: str, docstring: str) -> None:
    _home_file(agent, ".ssh", name, docstring)


@given(parsers.re(r'a local file "(?P<name>[^"]+)" of (?P<count>\d+) lines like "(?P<template>[^"]+)"'))
def _file_of_lines(agent: Agent, name: str, count: str, template: str) -> None:
    lines = (template.replace("{n}", str(n)) for n in range(1, int(count) + 1))
    (agent.files / name).write_text("\n".join(lines) + "\n")


@given(parsers.re(r'a local file "(?P<name>[^"]+)" of (?P<mib>\d+) MiB of random bytes'))
def _file_of_bytes(agent: Agent, name: str, mib: str) -> None:
    (agent.files / name).write_bytes(os.urandom(int(mib) * _MIB))


@given(parsers.parse('the agent has read "{ref}"'))
def _has_read(agent: Agent, ref: str) -> None:
    agent.ok("read", {"ref": ref})


@given(parsers.parse('someone else retitles "{ref}" to "{title}"'))
def _retitle(agent: Agent, ref: str, title: str) -> None:
    agent.ok("update", agent.prepare("update", {"ref": ref, "title": title}), actor="someone else")


@given(parsers.parse('the owner installs "{count}" fictional discovery plugins with "{kinds}" kinds each'))
def _discovery_plugins(agent: Agent, count: str, kinds: str) -> None:
    marker = YAML(typ="safe").load(agent.c.layout.plugin_marker.read_text())
    for number in range(int(count)):
        plugin = f"catalog{number:02}"
        declared = []
        for index in range(int(kinds)):
            name = f"{plugin}_item{index}"
            schema = EntityType(
                name=name,
                id=IdSpec(type="slug"),
                shape="leaf",
                file_pattern=f"Catalog/{plugin}/{{id}}.md",
                group="items",
                when_to_use="A fictional catalog item.",
            )
            (agent.c.layout.ontology_dir / f"{name}.yml").write_text(schema.model_dump_json())
            declared.append(name)
        marker["installed"].append(plugin)
        marker.setdefault("catalog", {})[plugin] = {
            "description": "Fictional catalog records.",
            "groups": {"items": "Catalog items."},
            "kinds": declared,
        }
    agent.c.layout.plugin_marker.write_text(json.dumps(marker))
    agent.c.ontology.load()


@given(parsers.parse('the owner installs "{count}" fictional discovery skills'))
def _discovery_skills(agent: Agent, count: str) -> None:
    for number in range(int(count)):
        fields = {"description": "Sorts fictional harbor notes. Use when notes need sorting.", "status": "active"}
        create = agent.c.entity_router.create
        asyncio.run(create(type_="skill", id_=f"skill{number:02}", title=f"Skill {number}", fields=fields, body="Guidance.\n"))


@given(parsers.parse('the owner registers a fictional kind with "{count}" queryable fields'))
def _wide_query_kind(agent: Agent, count: str) -> None:
    agent.c.ontology.upsert(
        EntityType(
            name="catalog_record",
            id=IdSpec(type="slug"),
            shape="leaf",
            file_pattern="FictionalRecords/{id}.md",
            when_to_use="Fictional catalog records.",
            fields=[
                FieldSpec(name=f"field_{i}", type="string", enum=("fictional-a", "fictional-b", "fictional-c")) for i in range(int(count))
            ],
        )
    )
