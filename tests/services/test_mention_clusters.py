"""Which mentions are a missing field, and which are just prose.

`body-links-are-mentions` decided a body `[[link]]` is prose and never blocks. Some
of them are not prose: they are a relation the schema has no field for, so the
author put it in a sentence because there was nowhere else. This report separates
the two by reading what people actually wrote, rather than by warning them while
they write it.

The discriminator is two numbers, not one. A missing field is high `coverage`
(most entities of the type do it) AND `per_source` near 1 (each names exactly one
target) — a `1`/`0..1` relation in disguise. Prose cross-referencing is also high
coverage, but names many targets per source.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING

from a2kay.services.schema_suggestions import MentionCluster, SchemaSuggestions
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault


def _note(v: Vault, name: str, body: str = "", extra: str = "") -> None:
    v.write(f"Notes/{name}.md", f"---\ntype: note\ntitle: {name}\n{extra}---\n{body}\n")


def _cluster(rows: list[MentionCluster], source: str, target: str) -> MentionCluster | None:
    return next((r for r in rows if r.source_type == source and r.target_type == target), None)


def test_a_one_to_one_relation_written_in_prose_is_surfaced(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    for n in range(6):
        v.write(f"People/{n:03}-p{n}/README.md", f"---\ntype: person\ntitle: P{n}\n---\n")
    for n in range(6):
        _note(v, f"n{n}", f"Owned by [[person/{n}]].")
    for n in range(6, 10):
        _note(v, f"n{n}", "Nothing linked here.")
    v.reindex()
    row = _cluster(SchemaSuggestions(v.graph.connection()).mention_clusters(min_sources=5), "note", "person")
    assert row is not None
    assert row.sources == 6
    assert row.of_type == 10
    assert row.coverage == 0.6
    assert row.per_source == 1.0


def test_prose_cross_referencing_shows_many_targets_per_source(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    for n in range(10):
        v.write(f"People/{n:03}-p{n}/README.md", f"---\ntype: person\ntitle: P{n}\n---\n")
    for n in range(5):
        _note(v, f"n{n}", " ".join(f"[[person/{k}]]" for k in range(4)))
    v.reindex()
    row = _cluster(SchemaSuggestions(v.graph.connection()).mention_clusters(min_sources=5), "note", "person")
    assert row is not None
    assert row.per_source == 4.0  # the shape that is NOT a missing field


def test_an_already_modelled_pair_is_not_reported(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    for n in range(6):
        v.write(f"People/{n:03}-p{n}/README.md", f"---\ntype: person\ntitle: P{n}\n---\n")
        _note(v, f"n{n}", f"Owned by [[person/{n}]].", extra=f"about: '[[person/{n}]]'\n")
    v.reindex()
    assert _cluster(SchemaSuggestions(v.graph.connection()).mention_clusters(min_sources=5), "note", "person") is None


def test_the_long_tail_is_suppressed(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    for n in range(2):
        v.write(f"People/{n:03}-p{n}/README.md", f"---\ntype: person\ntitle: P{n}\n---\n")
        _note(v, f"n{n}", f"Owned by [[person/{n}]].")
    v.reindex()
    assert _cluster(SchemaSuggestions(v.graph.connection()).mention_clusters(min_sources=5), "note", "person") is None
    assert _cluster(SchemaSuggestions(v.graph.connection()).mention_clusters(min_sources=2), "note", "person") is not None


def test_an_unresolved_mention_contributes_to_nothing(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    for n in range(6):
        _note(v, f"n{n}", "Owned by [[nobody-by-this-name]].")
    v.reindex()
    assert SchemaSuggestions(v.graph.connection()).mention_clusters(min_sources=1) == []


def test_rows_are_ordered_so_the_missing_field_shape_rises(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    for n in range(8):
        v.write(f"People/{n:03}-p{n}/README.md", f"---\ntype: person\ntitle: P{n}\n---\n")
        v.write(f"Companies/{n:03}-c{n}/README.md", f"---\ntype: company\ntitle: C{n}\n---\n")
    # every note names exactly one person (a field), and some name many companies (prose)
    for n in range(8):
        body = f"Owned by [[person/{n}]]. " + (" ".join(f"[[company/{k}]]" for k in range(4)) if n < 5 else "")
        _note(v, f"n{n}", body)
    v.reindex()
    rows = SchemaSuggestions(v.graph.connection()).mention_clusters(min_sources=5)
    pairs = [(r.source_type, r.target_type) for r in rows]
    assert pairs.index(("note", "person")) < pairs.index(("note", "company"))


def test_the_verb_returns_the_same_rows_as_the_store(tmp_path: Path) -> None:
    from a2kay.routers.graph import GraphRouter  # noqa: PLC0415 — router import kept local to this test
    from tests._helpers import run  # noqa: PLC0415

    v = build_vault(tmp_path)
    for n in range(6):
        v.write(f"People/{n:03}-p{n}/README.md", f"---\ntype: person\ntitle: P{n}\n---\n")
        _note(v, f"n{n}", f"Owned by [[person/{n}]].")
    v.reindex()
    router = GraphRouter(graph=v.graph, validation=v.validation(), vault=v.root)
    # The verb returns wire rows (MentionClusterRow); the feature returns the typed
    # clusters they are mapped from. Same data.
    clusters = SchemaSuggestions(v.graph.connection()).mention_clusters(min_sources=5)
    assert [r.model_dump() for r in run(router.mention_clusters(min_sources=5))] == [asdict(c) for c in clusters]


def test_the_verb_defaults_to_suppressing_the_tail(tmp_path: Path) -> None:
    from a2kay.routers.graph import GraphRouter  # noqa: PLC0415
    from tests._helpers import run  # noqa: PLC0415

    v = build_vault(tmp_path)
    for n in range(3):
        v.write(f"People/{n:03}-p{n}/README.md", f"---\ntype: person\ntitle: P{n}\n---\n")
        _note(v, f"n{n}", f"Owned by [[person/{n}]].")
    v.reindex()
    router = GraphRouter(graph=v.graph, validation=v.validation(), vault=v.root)
    assert run(router.mention_clusters()) == []  # 3 sources < the default 5
    assert run(router.mention_clusters(min_sources=3)) != []
