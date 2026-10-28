"""``read(refs=…)`` (ADR 0074): the plan of its refs, and that a ref reads as a single read of its own."""

from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, Any, cast

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.routers import read_batch
from a2kay.routers.entity import EntityRouter
from a2kay.routers.entity_batch import MAX_ITEMS
from a2kay.routers.read_batch import _ReadItem, plan
from a2kay.wire.models import EntityRead, ItemRefusal, ReadBatchResult, Sensitive
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("refs", "defaults", "argument"),
    [
        ([], {}, "refs"),
        (["a/1"] * (MAX_ITEMS + 1), {}, "refs"),
        (["a/1"], {"ref": "a/2"}, "ref"),
        (["a/1"], {"colour": "red"}, "colour"),
        (["a/1"], {"digest": "often"}, "digest"),
    ],
    ids=["no refs", "too many", "ref beside", "a default no ref takes", "a default of the wrong type"],
)
def test_a_call_wide_fault_refuses_the_whole_call(refs: list[Any], defaults: dict[str, Any], argument: str) -> None:
    with pytest.raises(InvalidArgumentError) as refused:
        plan(refs, defaults)
    assert refused.value.details["argument"].endswith(argument)


def test_the_cap_is_the_other_batch_verbs() -> None:
    assert len(plan(["a/1"] * MAX_ITEMS, {})) == MAX_ITEMS == 100


@pytest.mark.parametrize(
    ("item", "message"),
    [
        ({"section": "plan"}, "refs[0] has no ref"),
        ({"ref": ""}, "refs[0] has no ref"),
        ("", "refs[0] has no ref"),
        ({"ref": "a/1", "colour": "red"}, "refs[0].colour is not an argument an item takes"),
        ({"ref": "a/1", "attach": "x.pdf"}, "refs[0].attach is not an argument an item takes"),
        ({"ref": "a/1", "digest": "often"}, "refs[0].digest"),
        (7, "refs[0] is not a ref or an object"),
        (None, "refs[0] is not a ref or an object"),
    ],
    ids=["no ref", "empty ref", "empty string", "unknown argument", "a local file", "wrong type", "a number", "null"],
)
def test_a_fault_in_one_ref_refuses_that_ref(item: Any, message: str) -> None:
    (each,) = plan([item], {})
    assert each.refusal is not None
    assert message in str(each.refusal)


def test_a_plain_string_is_an_object_with_the_ref_and_an_items_own_values_win_whole() -> None:
    plain, own, cleared = plan(
        ["a/1", {"ref": "a/2", "section": "risks", "digest": False}, {"ref": "a/3", "section": None}],
        {"section": "plan", "digest": True},
    )
    assert plain.args == {"ref": "a/1", "section": "plan", "digest": True}
    assert own.args == {"ref": "a/2", "section": "risks", "digest": False}
    assert cleared.args["section"] is None


def test_the_verb_and_the_item_name_the_same_arguments() -> None:
    """The verb's signature, an item's fields and the defaults the verb sends beside `refs` stay in step."""
    verb = {n for n in inspect.signature(EntityRouter.read).parameters if n not in {"self", "refs"}}
    assert verb == set(_ReadItem.model_fields)


def test_the_defaults_the_verb_sends_are_the_ones_an_item_takes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    sent: dict[str, Any] = {}

    def capture(refs: Any, defaults: dict[str, Any]) -> list[Any]:
        sent.update(defaults)
        return []

    monkeypatch.setattr(read_batch, "plan", capture)
    run(c.entity_router.read(refs=["a/1"], section="s", aspect="x", digest=True, sensitive=Sensitive(level="private", reason="r")))
    assert set(sent) == set(_ReadItem.model_fields) - {"ref"}
    # The empty ones (and a digest left at its default) are no defaults; a `ref` that is empty is none.
    sent.clear()
    run(c.entity_router.read(refs=["a/1"], ref="", section="", aspect="", digest=False))
    assert sent == {}


def test_every_ref_reads_as_the_single_read_of_its_own(tmp_path: Path) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    for n in range(1, 4):
        run(c.entity_router.create(type_="project", id_=str(n), title=f"Project {n}", body=f"## Plan\nStep {n}.\n\n## Risks\nRisk {n}.\n"))
    refs = ["project/1", {"ref": "project/2", "section": "risks"}, {"ref": "project/3", "digest": True}, "project/404"]
    batch = run(c.entity_router.read(refs=refs))
    assert isinstance(batch, ReadBatchResult)
    singles = [
        run(c.entity_router.read(ref="project/1")),
        run(c.entity_router.read(ref="project/2", section="risks")),
        run(c.entity_router.read(ref="project/3", digest=True)),
    ]
    assert batch.results[:3] == singles
    assert all(isinstance(r, EntityRead) for r in batch.results[:3])
    refused = batch.results[3]
    assert isinstance(refused, ItemRefusal)
    assert refused.code == "not_found"


def test_a_ref_that_is_neither_given_nor_refs_is_refused(tmp_path: Path) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    with pytest.raises(InvalidArgumentError, match="read takes a `ref`, or `refs`"):
        run(cast("Any", c.entity_router).read())
