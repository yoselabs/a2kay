"""Given or When: what the actors do (STEPS.md). `{actor} calls "{tool}" with:` is the shelf's
(`mcp_steps.steps`, imported by the conftest)."""

from __future__ import annotations

import ast
import asyncio
import json
from typing import TYPE_CHECKING

from mcp_steps import refusal_of
from pytest_bdd import given, parsers, when

from tests._helpers import as_map, as_str, dig, maps, reply_of
from tests.usecases.steps.world import with_provenance

if TYPE_CHECKING:
    from mcp_steps import JsonObject

    from tests.usecases.conftest import Agent


@when("two reviewers submit this action decision concurrently:")
def _concurrent_reviews(agent: Agent, docstring: str) -> None:
    args = agent.prepare("update", json.loads(docstring))
    clients = [agent.session(actor) for actor in ("the agent", "someone else")]

    async def submit() -> list[str]:
        results = await asyncio.gather(*(client.call_tool("update", args, raise_on_error=False) for client in clients))
        tasks: list[str] = []
        for client, result in zip(clients, results, strict=True):
            response = result
            if result.is_error:
                assert refusal_of(result)["code"] == "version_conflict"
                current = reply_of(await client.call_tool("read", {"ref": args["ref"]}))
                response = await client.call_tool("update", {**args, "version": dig(current, "meta", "version")})
            tasks.append(str(dig(reply_of(response), "task", "ref")))
        return tasks

    agent.last = {"tasks": agent.runner.run(submit())}
    agent.error = None


@given(parsers.re(r"the agent creates (?P<count>\d+) (?P<type_>\w+) entities with:"))
@when(parsers.re(r"the agent creates (?P<count>\d+) (?P<type_>\w+) entities with:"))
def _creates_many(agent: Agent, count: str, type_: str, docstring: str) -> None:
    for i in range(1, int(count) + 1):
        args: JsonObject = {"type": type_, **json.loads(docstring.replace("{i}", str(i)))}
        agent.ok("create", agent.prepare("create", with_provenance(args)))


@when(parsers.parse('the agent runs the route "{ask}"'))
def _route(agent: Agent, ask: str) -> None:
    assert agent.intro is not None, "no intro(kinds=[…]) to take the route from"
    kinds = maps(agent.intro["kinds"])
    routes = {as_str(r["ask"]): as_str(r["call"]) for kind in kinds for r in maps(kind.get("routes", []))}
    assert ask in routes, f"no route {ask!r}: {list(routes)}"
    call = ast.parse(routes[ask], mode="eval").body
    assert isinstance(call, ast.Call)
    assert isinstance(call.func, ast.Name)
    args = {str(kw.arg): ast.literal_eval(kw.value) for kw in call.keywords}
    agent.call(call.func.id, args)


@when(parsers.re(r'the agent reads "(?P<ref>[^"]+)"'))
def _reads(agent: Agent, ref: str) -> None:
    agent.call("read", {"ref": ref})


@when(parsers.parse('the agent reads resource "{uri}"'))
def _reads_resource(agent: Agent, uri: str) -> None:
    agent.read_resource(uri)


@when("the agent reads the first result")
def _reads_first(agent: Agent) -> None:
    assert agent.found, "the last find returned nothing"
    agent.call("read", {"ref": agent.found[0]["ref"]})


@when("the agent reads the section the first result points at")
def _read_hit_section(agent: Agent) -> None:
    hit = agent.found[0]
    agent.ok("read", {"ref": hit["ref"], "section": dig(hit, "passages", 0, "section")})


@when(parsers.parse('the agent reads section "{section}" of "{ref}"'))
def _read_section(agent: Agent, section: str, ref: str) -> None:
    agent.call("read", {"ref": ref, "section": section})


@when(parsers.parse('the agent finds "{text}"'))
def _find(agent: Agent, text: str) -> None:
    agent.ok("find", {"text": text})


@when(parsers.parse('the agent attaches "{name}" to "{ref}"'))
def _attach(agent: Agent, name: str, ref: str) -> None:
    agent.ok("update", agent.prepare("update", {"ref": ref, "attach": {"local_file": name}}))


@when(parsers.parse('the agent attaches "{name}" to "{ref}" with the version it read'))
def _attach_stale(agent: Agent, name: str, ref: str) -> None:
    args: JsonObject = {"ref": ref, "version": "$version_read", "attach": {"local_file": name}}
    agent.call("update", agent.prepare("update", args))


@when(parsers.parse('the agent reads attachment "{name}" of "{ref}" as text'))
def _read_attachment(agent: Agent, name: str, ref: str) -> None:
    agent.ok("attachment", {"ref": ref, "name": name, "format": "text"})


@when("the agent inspects connection instructions")
def _connection_instructions(agent: Agent) -> None:
    initialized = agent.session().initialize_result
    assert initialized is not None
    agent.last = {"instructions": initialized.instructions}


@when("the agent follows the intro continuation with:")
def _continue_intro(agent: Agent, docstring: str) -> None:
    last = agent.reply()
    following = as_map(last.get("next_call") or as_map(last["catalog"])["next"])
    agent.call(as_str(following["tool"]), {**as_map(following["args"]), **json.loads(docstring)})


@when(parsers.parse('the agent follows the discovery choice "{name}"'))
def _discovery_choice(agent: Agent, name: str) -> None:
    [card] = [card for card in maps(as_map(agent.reply()["catalog"])["items"]) if card["name"] == name]
    agent.ok(as_str(dig(card, "next", "tool")), as_map(dig(card, "next", "args")))
