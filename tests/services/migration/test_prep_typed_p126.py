"""prep-typed over a corpus the vault partly holds, with the P126 table (p126-conversion)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.cli.migration_typed import P126, prep_typed
from a2kay.services.migration.manifest import Entry, Manifest, validate
from a2kay.services.migration.source_scope import SourceScope
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

F = "Projects/900-acme"

_FILES = {
    "README.md": "---\nkind: project\nid: 900\nname: Acme\n---\nThe venture.\n",
    "research/r1.md": "---\nkind: research\nid: r1\nname: Held\n---\nAlready in the vault.\n",
    "log/observations-2026-05.md": "---\nkind: log\nid: observations-2026-05\n---\nFanned out.\n",
    "findings/F1-robin-said.md": (
        "---\nkind: finding\nid: F1\nname: robin-said\nstatus: confirmed\nobserved: 2026-08-05\nexpires: 2027-02-05\n"
        "conditions: [counted only the public list]\nprobes: [P045]\nkills: [O012]\nsupports: [F2]\nsupersedes: [F2]\n"
        'evidence:\n  - quote: "Robin said it"\n    source: Acme site\n    observed: 2026-08-05\n---\n'
        "# F1 — Robin said it\n\nSee [[F2-old-count]] and [[../research/r1.md]].\n"
    ),
    "findings/F2-old-count.md": (
        "---\nkind: finding\nid: F2\ntitle: Old count\ncreated: 2026-08-01  # from the register\n"
        "status: stub — frontmatter recovered\nwaves_referencing: [W7]\nconditions: >\n  a snapshot\n---\nx\n"
    ),
    "findings/F3-undated.md": "---\nkind: finding\nid: F3\ntitle: Undated\ncreated: unknown  # no date anywhere\n---\nx\n",
    "campaign/W7-count.md": "---\nkind: wave\nid: W7\nstatus: complete\ncreated: 2026-08-01\ntitle: Count the shelf\n---\nReport.\n",
    "campaign/W8-shop.md": "---\nkind: campaign-wave\nid: W8\nwave: 8\nobserved: 2026-08-02\nstatus: complete\n---\nShop.\n",
    "campaign/W7-raw/notes.md": "raw notes\n",
    "campaign/W7-raw/page.html": "<html></html>\n",
    "hypotheses/H1-fabrikam.md": "---\nkind: hypothesis\nid: H1\nname: Fabrikam pays\nstatus: open\n---\nx\n",
    "opportunities/O1-widget.md": "---\nkind: opportunity\nid: O1\nname: Widget\nstatus: live\n---\nx\n",
    "decisions/0003-go.md": "---\nkind: decision\nid: '0003'\ntitle: Go\nstatus: accepted\ncreated: 2026-08-03\n---\nx\n",
    "team/board/grades/K35.md": "---\nkind: grade\ncandidate: K35\nverdict: BLOCKED\n---\nGraded.\n",
}

_HELD = {F, f"{F}/research/r1.md", f"{F}/log/observations-2026-05.md"}


def _run(tmp_path: Path):
    c = init_and_build("p126", vault_root=tmp_path / "v", config_root=tmp_path / "c", pack="kernel")
    root = tmp_path / "k"
    for rel, text in _FILES.items():
        path = root / F / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    manifest = Manifest(tmp_path / "man")
    report = prep_typed(SourceScope(root), F, c.ontology.schemas, manifest, mapping=P126, existing=_HELD)
    return c, manifest, report


def _entries(manifest: Manifest) -> dict[str, Entry]:
    return {e.source_path.removeprefix(f"{F}/"): e for e in manifest.read_entries()}


def _rel(entry: Entry) -> set[tuple[str, str]]:
    return {(r["name"], r["target"].removeprefix(f"{F}/")) for r in entry.relations}


def test_held_sources_are_skipped_and_reported(tmp_path: Path) -> None:
    _, manifest, report = _run(tmp_path)
    e = _entries(manifest)
    assert not {"README.md", "research/r1.md", "log/observations-2026-05.md"} & e.keys()
    assert set(report.existing) == {f"{F}/README.md", f"{F}/research/r1.md", f"{F}/log/observations-2026-05.md"}


def test_entries_hang_under_the_held_project(tmp_path: Path) -> None:
    c, manifest, _ = _run(tmp_path)
    assert {x.parent_source for x in _entries(manifest).values()} == {F}
    assert validate(manifest.dir, known_kinds=set(c.ontology.names()), known_sources=_HELD) == []


def test_a_finding_becomes_a_signal_with_its_evidence_readable(tmp_path: Path) -> None:
    _, manifest, _ = _run(tmp_path)
    e = _entries(manifest)
    f1, f2 = e["findings/F1-robin-said.md"], e["findings/F2-old-count.md"]
    assert (f1.target_kind, str(f1.frontmatter["date"]), f1.frontmatter["strength"]) == ("signal", "2026-08-05", "documented")
    # A slug `name` gives way to the body's heading.
    assert (f1.frontmatter["title"], f2.frontmatter["title"]) == ("F1 — Robin said it", "Old count")
    assert "## Evidence" in f1.clean_body and "Robin said it" in f1.clean_body and "Acme site" in f1.clean_body
    assert "## Caveats" in f1.clean_body and "counted only the public list" in f1.clean_body
    assert f1.frontmatter["extra"]["k_frontmatter"]["kills"] == ["O012"]
    # `created` stands in for a missing `observed`; a stub status leaves the default strength.
    assert str(f2.frontmatter["date"]).startswith("2026-08-01")
    assert "strength" not in f2.frontmatter
    assert "a snapshot" in f2.clean_body


def test_finding_links(tmp_path: Path) -> None:
    _, manifest, report = _run(tmp_path)
    e = _entries(manifest)
    assert ("evidence", "campaign/W7-count.md") in _rel(e["findings/F2-old-count.md"])
    assert ("superseded_by", "findings/F1-robin-said.md") in _rel(e["findings/F2-old-count.md"])
    body = e["findings/F1-robin-said.md"].clean_body
    assert f"⟦k:{F}/findings/F2-old-count.md|F2-old-count⟧" in body
    # Rows of K registers (probes, opportunities) are not files: kept, not reported.
    assert report.dangling == []


def test_other_kinds_and_documents(tmp_path: Path) -> None:
    _, manifest, _ = _run(tmp_path)
    e = _entries(manifest)
    assert e["hypotheses/H1-fabrikam.md"].target_kind == "claim"
    assert e["opportunities/O1-widget.md"].target_kind == "option"
    d = e["decisions/0003-go.md"]
    assert (d.target_kind, str(d.frontmatter["date"]), d.frontmatter["title"]) == ("decision", "2026-08-03", "Go")
    w7, w8 = e["campaign/W7-count.md"], e["campaign/W8-shop.md"]
    assert (w7.target_kind, w7.frontmatter["status"], w7.frontmatter["title"]) == ("artifact", "delivered", "Count the shelf")
    assert (w8.target_kind, w8.frontmatter["status"]) == ("artifact", "delivered")
    assert e["team/board/grades/K35.md"].target_kind == "artifact"


def test_a_nested_raw_folder_is_left_in_the_source(tmp_path: Path) -> None:
    _, manifest, report = _run(tmp_path)
    assert not {"campaign/W7-raw/notes.md", "campaign/W7-raw/page.html"} & _entries(manifest).keys()
    assert {f"{F}/campaign/W7-raw/notes.md", f"{F}/campaign/W7-raw/page.html"} <= set(report.unmapped)


def test_a_finding_with_no_readable_date_is_an_artifact_and_reported(tmp_path: Path) -> None:
    _, manifest, report = _run(tmp_path)
    f3 = _entries(manifest)["findings/F3-undated.md"]
    assert f3.target_kind == "artifact" and "date" not in f3.frontmatter
    assert f3.frontmatter["extra"]["k_frontmatter"]["created"] == "unknown"
    assert report.fallback == [f"{F}/findings/F3-undated.md → artifact: signal needs date"]
