from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, FieldSpec, IdSpec

if TYPE_CHECKING:
    from pathlib import Path


def _excerpt_owner(tmp_path: Path) -> tuple[str, EntityType]:
    """A ``note`` kind holding ``excerpts: list[excerpt]``, the kernel excerpt kind expanded as a loaded ontology does."""
    from pathlib import Path as _Path  # noqa: PLC0415

    from a2kay.services.ontology_store import OntologyStore  # noqa: PLC0415

    kernel = _Path(__file__).parents[3] / "src/a2kay/bootstrap/plugins/kernel/ontology/excerpt.yml"
    (tmp_path / "excerpt.yml").write_text(kernel.read_text(encoding="utf-8"), encoding="utf-8")
    store = OntologyStore(dir_=tmp_path)
    store.load()
    kind = store.inline_kinds["excerpt"]
    spec = FieldSpec(name="excerpts", type="list[excerpt]", fields=kind.fields, item_key=kind.key)
    schema = EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf", fields=(spec,))
    return "kay://entity/note/call", schema


def test_excerpts_of_one_record_told_apart_by_at_are_distinct_nodes(tmp_path: Path) -> None:
    from a2kay.services.graph.inline_index import inline_items  # noqa: PLC0415

    record = "[[conversation/2026-01-05_10-00-00Z]]"
    owner, schema = _excerpt_owner(tmp_path)
    fm = {
        "excerpts": [
            {"record": record, "at": "20:31", "quote": "Acme sends the draft"},
            {"record": record, "at": "21:20", "quote": "Acme sends the draft by Friday"},
            {"record": record, "at": "21:20", "quote": "same position again"},
        ],
    }
    items = inline_items(owner, schema, fm)
    assert len(items) == 2  # the third repeats an at: one node
    assert len({i.uri for i in items}) == 2
    assert {i.values["at"] for i in items} == {"20:31", "21:20"}
