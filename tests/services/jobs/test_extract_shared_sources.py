"""The bibliography extraction job (migrate-researches-projects, option A).

Driven against a **real** `JobContext` over a real `EntityRouter`, like the adopt
sweep: the job's whole value is that it produces genuine `source` entities at the
`Sources/{id}-{slug}.md` path the numbered test plugin declares, so a fake `create` would prove
nothing.

The two behaviours worth guarding are the ones a migration gets wrong expensively:

* **dry-run is the default** — this runs against a knowledge base built over three
  years, and it must be readable before it is believed;
* **only multiply-cited citations are promoted** — the survey measured 651 of 687 as
  single-owner, and promoting those would be the noise the constitution forbids.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from a2kay.bootstrap.jobs import extract_shared_sources
from a2kay.core.layout import VaultLayout
from a2kay.jobsdk.ctx import JobContext
from a2kay.routers.entity import EntityRouter
from a2kay.services.audit_middleware import AuditEmitter
from a2kay.services.audit_store import AuditStore
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService
from tests._vault import install_plugin

if TYPE_CHECKING:
    from pathlib import Path


class _World:
    def __init__(self, ctx: JobContext, vault: Path) -> None:
        self.ctx = ctx
        self.vault = vault

    def run(self, **args: Any) -> dict[str, Any]:
        return extract_shared_sources.run(self.ctx, args)

    def cite(self, owner: str, *, title: str, url: str, extra: str = "") -> None:
        p = self.vault / owner / "sources.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"### {title}\n- **URL:** {url}\n{extra}", encoding="utf-8")

    def sources_on_disk(self) -> list[Path]:
        return sorted((self.vault / "Sources").glob("*.md"))


def _world(tmp_path: Path, monkeypatch: Any) -> _World:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_plugin(layout, plugin="numbered")  # numbered declares Sources/{id}-{slug}.md
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    audit = AuditStore.open(layout.audit_log)
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    router.audit = AuditEmitter(store=audit, instance="kay-test")
    ctx = JobContext(entity_router=router, graph_router=object(), meta_router=object())  # type: ignore[arg-type]
    monkeypatch.setenv("A2KAY_VAULT", str(layout.vault_root))
    return _World(ctx, layout.vault_root)


def _shared(w: _World, url: str = "https://x.test/spec") -> None:
    w.cite("Researches/1-a", title="MCP spec", url=url)
    w.cite("Researches/2-b", title="The MCP specification", url=url)


# --- dry run is the default --------------------------------------------------


def test_dry_run_is_the_default_and_writes_nothing(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    _shared(w)

    out = w.run()
    assert out["dry_run"] is True
    assert out["shared_found"] == 1
    assert out["created"] == 0
    assert w.sources_on_disk() == []
    # It still reports exactly what it would do, in reviewable form.
    assert out["proposals"][0]["cited_by"] == ["Researches/1-a", "Researches/2-b"]
    assert out["proposals"][0]["created"] is False


def test_apply_creates_the_entity_at_the_declared_path(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    _shared(w)

    out = w.run(apply=True)
    assert (out["dry_run"], out["created"]) == (False, 1)
    (written,) = w.sources_on_disk()
    assert written.name.endswith("-the-mcp-specification.md")
    text = written.read_text(encoding="utf-8")
    assert "type: source" in text
    assert "https://x.test/spec" in text


# --- the filter is the point -------------------------------------------------


def test_a_single_owner_citation_is_never_promoted(tmp_path: Path, monkeypatch: Any) -> None:
    """651 of 687 real citations look like this. They stay prose."""
    w = _world(tmp_path, monkeypatch)
    w.cite("Researches/1-a", title="Solo", url="https://x.test/solo")

    out = w.run(apply=True)
    assert (out["shared_found"], out["created"]) == (0, 0)
    assert w.sources_on_disk() == []


def test_min_owners_can_be_raised(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    _shared(w)
    assert w.run(min_owners=3)["shared_found"] == 0


def test_the_bibliographies_are_never_edited(tmp_path: Path, monkeypatch: Any) -> None:
    """Prose stays exactly as authored; this only adds entities beside it."""
    w = _world(tmp_path, monkeypatch)
    _shared(w)
    before = (w.vault / "Researches/1-a/sources.md").read_bytes()

    w.run(apply=True)
    assert (w.vault / "Researches/1-a/sources.md").read_bytes() == before


# --- re-running ---------------------------------------------------------------


def test_rerunning_does_not_duplicate_and_does_not_abort(tmp_path: Path, monkeypatch: Any) -> None:
    """A re-run re-sends the same create under the same explicit id: the create dedupe
    answers it with the entity already promoted (entity-crud), so nothing doubles and
    nothing errors."""
    w = _world(tmp_path, monkeypatch)
    _shared(w)
    w.run(apply=True)
    (first,) = w.sources_on_disk()
    before = first.read_bytes()

    second = w.run(apply=True)
    assert second["created"] == 0, "a deduplicated create (changed=False) promoted nothing"
    assert "error" not in second["proposals"][0]
    assert w.sources_on_disk() == [first]
    assert first.read_bytes() == before


def test_an_unconfigured_vault_is_a_clean_no_op(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    monkeypatch.delenv("A2KAY_VAULT", raising=False)
    assert w.run() == {"created": 0, "skipped": "no vault configured"}
