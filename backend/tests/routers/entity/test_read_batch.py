"""``read(refs=…)`` (ADR 0074): the plan of its refs, and that a ref reads as a single read of its own."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import itertools
from typing import TYPE_CHECKING

import pytest

from a2kay.core.lean_reply import wire_json
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.routers import read_batch
from a2kay.routers.entity import EntityRouter
from a2kay.routers.read_batch import MAX_REFS, _ReadItem, plan
from a2kay.wire.models import EntityRead, ItemRefusal, ReadBatchResult, Sensitive
from tests._helpers import as_sent, as_str, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("refs", "defaults", "argument"),
    [
        ([], {}, "refs"),
        (["a/1"] * (MAX_REFS + 1), {}, "refs"),
        (["a/1"], {"ref": "a/2"}, "ref"),
        (["a/1"], {"colour": "red"}, "colour"),
        (["a/1"], {"outline": "often"}, "outline"),
    ],
    ids=["no refs", "too many", "ref beside", "a default no ref takes", "a default of the wrong type"],
)
def test_a_call_wide_fault_refuses_the_whole_call(refs: list[object], defaults: dict[str, object], argument: str) -> None:
    with pytest.raises(InvalidArgumentError) as refused:
        plan(refs, defaults)
    assert as_str(refused.value.details["argument"]).endswith(argument)


def test_the_cap_is_twenty_refs_and_the_refusal_says_to_send_fewer() -> None:
    assert len(plan(["a/1"] * MAX_REFS, {})) == MAX_REFS == 20
    with pytest.raises(InvalidArgumentError, match="1 to 20 entries; send fewer"):
        plan(["a/1"] * (MAX_REFS + 1), {})


@pytest.mark.parametrize(
    ("item", "message"),
    [
        ({"section": "plan"}, "refs[0] has no ref"),
        ({"ref": ""}, "refs[0] has no ref"),
        ("", "refs[0] has no ref"),
        ({"ref": "a/1", "colour": "red"}, "refs[0].colour is not an argument an item takes"),
        ({"ref": "a/1", "attach": "x.pdf"}, "refs[0].attach is not an argument an item takes"),
        ({"ref": "a/1", "outline": "often"}, "refs[0].outline"),
        (7, "refs[0] is not a ref or an object"),
        (None, "refs[0] is not a ref or an object"),
    ],
    ids=["no ref", "empty ref", "empty string", "unknown argument", "a local file", "wrong type", "a number", "null"],
)
def test_a_fault_in_one_ref_refuses_that_ref(item: object, message: str) -> None:
    (each,) = plan([item], {})
    assert each.refusal is not None
    assert message in str(each.refusal)


def test_a_plain_string_is_an_object_with_the_ref_and_an_items_own_values_win_whole() -> None:
    plain, own, cleared = plan(
        ["a/1", {"ref": "a/2", "section": "risks", "outline": False}, {"ref": "a/3", "section": None}],
        {"section": "plan", "outline": True},
    )
    assert plain.args == {"ref": "a/1", "section": "plan", "outline": True}
    assert own.args == {"ref": "a/2", "section": "risks", "outline": False}
    assert cleared.args["section"] is None


def test_the_verb_and_the_item_name_the_same_arguments() -> None:
    """The verb's signature, an item's fields and the defaults the verb sends beside `refs` stay in step."""
    # `full` is the owner API's whole-body read of one ref: a verb argument no item (and no agent) takes.
    verb = {n for n in inspect.signature(EntityRouter.read).parameters if n not in {"self", "refs", "full"}}
    assert verb == set(_ReadItem.model_fields)


def test_the_defaults_the_verb_sends_are_the_ones_an_item_takes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    sent: dict[str, object] = {}

    def capture(refs: object, defaults: dict[str, object]) -> list[object]:
        sent.update(defaults)
        return []

    monkeypatch.setattr(read_batch, "plan", capture)
    run(c.entity_router.read(refs=["a/1"], section="s", aspect="x", outline=True, sensitive=Sensitive(level="private", reason="r")))
    assert set(sent) == set(_ReadItem.model_fields) - {"ref"}
    # The empty ones (and an outline left at its default) are no defaults; a `ref` that is empty is none.
    sent.clear()
    run(c.entity_router.read(refs=["a/1"], ref="", section="", aspect="", outline=False))
    assert sent == {}


def test_every_ref_reads_as_the_single_read_of_its_own(tmp_path: Path) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    for n in range(1, 4):
        run(c.entity_router.create(type_="project", id_=str(n), title=f"Project {n}", body=f"## Plan\nStep {n}.\n\n## Risks\nRisk {n}.\n"))
    refs: list[str | dict[str, object]] = [
        "project/1",
        {"ref": "project/2", "section": "risks"},
        {"ref": "project/3", "outline": True},
        "project/404",
    ]
    batch = run(c.entity_router.read(refs=refs))
    assert isinstance(batch, ReadBatchResult)
    singles = [
        run(c.entity_router.read(ref="project/1")),
        run(c.entity_router.read(ref="project/2", section="risks")),
        run(c.entity_router.read(ref="project/3", outline=True)),
    ]
    assert batch.results[:3] == singles
    assert all(isinstance(r, EntityRead) for r in batch.results[:3])
    refused = batch.results[3]
    assert isinstance(refused, ItemRefusal)
    assert refused.code == "not_found"


def test_a_ref_that_is_neither_given_nor_refs_is_refused(tmp_path: Path) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    with pytest.raises(InvalidArgumentError, match="read takes a `ref`, or `refs`"):
        run(as_sent(c.entity_router.read))


def test_reads_stop_at_the_reply_budget_and_the_rest_are_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    for n in range(1, 5):
        run(c.entity_router.create(type_="project", id_=str(n), title=f"Project {n}", body="## Plan\n" + "word " * 400))
    one = len(wire_json(run(c.entity_router.read(ref="project/1")).model_dump(mode="json")).encode())
    # Room for one read and a little: the second is read (the total was under), the third is not.
    monkeypatch.setattr(read_batch, "REPLY_BYTES", one + 1)
    reads: list[str] = []
    real = c.entity_router.read

    async def counting(**args: object) -> object:
        reads.append(as_str(args["ref"]))
        return await as_sent(real, **args)

    monkeypatch.setattr(c.entity_router, "read", counting)
    refs: list[str | dict[str, object]] = ["project/1", "project/404", "project/2", "project/3", "project/4"]
    batch = run(real(refs=refs))
    assert isinstance(batch, ReadBatchResult)
    first, missing, second, third, fourth = batch.results
    assert isinstance(first, EntityRead)
    assert isinstance(missing, ItemRefusal)
    assert missing.code == "not_found"
    assert isinstance(second, EntityRead)
    for refused in (third, fourth):
        assert isinstance(refused, ItemRefusal)
        assert refused.code == "reply_too_large"
        assert refused.details == {"read": 2, "left": 2}
    assert reads == ["project/1", "project/404", "project/2"]


def test_the_loop_gets_a_turn_between_refs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Event-staged: a ticker counts its turns; a read that never awaits must still be followed by one."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    turns = 0
    seen: list[int] = []

    async def read_one(**_: object) -> EntityRead:
        seen.append(turns)  # no await in here: a store read runs inline on the loop
        return EntityRead(ref="project/1")

    async def ticker() -> None:
        nonlocal turns
        while True:
            turns += 1
            await asyncio.sleep(0)

    async def scenario() -> None:
        tick = asyncio.create_task(ticker())
        await c.entity_router._read_each(["project/1"] * 5, {})
        tick.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await tick

    monkeypatch.setattr(c.entity_router, "read", read_one)
    asyncio.run(scenario())
    assert len(seen) == 5
    assert all(later > earlier for earlier, later in itertools.pairwise(seen))


def test_a_refused_item_names_its_own_place_in_the_call(tmp_path: Path) -> None:
    """a2kay-6cwt readability run 2: ``aspect`` for the third ref could not be told from the first's; it is ``refs[2].aspect``."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    run(c.entity_router.create(type_="project", id_="1", title="Harbor", body="Notes.\n"))
    refs: list[str | dict[str, object]] = ["project/1", {"ref": "project/1", "digets": True}, {"ref": "project/1", "aspect": "nope"}]
    batch = run(c.entity_router.read(refs=refs))
    assert isinstance(batch, ReadBatchResult)
    _ok, typo, aspect = batch.results
    assert isinstance(typo, ItemRefusal)
    assert isinstance(aspect, ItemRefusal)
    assert (typo.details or {})["argument"] == "refs[1].digets"
    assert (aspect.details or {})["argument"] == "refs[2].aspect"
