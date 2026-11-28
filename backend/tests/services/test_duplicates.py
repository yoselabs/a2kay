"""Which entities are copies of one another, and which of a pair stays (ADR 0090)."""

from __future__ import annotations

import pytest

from a2kay.services import duplicates
from a2kay.services.graph_store import GraphStore, Node


def _node(id_: str, *, title: str = "Plan", fp: str | None = None, path: bool = True) -> Node:
    return Node(
        uri=f"kay://entity/project/{id_}", type="project", id=id_, title=title, path=f"Projects/{id_}.md" if path else None, create_fp=fp
    )


def _graph(*nodes: Node) -> GraphStore:
    store = GraphStore.open(":memory:")
    for node in nodes:
        store.upsert_node(node)
    return store


def test_copies_are_the_nodes_that_share_a_create_fingerprint() -> None:
    with _graph(_node("1", fp="a"), _node("2", fp="a"), _node("3", fp="b"), _node("4")) as store:
        groups = duplicates.exact_groups(store)
    assert [[n.id for n in g] for g in groups] == [["1", "2"]]


def test_twins_share_a_title_and_are_not_copies() -> None:
    with _graph(_node("1", fp="a"), _node("2", fp="b"), _node("3", title="Other", fp="c"), _node("4", fp="a")) as store:
        groups = duplicates.twin_groups(store)
    assert [[n.id for n in g] for g in groups] == [["1", "2", "4"]]


@pytest.mark.parametrize(
    ("held", "kept"),
    [
        pytest.param({"Projects/9.md"}, "9", id="the one the remote holds"),
        pytest.param({"Projects/2.md", "Projects/9.md"}, "2", id="both held: the lower uri"),
        pytest.param(set[str](), "2", id="neither held: the lower uri"),
    ],
)
def test_the_copy_the_remote_holds_stays(held: set[str], kept: str) -> None:
    group = [_node("2", fp="a"), _node("9", fp="a")]
    assert duplicates.survivor(group, lambda rel: rel in held).id == kept
