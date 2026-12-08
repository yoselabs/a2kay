"""A filter on ``find`` narrows the answer; it never empties it by accident.

Two silent empties a cold agent hit on the real vault (2026-10-06 review):

- a link field compared as text: ``where={"people": "person/105"}`` matched nothing, because
  the store keeps the file's spelling (``[[person/105|Name]]``), while ``counts=[people]``
  counted 28 calls for the same person;
- the related tier ranked the whole vault, then dropped what the filters rule out: a narrow
  filter (``type``, ``backlinks_of``, ``where``) left nothing of the top candidates.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError
from a2kay.services.search import fuzzy
from tests._helpers import decider, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.wire.models import FindPage


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _refs(page: FindPage) -> list[str]:
    return [row.ref for row in page.items]


def _calls_with_robin(c: Components) -> None:
    run(c.entity_router.create(type_="person", id_="1", title="Robin Vale"))
    run(c.entity_router.create(type_="person", id_="2", title="Sam Okafor"))
    fields: dict[str, object] = {"started_at": "2026-05-14T10:00:00Z", "people": ["[[person/1|Robin Vale]]"]}
    run(c.entity_router.create(type_="conversation", id_="2026-05-14_10-00-00Z", title="Harbor sync", fields=fields, body="Notes.\n"))
    fields = {"started_at": "2026-05-15T10:00:00Z", "people": ["[[person/2|Sam Okafor]]"]}
    run(c.entity_router.create(type_="conversation", id_="2026-05-15_10-00-00Z", title="Pricing", fields=fields, body="Notes.\n"))


def test_a_link_field_matches_the_entity_by_ref_or_by_name(c: Components) -> None:
    _calls_with_robin(c)

    by_ref = run(c.graph_router.query(type_="conversation", where={"people": "person/1"}))
    by_name = run(c.graph_router.query(type_="conversation", where={"people": "Robin Vale"}))
    without = run(c.graph_router.query(type_="conversation", where={"people!=": "person/1"}))

    assert _refs(by_ref) == ["conversation/2026-05-14_10-00-00Z"]
    assert _refs(by_name) == ["conversation/2026-05-14_10-00-00Z"]
    assert _refs(without) == ["conversation/2026-05-15_10-00-00Z"]
    assert by_ref.total == 1


@pytest.mark.parametrize(
    ("where", "code"),
    [
        pytest.param({"people": "person/999"}, "not_found", id="naming_no_entity"),
        pytest.param({"people>=": "person/1"}, "invalid_filter", id="takes_only_equality"),
    ],
)
def test_a_link_field_filter_is_refused(c: Components, where: dict[str, object], code: str) -> None:
    _calls_with_robin(c)

    with pytest.raises(A2KayError) as exc:
        run(c.graph_router.query(type_="conversation", where=where))
    assert exc.value.code == code


def test_the_related_tier_searches_inside_the_filters(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    # Each leg keeps a small pool, so the inbox items fill it before the decision can enter.
    monkeypatch.setattr(fuzzy, "POOL", 2)
    for i in range(3):
        body = "Harbor sync options: harbor sync, harbor sync, harbor sync."
        run(c.entity_router.create(type_="inbox", id_=str(i + 1), title=f"Harbor sync note {i}", body=body))
    run(c.entity_router.create(type_="project", id_="1", title="Checkout", body="Notes.\n"))
    run(
        c.entity_router.create(
            type_="decision",
            fields=decider(c.entity_router),
            title="Keep the handset offline",
            parent="project/1",
            body="The harbor stays offline.",
        )
    )

    page = run(c.graph_router.query(text="harbor sync options", type_="decision"))

    assert [(row.ref.split("/")[0], row.match) for row in page.items] == [("decision", "related")]
