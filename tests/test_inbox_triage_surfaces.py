"""Unlinked inbox files are surfaced for triage (attachment-inbox, design D8).

Two nags, because one is a prompt and the other is a check:

* `meta.intro`'s `inbox` section is what makes a session *ask* ("3 new files
  arrived since we last talked").
* `graph.validate_vault`'s `unlinked_inbox` findings make the condition
  verifiable, so the drop folder cannot rot into a second forgotten inbox.

Both read one shared scan, so they can never disagree about what counts as
unlinked. A file that has been triaged (`status` no longer `unlinked`) must stop
appearing on both.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from a2kay.core.write_guard import WriteGuard
from a2kay.routers.graph import GraphRouter
from a2kay.routers.meta import MetaRouter
from a2kay.services.files.dropped import unlinked_drops
from a2kay.services.validation import ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault


class _World:
    def __init__(self, v: Vault, meta: MetaRouter, graph_router: GraphRouter) -> None:
        self.v = v
        self.layout = v.layout
        self.meta = meta
        self.graph_router = graph_router

    def add_inbox_file(
        self, slug: str, *, title: str, status: str = "unlinked", adopted_at: str, media_type: str, origin_path: str | None = None
    ) -> Path:
        p = self.layout.vault_root / "Drops" / f"{slug}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        origin_line = f"origin_path: '{origin_path}'\n" if origin_path is not None else ""
        p.write_text(
            "---\n"
            "type: dropped_file\n"
            f"id: {slug}\n"
            f'title: "{title}"\n'
            f"status: {status}\n"
            f"adopted_at: '{adopted_at}'\n"
            f"{origin_line}"
            "attachments:\n"
            f"  - name: {title}\n"
            f"    media_type: {media_type}\n"
            "    size: 3\n"
            "    role: source\n"
            "---\n",
            encoding="utf-8",
        )
        self.v.reindex()  # the index enumerates unlinked drops; a hand-written one needs it
        return p

    def intro_inbox(self) -> Any:
        return asyncio.run(self.meta.intro(sections=["inbox"])).inbox

    def findings(self) -> Any:
        report = asyncio.run(self.graph_router.validate_vault())
        return report, [f for f in report.schema_findings if f.check == "unlinked_inbox"]


def _world(tmp_path: Path) -> _World:
    v = build_vault(tmp_path, pack="kernel")
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_guard=WriteGuard())
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return _World(v, meta, graph_router)


# --- the shared scan ---------------------------------------------------------


def test_no_inbox_directory_is_not_an_error(tmp_path: Path) -> None:
    """The normal state for a vault whose owner never configured a drop folder."""
    w = _world(tmp_path)
    assert unlinked_drops(w.layout.vault_root, w.v.graph, w.v.ontology.schemas) == []
    assert w.intro_inbox().total == 0
    _report, findings = w.findings()
    assert findings == []


# --- intro -------------------------------------------------------------------


def test_intro_lists_the_unlinked_files(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.add_inbox_file("aaa-panel", title="KDL-panel.pdf", adopted_at="2026-07-20T10:00:00+00:00", media_type="application/pdf")
    w.add_inbox_file("bbb-photo", title="IMG_01.png", adopted_at="2026-07-21T10:00:00+00:00", media_type="image/png")
    w.add_inbox_file("ccc-vcf", title="genome.vcf", adopted_at="2026-07-22T10:00:00+00:00", media_type="text/plain")

    section = w.intro_inbox()
    assert section.total == 3
    assert section.shown == 3
    assert [f.title for f in section.files] == ["KDL-panel.pdf", "IMG_01.png", "genome.vcf"], "oldest adoption first"
    assert [f.media_type for f in section.files] == ["application/pdf", "image/png", "text/plain"]
    assert section.files[0].path == "Drops/aaa-panel.md"


def test_intro_pairs_each_file_with_its_origin_path(tmp_path: Path) -> None:
    """The receipt: the section cross-references the drop folder (inbox-adoption-receipt)."""
    w = _world(tmp_path)
    w.add_inbox_file(
        "aaa-panel",
        title="KDL-panel.pdf",
        adopted_at="2026-07-20T10:00:00+00:00",
        media_type="application/pdf",
        origin_path="/Users/robin/KInbox/KDL-panel.pdf",
    )
    (line,) = w.intro_inbox().files
    assert line.origin_path == "/Users/robin/KInbox/KDL-panel.pdf"


def test_intro_tolerates_an_adoption_with_no_origin(tmp_path: Path) -> None:
    """Older adoptions predate origin_path — null, not an error."""
    w = _world(tmp_path)
    w.add_inbox_file("legacy", title="old.png", adopted_at="2026-07-20T10:00:00+00:00", media_type="image/png")
    (line,) = w.intro_inbox().files
    assert line.origin_path is None


def test_intro_reports_total_beyond_the_shown_cap(tmp_path: Path) -> None:
    w = _world(tmp_path)
    for i in range(7):
        w.add_inbox_file(f"f{i}", title=f"f{i}.png", adopted_at=f"2026-07-2{i}T10:00:00+00:00", media_type="image/png")
    section = asyncio.run(w.meta.intro(sections=["inbox"], max_entities_per_section=2)).inbox
    assert section is not None
    assert (section.shown, section.total) == (2, 7), "a truncated manifest still says more is waiting"


def test_intro_omits_triaged_files(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.add_inbox_file("kept", title="kept.png", adopted_at="2026-07-20T10:00:00+00:00", media_type="image/png")
    w.add_inbox_file("done", title="done.png", status="linked", adopted_at="2026-07-21T10:00:00+00:00", media_type="image/png")
    section = w.intro_inbox()
    assert [f.title for f in section.files] == ["kept.png"]
    assert section.total == 1


def test_inbox_is_part_of_the_default_manifest(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.add_inbox_file("aaa", title="a.png", adopted_at="2026-07-20T10:00:00+00:00", media_type="image/png")
    full = asyncio.run(w.meta.intro())
    assert full.inbox is not None, "an unrequested-sections intro must still nag about the inbox"
    assert full.inbox.total == 1


# --- validate_vault ----------------------------------------------------------


def test_validate_vault_reports_one_finding_per_unlinked_file(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.add_inbox_file("aaa", title="a.pdf", adopted_at="2026-07-20T10:00:00+00:00", media_type="application/pdf")
    w.add_inbox_file("bbb", title="b.png", adopted_at="2026-07-21T10:00:00+00:00", media_type="image/png")

    report, findings = w.findings()
    assert len(findings) == 2
    assert {f.type for f in findings} == {"dropped_file"}
    assert {f.severity for f in findings} == {"info"}, "a pending decision, not a vault defect"
    assert "a.pdf" in findings[0].reason
    # The summary auto-derives from row.check, so the new check needed no summary code.
    assert report.summary["unlinked_inbox"] == 2


def test_validate_vault_stops_reporting_a_triaged_file(tmp_path: Path) -> None:
    w = _world(tmp_path)
    p = w.add_inbox_file("aaa", title="a.pdf", adopted_at="2026-07-20T10:00:00+00:00", media_type="application/pdf")
    _report, findings = w.findings()
    assert len(findings) == 1

    p.write_text(p.read_text(encoding="utf-8").replace("status: unlinked", "status: linked"), encoding="utf-8")
    w.v.reindex()  # an out-of-band edit reaches the index through the watcher; the nag reads the index
    report, findings = w.findings()
    assert findings == []
    assert "unlinked_inbox" not in report.summary


def test_no_dropped_file_kind_means_no_nag(tmp_path: Path) -> None:
    """The drop folder is optional (ADR 0037): a vault without the kind reports nothing,
    even if a file of that type is lying around."""
    w = _world(tmp_path)
    w.add_inbox_file("aaa", title="a.pdf", adopted_at="2026-07-20T10:00:00+00:00", media_type="application/pdf")
    w.v.ontology.delete("dropped_file")  # a vault whose pack has no drop kind
    assert unlinked_drops(w.layout.vault_root, w.v.graph, w.v.ontology.schemas) == []
