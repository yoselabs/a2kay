"""link-sources: stamp each container with the source folder it came from (k-delta-migration D1-D3)."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from a2kay.core import frontmatter_io
from a2kay.services.migration import link_sources
from a2kay.services.migration.source_scope import SourceScope
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _components(tmp_path: Path) -> Components:
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    c = init_and_build("link", vault_root=vault, config_root=tmp_path / "config", pack="kernel")
    _git(vault, "add", "-A")
    _git(vault, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "bootstrap")
    return c


def _source(tmp_path: Path, *rels: str) -> SourceScope:
    root = tmp_path / "k"
    for rel in rels:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("---\ntitle: x\n---\nbody\n", encoding="utf-8")
    return SourceScope(root)


def _create(c: Components, kind: str, slug: str, **fields: object) -> str:
    """The new entity's uri — what a link-sources plan is keyed by."""
    res = run(c.entity_router.create(type_=kind, id_=slug, title=slug.title(), fields=fields))
    return f"kay://entity/{res.ref}"


def _extra(c: Components, uri_: str) -> dict:
    return dict(run(c.entity_router.read(ref=uri_.removeprefix("kay://entity/"), section="*")).fields.get("extra") or {})


def test_one_match_is_stamped_and_other_extra_kept(tmp_path: Path) -> None:
    c = _components(tmp_path)
    research = _create(c, "research", "alpha", extra={"note": "kept"})
    scope = _source(tmp_path, "Researches/012-alpha/readme.md")
    plan = link_sources.plan(c.layout.vault_root, c.ontology.schemas, scope)
    assert plan.stamps == {research: "Researches/012-alpha"}
    run(link_sources.apply(plan, c.entity_router))
    assert _extra(c, research) == {"note": "kept", "k_source": "Researches/012-alpha"}


def test_two_matches_are_reported_not_written(tmp_path: Path) -> None:
    c = _components(tmp_path)
    project = _create(c, "project", "beta")
    scope = _source(tmp_path, "Projects/052-beta/README.md", "Projects/140-beta/README.md")
    plan = link_sources.plan(c.layout.vault_root, c.ontology.schemas, scope)
    assert plan.stamps == {}
    assert plan.ambiguous == {project: ["Projects/052-beta", "Projects/140-beta"]}


def test_no_match_is_reported(tmp_path: Path) -> None:
    c = _components(tmp_path)
    person = _create(c, "person", "robin-vale")
    plan = link_sources.plan(c.layout.vault_root, c.ontology.schemas, _source(tmp_path, "People/sam-okoro.md"))
    assert plan.unmatched == [person]


def test_a_source_file_matches_too(tmp_path: Path) -> None:
    c = _components(tmp_path)
    person = _create(c, "person", "robin-vale")
    plan = link_sources.plan(c.layout.vault_root, c.ontology.schemas, _source(tmp_path, "People/007-robin-vale.md"))
    assert plan.stamps == {person: "People/007-robin-vale.md"}


def test_a_k_source_naming_nothing_is_replaced(tmp_path: Path) -> None:
    c = _components(tmp_path)
    research = _create(c, "research", "gamma", extra={"k_source": "/"})
    plan = link_sources.plan(c.layout.vault_root, c.ontology.schemas, _source(tmp_path, "Researches/190-gamma/readme.md"))
    assert plan.stamps == {research: "Researches/190-gamma"}


def test_a_k_source_naming_a_real_path_is_left_alone(tmp_path: Path) -> None:
    c = _components(tmp_path)
    _create(c, "research", "gamma", extra={"k_source": "Researches/190-gamma"})
    plan = link_sources.plan(c.layout.vault_root, c.ontology.schemas, _source(tmp_path, "Researches/190-gamma/readme.md"))
    assert plan.stamps == {} and plan.unmatched == [] and plan.ambiguous == {}


def test_an_excluded_candidate_is_never_matched(tmp_path: Path) -> None:
    c = _components(tmp_path)
    project = _create(c, "project", "private")
    _source(tmp_path, "Projects/900-private/README.md")
    scope = SourceScope(tmp_path / "k", exclude=["Projects/900-*/"])
    plan = link_sources.plan(c.layout.vault_root, c.ontology.schemas, scope)
    assert plan.unmatched == [project]


def test_apply_inside_a_batch_is_one_commit(tmp_path: Path) -> None:
    c = _components(tmp_path)
    _create(c, "research", "alpha")
    _create(c, "project", "delta")
    _git(c.layout.vault_root, "add", "-A")
    _git(c.layout.vault_root, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "seed", "--allow-empty")
    before = _git(c.layout.vault_root, "rev-parse", "HEAD").strip()
    scope = _source(tmp_path, "Researches/001-alpha/readme.md", "Projects/002-delta/README.md")
    plan = link_sources.plan(c.layout.vault_root, c.ontology.schemas, scope)

    async def go() -> None:
        async with c.write_scope.batch("migration: link sources", principal="cli"):
            await link_sources.apply(plan, c.entity_router)

    run(go())
    assert _git(c.layout.vault_root, "rev-list", "--count", f"{before}..HEAD").strip() == "1"
    stamped = [p for p in c.layout.vault_root.rglob("README.md") if (frontmatter_io.read(p).frontmatter.get("extra") or {}).get("k_source")]
    assert len(stamped) == 2


def test_dry_run_is_the_plan_alone(tmp_path: Path) -> None:
    c = _components(tmp_path)
    research = _create(c, "research", "alpha")
    link_sources.plan(c.layout.vault_root, c.ontology.schemas, _source(tmp_path, "Researches/001-alpha/readme.md"))
    assert _extra(c, research) == {}


def test_a_tie_goes_to_the_candidate_with_the_vault_folders_number(tmp_path: Path) -> None:
    c = _components(tmp_path)
    project = _create(c, "project", "079-factory")
    scope = _source(tmp_path, "Projects/079-factory/README.md", "Projects/160-factory/README.md")
    plan = link_sources.plan(c.layout.vault_root, c.ontology.schemas, scope)
    assert plan.stamps == {project: "Projects/079-factory"}
