"""prep: manifest skeletons for unlinked source files (k-delta-migration D5)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.cli.migration_prep import prep
from a2kay.services.migration.manifest import Manifest, source_hash, validate
from a2kay.services.migration.source_scope import SourceScope
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

_PDF = b"%PDF-1.4\n%%EOF\n"


def _put(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


def _setup(tmp_path: Path):
    c = init_and_build("prep", vault_root=tmp_path / "v", config_root=tmp_path / "c", pack="kernel")
    root = tmp_path / "k"
    _put(root, "Researches/190-gamma/readme.md", "---\ntitle: Gamma\nstatus: active\nmood: calm\n---\n# Gamma\n\nBody.\n")
    _put(root, "Researches/190-gamma/axes/one.md", "# Axis one\n\nText.\n")
    _put(root, "Researches/190-gamma/data.csv", "a,b\n")
    (root / "Researches/190-gamma/paper.pdf").write_bytes(_PDF)
    _put(root, "Inbox/I0001-idea.md", "---\ntitle: An idea\nmood: calm\n---\nThink about it.\n")
    _put(root, "Inbox/I0002-broken.md", "---\npurpose: [the outcome, unclosed\n---\nText.\n")
    return c, SourceScope(root)


def _by_source(manifest: Manifest) -> dict:
    return {e.source_path: e for e in manifest.read_entries()}


def test_a_research_folder_becomes_a_research_and_its_documents(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    manifest = Manifest(tmp_path / "man")
    rels = ["Researches/190-gamma/readme.md", "Researches/190-gamma/axes/one.md", "Researches/190-gamma/paper.pdf"]
    report = prep(scope, rels, c.ontology.schemas, manifest)
    entries = _by_source(manifest)
    readme = entries["Researches/190-gamma/readme.md"]
    assert (readme.target_kind, readme.parent_source, readme.frontmatter["slug"]) == ("research", None, "gamma")
    one = entries["Researches/190-gamma/axes/one.md"]
    assert (one.target_kind, one.parent_source, one.frontmatter["title"]) == ("artifact", "Researches/190-gamma/readme.md", "Axis one")
    pdf = entries["Researches/190-gamma/paper.pdf"]
    assert (pdf.target_kind, pdf.attachment, pdf.parent_source) == ("artifact", "Researches/190-gamma/paper.pdf", readme.source_path)
    assert pdf.source_hash == source_hash(_PDF)
    assert report.written == sorted(rels)
    assert validate(manifest.dir, known_kinds=set(c.ontology.names())) == []


def test_undeclared_frontmatter_is_kept_aside(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    manifest = Manifest(tmp_path / "man")
    prep(scope, ["Inbox/I0001-idea.md"], c.ontology.schemas, manifest)
    entry = _by_source(manifest)["Inbox/I0001-idea.md"]
    assert entry.target_kind == "capture"
    assert entry.frontmatter["title"] == "An idea"
    assert entry.frontmatter["extra"] == {"k_frontmatter": {"mood": "calm"}}
    assert entry.clean_body.strip() == "Think about it."


def test_a_mapping_in_a_list_and_a_wrapped_value_are_repaired(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    text = (
        "---\ntitle: Evidence\nevidence:\n"
        '  - quote: "Agent developer wanted" (posted July 5)\n    source: Acme board\n    observed: 2026-08-05\n'
        "verdict: BLOCKED on two counts (Acme and Fabrikam\n  bureaux). Gate: held at v1\nstatus: parked\n---\nx\n"
    )
    _put(scope.root, "Inbox/I0012-e.md", text)
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, ["Inbox/I0012-e.md"], c.ontology.schemas, manifest)
    k = _by_source(manifest)["Inbox/I0012-e.md"].frontmatter["extra"]["k_frontmatter"]
    assert k["evidence"] == [{"quote": '"Agent developer wanted" (posted July 5)', "source": "Acme board", "observed": "2026-08-05"}]
    assert k["verdict"] == "BLOCKED on two counts (Acme and Fabrikam bureaux). Gate: held at v1"
    assert report.repaired == ["Inbox/I0012-e.md"]


def test_unparsable_frontmatter_stays_in_the_body_and_is_reported(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, ["Inbox/I0002-broken.md"], c.ontology.schemas, manifest)
    entry = _by_source(manifest)["Inbox/I0002-broken.md"]
    assert "purpose: [the outcome, unclosed" in entry.clean_body
    assert entry.frontmatter["title"] == "broken"
    assert report.unparsed == ["Inbox/I0002-broken.md"]


def test_a_file_prep_cannot_map_is_reported(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, ["Researches/190-gamma/data.csv"], c.ontology.schemas, manifest)
    assert manifest.read_entries() == []
    assert report.unmapped == ["Researches/190-gamma/data.csv"]


def test_the_vault_is_untouched(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    before = sorted(p.relative_to(c.layout.vault_root) for p in c.layout.vault_root.rglob("*.md"))
    prep(scope, ["Researches/190-gamma/readme.md", "Inbox/I0001-idea.md"], c.ontology.schemas, Manifest(tmp_path / "man"))
    assert sorted(p.relative_to(c.layout.vault_root) for p in c.layout.vault_root.rglob("*.md")) == before


def test_the_parent_is_the_readme_as_spelled_on_disk(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Researches/027-delta/README.md", "# Delta\n")
    _put(scope.root, "Researches/027-delta/analysis.md", "# Analysis\n")
    manifest = Manifest(tmp_path / "man")
    prep(scope, ["Researches/027-delta/README.md", "Researches/027-delta/analysis.md"], c.ontology.schemas, manifest)
    assert _by_source(manifest)["Researches/027-delta/analysis.md"].parent_source == "Researches/027-delta/README.md"


def test_slug_named_kinds_get_ids_unique_across_the_vault(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Researches/191-delta/readme.md", "# Delta\n")
    _put(scope.root, "Researches/191-delta/analysis.md", "# A\n")
    _put(scope.root, "Researches/192-epsilon/readme.md", "# Epsilon\n")
    _put(scope.root, "Researches/192-epsilon/analysis.md", "# A\n")
    _put(scope.root, "Researches/192-epsilon/sub/analysis.md", "# A\n")
    manifest = Manifest(tmp_path / "man")
    rels = [f"Researches/{p}" for p in ("191-delta/readme.md", "191-delta/analysis.md", "192-epsilon/readme.md")]
    rels += ["Researches/192-epsilon/analysis.md", "Researches/192-epsilon/sub/analysis.md"]
    prep(scope, rels, c.ontology.schemas, manifest, taken={"artifact": {"delta-analysis"}, "research": {"epsilon"}})
    slugs = {e.source_path: e.frontmatter["slug"] for e in manifest.read_entries()}
    assert slugs["Researches/192-epsilon/readme.md"] == "epsilon-2"
    artifact_slugs = [slugs[r] for r in rels if not r.endswith("readme.md")]
    assert len(set(artifact_slugs)) == 3
    assert "delta-analysis" not in artifact_slugs
    assert all(len(s) <= 48 for s in slugs.values())


def test_a_capture_takes_a_minted_id_and_no_slug_check(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    manifest = Manifest(tmp_path / "man")
    prep(scope, ["Inbox/I0001-idea.md"], c.ontology.schemas, manifest, taken={"capture": {"idea"}})
    assert _by_source(manifest)["Inbox/I0001-idea.md"].frontmatter["slug"] == "idea"


def test_a_declared_field_the_kind_would_refuse_is_kept_aside(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Inbox/I0003-x.md", "---\ntitle: X\nstatus: someday\nabout: ['[[Acme]]']\n---\nText.\n")
    _put(scope.root, "Inbox/I0004-y.md", "---\ntitle: Y\nstatus: parked\n---\nText.\n")
    manifest = Manifest(tmp_path / "man")
    prep(scope, ["Inbox/I0003-x.md", "Inbox/I0004-y.md"], c.ontology.schemas, manifest)
    x = _by_source(manifest)["Inbox/I0003-x.md"]
    assert "about" not in x.frontmatter
    assert x.frontmatter["status"] == "new"  # an unknown inbox status maps to `new`
    assert x.frontmatter["extra"]["k_frontmatter"] == {"status": "someday", "about": ["[[Acme]]"]}
    assert _by_source(manifest)["Inbox/I0004-y.md"].frontmatter["status"] == "parked"


def test_source_links_point_at_the_vault_or_become_text(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    body = (
        "See [[115-k-call]] and [[Researches/115-k-call|the call study]], [[research/7]], [[nowhere]].\n\n"
        "```\nx = [['col1', 'col2']]\n```\n"
    )
    _put(scope.root, "Inbox/I0005-links.md", f"---\ntitle: L\n---\n{body}")
    manifest = Manifest(tmp_path / "man")
    report = prep(
        scope,
        ["Inbox/I0005-links.md"],
        c.ontology.schemas,
        manifest,
        taken={"research": {"7"}},
        source_links={"Researches/115-k-call": "research/253"},
    )
    out = _by_source(manifest)["Inbox/I0005-links.md"].clean_body
    assert "[[research/253|115-k-call]]" in out
    assert "[[research/253|the call study]]" in out
    assert "[[research/7]]" in out
    assert "`[[nowhere]]`" in out
    assert "x = [['col1', 'col2']]" in out
    assert report.links_rewritten == 2 and report.links_as_text == 1


_LEDGER = """research: R190
claims:
- id: C1
  text: Files stay canonical.
  topics: [substrate]
  confidence: H
  status: active
  volatility: low
  first_seen: '2026-08-30'
  last_verified: '2026-08-30'
  sources: ['Three product docs, fetched 2026-08-30.']
  relations: {supports: [], refines: [], contradicts: [C2], depends_on: [], superseded_by: null}
  log:
  - {date: '2026-08-30', event: created, note: axis 01}
- id: C2
  text: A database can be canonical.
  topics: [substrate]
  confidence: L
  status: superseded
  volatility: high
  first_seen: '2026-08-29'
  last_verified: '2026-08-30'
  relations: {supports: [], refines: [], contradicts: [], depends_on: [], superseded_by: C1}
  log:
  - {date: '2026-08-29', event: created, note: first guess}
"""


def test_a_claim_ledger_becomes_claims_under_the_research(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Researches/190-gamma/claims.yaml", _LEDGER)
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, ["Researches/190-gamma/readme.md", "Researches/190-gamma/claims.yaml"], c.ontology.schemas, manifest)
    entries = _by_source(manifest)
    one, two = entries["Researches/190-gamma/claims.yaml#C1"], entries["Researches/190-gamma/claims.yaml#C2"]
    assert (one.target_kind, one.parent_source, one.frontmatter["status"]) == ("claim", "Researches/190-gamma/readme.md", "supported")
    assert one.frontmatter["title"] == "Files stay canonical."
    assert one.frontmatter["extra"]["k_claim"] == {
        "id": "C1",
        "confidence": "H",
        "volatility": "low",
        "topics": ["substrate"],
        "first_seen": "2026-08-30",
        "last_verified": "2026-08-30",
    }
    assert "Three product docs, fetched 2026-08-30." in one.clean_body
    assert "2026-08-30 created: axis 01" in one.clean_body
    assert one.relations == [{"name": "contradicts", "target": "Researches/190-gamma/claims.yaml#C2"}]
    assert two.frontmatter["status"] == "retired"
    assert two.relations == [{"name": "superseded_by", "target": "Researches/190-gamma/claims.yaml#C1"}]
    assert "Researches/190-gamma/claims.yaml" not in report.unmapped
    assert validate(manifest.dir, known_kinds=set(c.ontology.names())) == []


def test_research_titles_lose_the_source_numbering(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Researches/165-testing/readme.md", "---\ntitle: 'R165: Testing strategies'\n---\n# Verdict first\n")
    _put(scope.root, "Researches/170-wp/readme.md", "---\ntitle: '170: WordPress security'\n---\nx\n")
    _put(scope.root, "Researches/027-claudebox-strategy/readme.md", "---\ntitle: '{Topic Title}'\n---\nx\n")
    _put(scope.root, "Researches/163-kz-ru-seams/readme.md", "# Verdict first\n\nx\n")
    manifest = Manifest(tmp_path / "man")
    rels = [f"Researches/{f}/readme.md" for f in ("165-testing", "170-wp", "027-claudebox-strategy", "163-kz-ru-seams")]
    prep(scope, rels, c.ontology.schemas, manifest)
    titles = {e.source_path.split("/")[1]: e.frontmatter["title"] for e in manifest.read_entries()}
    assert titles == {
        "165-testing": "Testing strategies",
        "170-wp": "WordPress security",
        "027-claudebox-strategy": "Claudebox strategy",
        "163-kz-ru-seams": "Kz ru seams",
    }


def test_a_research_with_only_a_name_is_titled_by_it(tmp_path: Path) -> None:
    # K wrote `name:` more often than `title:`; the folder slug is the last resort (content-homes).
    c, scope = _setup(tmp_path)
    _put(scope.root, "Researches/042-harness/readme.md", "---\nname: 'R42: Agent harnesses'\n---\nx\n")
    manifest = Manifest(tmp_path / "man")
    prep(scope, ["Researches/042-harness/readme.md"], c.ontology.schemas, manifest)
    (entry,) = [e for e in manifest.read_entries() if e.source_path.startswith("Researches/042-harness")]
    assert entry.frontmatter["title"] == "Agent harnesses"


def test_a_link_to_another_selected_file_is_deferred_to_the_writer(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Inbox/I0007-a.md", "---\ntitle: A\n---\nSee [[I0008-b]] and [[I0008-b|bee]].\n")
    _put(scope.root, "Inbox/I0008-b.md", "---\ntitle: B\n---\nx\n")
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, ["Inbox/I0007-a.md", "Inbox/I0008-b.md"], c.ontology.schemas, manifest)
    body = _by_source(manifest)["Inbox/I0007-a.md"].clean_body
    assert "⟦k:Inbox/I0008-b.md|I0008-b⟧" in body
    assert "⟦k:Inbox/I0008-b.md|bee⟧" in body
    assert report.links_deferred == 2


@pytest.mark.parametrize(
    ("source", "status"),
    [("incubated", "parked"), ("resolved", "triaged"), ("consolidated", "triaged"), ("failed", "dropped"), ("seed — unprocessed", "new")],
)
def test_an_inbox_status_maps_to_a_capture_status_and_the_original_is_kept(tmp_path: Path, source: str, status: str) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Inbox/I0009-s.md", f"---\ntitle: S\nstatus: {source}\n---\nx\n")
    manifest = Manifest(tmp_path / "man")
    prep(scope, ["Inbox/I0009-s.md"], c.ontology.schemas, manifest)
    fm = _by_source(manifest)["Inbox/I0009-s.md"].frontmatter
    assert fm["status"] == status
    assert fm["extra"]["k_frontmatter"]["status"] == source


def test_a_dated_call_keeps_its_date_in_the_slug(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Calls/2026-03-10/2026-03-10_11-57-39Z.md", "---\nrecorded_at: '2026-03-10T11:57:39Z'\n---\n# Call\n")
    manifest = Manifest(tmp_path / "man")
    prep(scope, ["Calls/2026-03-10/2026-03-10_11-57-39Z.md"], c.ontology.schemas, manifest)
    entry = _by_source(manifest)["Calls/2026-03-10/2026-03-10_11-57-39Z.md"]
    # The call kind's id is the recording's start, as the recorder named it (call-kind).
    assert (entry.target_kind, entry.id, "slug" in entry.frontmatter) == ("call", "2026-03-10_11-57-39Z", False)


def test_an_undated_call_takes_its_date_from_the_folder_or_frontmatter(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Calls/2026-03-12/Zorg Optics-transcript.md", "# Call\n")
    _put(scope.root, "Calls/Umbrella Steel-call-transcript-2026-03-20.md", "# Call\n")
    _put(scope.root, "Calls/notes.md", "---\nrecorded_at: '2026-04-01T10:00:00Z'\n---\n# Call\n")
    _put(scope.root, "Calls/CLAUDE.md", "# How to file calls\n")
    manifest = Manifest(tmp_path / "man")
    rels = ["Calls/2026-03-12/Zorg Optics-transcript.md", "Calls/Umbrella Steel-call-transcript-2026-03-20.md", "Calls/notes.md", "Calls/CLAUDE.md"]
    report = prep(scope, rels, c.ontology.schemas, manifest)
    ids = {e.source_path: e.id for e in manifest.read_entries()}
    assert ids == {
        "Calls/2026-03-12/Zorg Optics-transcript.md": "2026-03-12_Zorg Optics-transcript",
        "Calls/Umbrella Steel-call-transcript-2026-03-20.md": "2026-03-20_Umbrella Steel-call-transcript-2026-03-20",
        "Calls/notes.md": "2026-04-01_notes",
    }
    assert report.unmapped == ["Calls/CLAUDE.md"]


def test_a_value_of_the_wrong_shape_is_kept_aside(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    text = (
        "---\nrecorded_at: '2026-03-10T11:57:39Z'\nparticipants:\n- {name: Robin Vale, email: robin@example.com}\n"
        "audio: {mic: a.wav}\ntz: UTC\n---\n# Call\n"
    )
    _put(scope.root, "Calls/2026-03-10/2026-03-10_11-57-39Z.md", text)
    manifest = Manifest(tmp_path / "man")
    prep(scope, ["Calls/2026-03-10/2026-03-10_11-57-39Z.md"], c.ontology.schemas, manifest)
    fm = _by_source(manifest)["Calls/2026-03-10/2026-03-10_11-57-39Z.md"].frontmatter
    assert fm["tz"] == "UTC" and fm["recorded_at"] == "2026-03-10T11:57:39Z"
    assert "participants" not in fm and "audio" not in fm
    assert fm["extra"]["k_frontmatter"]["participants"] == [{"name": "Robin Vale", "email": "robin@example.com"}]


def test_an_unquoted_colon_value_is_repaired_and_reported(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Inbox/I0010-c.md", "---\ntitle: Cost label: route on the number\nstatus: parked\n---\nx\n")
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, ["Inbox/I0010-c.md"], c.ontology.schemas, manifest)
    entry = _by_source(manifest)["Inbox/I0010-c.md"]
    assert entry.frontmatter["title"] == "Cost label: route on the number"
    assert entry.frontmatter["status"] == "parked"
    assert entry.clean_body.strip() == "x"
    assert report.repaired == ["Inbox/I0010-c.md"] and report.unparsed == []


def test_stray_quotes_are_repaired(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    text = (
        '---\ntitle: "Micro apps" named as a trend\nsummary: >8,000 of 10,000 apps\nlabel: `make advisory` is built\nabout_text:\n'
        '  - "prose: docs, verbatim: "Hooks are compatible." — read 2026-08-02"\n'
        '  - "plain item, it\'s fine"\n'
        "  - \"Alex: \\'don\\'t act\\'\"\n---\nx\n"
    )
    _put(scope.root, "Inbox/I0011-q.md", text)
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, ["Inbox/I0011-q.md"], c.ontology.schemas, manifest)
    fm = _by_source(manifest)["Inbox/I0011-q.md"].frontmatter
    assert fm["title"] == '"Micro apps" named as a trend'
    assert fm["extra"]["k_frontmatter"]["summary"] == ">8,000 of 10,000 apps"
    assert fm["extra"]["k_frontmatter"]["label"] == "`make advisory` is built"
    assert fm["extra"]["k_frontmatter"]["about_text"] == [
        'prose: docs, verbatim: "Hooks are compatible." — read 2026-08-02',
        "plain item, it's fine",
        "Alex: 'don't act'",
    ]
    assert report.repaired == ["Inbox/I0011-q.md"]


def test_a_file_under_a_held_folder_is_an_artifact_of_that_folder(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    for rel in ("Projects/900-acme/README.md", "Projects/900-acme/CLAUDE.md", "Projects/900-acme/_index.md"):
        _put(scope.root, rel, "x\n")
    _put(scope.root, "Projects/900-acme/notes/plan.md", "# Plan for Fabrikam\n\nSteps.\n")
    _put(scope.root, "Projects/900-acme/stages/01-intro/_index.md", "# Stage 01 brief\n")
    _put(scope.root, "Projects/900-acme/repo/CLAUDE.md", "# Workshop repo rules\n")
    _put(scope.root, "People/901-robin-vale/career/acme.md", "# At Acme\n")
    _put(scope.root, "Researches/190-gamma/extra.md", "# Extra\n")
    rels = [
        "Projects/900-acme/README.md",
        "Projects/900-acme/CLAUDE.md",
        "Projects/900-acme/_index.md",
        "Projects/900-acme/notes/plan.md",
        "Projects/900-acme/stages/01-intro/_index.md",
        "Projects/900-acme/repo/CLAUDE.md",
        "People/901-robin-vale/career/acme.md",
        "Researches/190-gamma/extra.md",
    ]
    _put(scope.root, "Researches/190-gamma/claims.yaml", _LEDGER)
    rels.append("Researches/190-gamma/claims.yaml")
    held = {"Projects/900-acme", "People/901-robin-vale", "Researches/190-gamma"}
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, rels, c.ontology.schemas, manifest, held=held)
    e = _by_source(manifest)
    plan = e["Projects/900-acme/notes/plan.md"]
    assert (plan.target_kind, plan.parent_source, plan.frontmatter["slug"]) == ("artifact", "Projects/900-acme", "acme-notes-plan")
    # Below the top, an index and a CLAUDE.md are documents of the folder they sit in.
    assert e["Projects/900-acme/stages/01-intro/_index.md"].frontmatter["slug"] == "acme-stages-01-intro"
    assert e["Projects/900-acme/repo/CLAUDE.md"].target_kind == "artifact"
    assert e["People/901-robin-vale/career/acme.md"].parent_source == "People/901-robin-vale"
    assert e["Researches/190-gamma/extra.md"].parent_source == "Researches/190-gamma"
    # A held research's claim ledger: its claims, under the research.
    claim = e["Researches/190-gamma/claims.yaml#C1"]
    assert (claim.target_kind, claim.parent_source) == ("claim", "Researches/190-gamma")
    # The held folder's readme is the folder's entity (carry-edits merges it); agent
    # config and derived indexes stay in the source.
    assert {"Projects/900-acme/README.md", "Projects/900-acme/CLAUDE.md", "Projects/900-acme/_index.md"} <= set(report.unmapped)
    assert validate(manifest.dir, known_kinds=set(c.ontology.names()), known_sources=held) == []


def test_a_process_readme_is_named_by_its_folder_and_index_and_template_stay(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Processes/061-naming-methodology/README.md", "# Naming\n\nHow we name.\n")
    _put(scope.root, "Notes/lessons/_index.md", "# Index\n")
    _put(scope.root, "Notes/lessons/_template.md", "# Template\n")
    rels = ["Processes/061-naming-methodology/README.md", "Notes/lessons/_index.md", "Notes/lessons/_template.md"]
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, rels, c.ontology.schemas, manifest)
    e = _by_source(manifest)
    assert e["Processes/061-naming-methodology/README.md"].frontmatter["slug"] == "naming-methodology"
    assert {"Notes/lessons/_index.md", "Notes/lessons/_template.md"} <= set(report.unmapped)


def test_decisions_and_dated_signals_under_a_held_project_keep_their_kind(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    files = {
        "Projects/900-acme/decisions/0001-go.md": "---\nkind: adr\ntitle: Go with Fabrikam\nstatus: accepted\n---\nWe go.\n",
        "Projects/900-acme/decisions/0002-stay.md": "---\nkind: adr\ntitle: ADR-0002: Stay with Acme\n---\nWe stay.\n",
        "Projects/900-acme/notes/choice.md": "---\ntype: decision\ndate: 2026-05-02\n---\n# Pick Acme\n\nPicked.\n",
        "Projects/900-acme/signal/2026-05-01-robin-said.md": "# Robin said yes\n\nOn the call.\n",
        "Projects/900-acme/notes/heard.md": "---\nkind: signal\ncreated: 2026-05-03\n---\n# Heard\n",
        "Projects/900-acme/signals/quiet.md": "# No date anywhere\n",
    }
    for rel, text in files.items():
        _put(scope.root, rel, text)
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, list(files), c.ontology.schemas, manifest, held={"Projects/900-acme"})
    e = _by_source(manifest)
    kinds = {rel.removeprefix("Projects/900-acme/"): x.target_kind for rel, x in e.items()}
    assert kinds == {
        "decisions/0001-go.md": "decision",
        "decisions/0002-stay.md": "decision",
        "notes/choice.md": "decision",
        "signal/2026-05-01-robin-said.md": "signal",
        "notes/heard.md": "signal",
        "signals/quiet.md": "artifact",
    }
    assert str(e["Projects/900-acme/signal/2026-05-01-robin-said.md"].frontmatter["date"]).startswith("2026-05-01")
    assert str(e["Projects/900-acme/notes/heard.md"].frontmatter["date"]).startswith("2026-05-03")
    assert e["Projects/900-acme/decisions/0001-go.md"].frontmatter["title"] == "Go with Fabrikam"
    # The source's own numbering leaves the title and the slug: the vault numbers both.
    assert e["Projects/900-acme/decisions/0002-stay.md"].frontmatter["title"] == "Stay with Acme"
    assert e["Projects/900-acme/signal/2026-05-01-robin-said.md"].frontmatter["slug"] == "robin-said"
    assert report.fallback == ["Projects/900-acme/signals/quiet.md → artifact: signal needs date"]
    assert validate(manifest.dir, known_kinds=set(c.ontology.names()), known_sources={"Projects/900-acme"}) == []


def test_an_unlinked_project_folder_is_a_project_with_its_documents(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Projects/950-fabrikam/README.md", "---\nstatus: active\n---\n# Fabrikam presale\n\nScope.\n")
    _put(scope.root, "Projects/950-fabrikam/notes/plan.md", "# Plan\n")
    (scope.root / "Projects/950-fabrikam/deck.pdf").write_bytes(_PDF)
    _put(scope.root, "Projects/950-fabrikam/tool.py", "x = 1\n")
    rels = [f"Projects/950-fabrikam/{name}" for name in ("README.md", "notes/plan.md", "deck.pdf", "tool.py")]
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, rels, c.ontology.schemas, manifest)
    e = _by_source(manifest)
    project = e["Projects/950-fabrikam/README.md"]
    assert (project.target_kind, project.frontmatter["slug"]) == ("project", "fabrikam")
    plan = e["Projects/950-fabrikam/notes/plan.md"]
    assert (plan.target_kind, plan.parent_source) == ("artifact", "Projects/950-fabrikam/README.md")
    assert e["Projects/950-fabrikam/deck.pdf"].attachment
    assert report.unmapped == ["Projects/950-fabrikam/tool.py"]
    assert validate(manifest.dir, known_kinds=set(c.ontology.names())) == []


def test_a_journal_page_with_no_date_is_a_document_and_an_empty_file_stays(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Journals/2026/03/2026-03-02.md", "# Monday\n\nPlanned the Acme call.\n")
    _put(scope.root, "Journals/misc/Cowork cases.md", "# Cowork cases\n\nThree cases.\n")
    _put(scope.root, "Journals/misc/Untitled.md", "")
    _put(scope.root, "Journals/2025/10/2025-10-02.md", "")
    rels = [
        "Journals/2026/03/2026-03-02.md",
        "Journals/misc/Cowork cases.md",
        "Journals/misc/Untitled.md",
        "Journals/2025/10/2025-10-02.md",
    ]
    manifest = Manifest(tmp_path / "man")
    report = prep(scope, rels, c.ontology.schemas, manifest)
    e = _by_source(manifest)
    assert (e["Journals/2026/03/2026-03-02.md"].target_kind, e["Journals/2026/03/2026-03-02.md"].id) == ("journal", "2026-03-02")
    misc = e["Journals/misc/Cowork cases.md"]
    assert (misc.target_kind, misc.frontmatter["slug"]) == ("artifact", "cowork-cases")
    assert report.fallback == ["Journals/misc/Cowork cases.md → artifact: journal needs date"]
    assert report.unmapped == ["Journals/2025/10/2025-10-02.md", "Journals/misc/Untitled.md"]


def test_a_value_whose_rule_the_source_cannot_meet_is_kept_aside(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    _put(scope.root, "Projects/900-acme/wbs.md", "---\nstatus: superseded\n---\n# Old WBS\n")
    manifest = Manifest(tmp_path / "man")
    prep(scope, ["Projects/900-acme/wbs.md"], c.ontology.schemas, manifest, held={"Projects/900-acme"})
    wbs = _by_source(manifest)["Projects/900-acme/wbs.md"]
    assert "status" not in wbs.frontmatter
    assert wbs.frontmatter["extra"]["k_frontmatter"]["status"] == "superseded"


def test_plain_text_and_subtitles_are_documents_only_when_asked(tmp_path: Path) -> None:
    c, scope = _setup(tmp_path)
    rels = ["Projects/900-acme/chat history.txt", "Projects/900-acme/talk.vtt"]
    _put(scope.root, rels[0], "Robin: ship it\nSam: agreed\n")
    _put(scope.root, rels[1], "WEBVTT\n\n00:00.000 --> 00:02.000\nHello from Acme.\n")
    held = {"Projects/900-acme"}
    report = prep(scope, rels, c.ontology.schemas, Manifest(tmp_path / "plain"), held=held)
    assert sorted(report.unmapped) == sorted(rels)
    manifest = Manifest(tmp_path / "text")
    prep(scope, rels, c.ontology.schemas, manifest, held=held, text_documents=True)
    e = _by_source(manifest)
    chat = e["Projects/900-acme/chat history.txt"]
    assert (chat.target_kind, chat.frontmatter["slug"]) == ("artifact", "acme-chat-history")
    assert "Robin: ship it" in chat.clean_body
    assert "Hello from Acme." in e["Projects/900-acme/talk.vtt"].clean_body
