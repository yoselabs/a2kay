"""prep-typed: a self-typed corpus mapped onto v2 kinds (p160-conversion)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.cli.migration_typed import P160, prep_typed
from a2kay.services.migration.manifest import Entry, Manifest, validate
from a2kay.services.migration.source_scope import SourceScope
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

F = "Projects/900-acme-factory"

_FILES = {
    "readme.md": "---\nkind: project\nid: 900\nname: Acme Factory\nstatus: living\n---\nThe factory.\n",
    "signals/S1-robin-said.md": (
        "---\nkind: signal\nid: S1\nname: Robin Vale said it\ndate_observed: 2026-08-01\norigin: Alex\n"
        "nature: claim\nstrength: anecdote\nstatus: live\nfeeds: [H1, H2]\nsupersedes: S2\n"
        'sources:\n  - "person: Robin Vale, 2026-08-01"\n---\n**Observed.** It.\n'
    ),
    "signals/S2-old.md": (
        "---\nkind: signal\nid: S2\nname: Old\nstatus: superseded\nstrength: felt\nnature: defect\ndate_observed: 2026-07-30\n---\nOld.\n"
    ),
    "signals/_index.md": "# derived\n",
    "signals/S3-dup.md": (
        "---\nkind: signal\nid: S3\nname: Dup\nstatus: superseded\ndate_observed: 2026-08-01\n---\nx\n\n"
        "## Trail\n- 2026-08-01 — superseded by [[S1]] (duplicate); content merged.\n"
    ),
    "signals/S4-older.md": (
        "---\nkind: signal\nid: S4\nname: Older\nstatus: superseded\ndate_observed: 2026-08-01\n---\n"
        "**Caveats.** Superseded by the fuller count (see S1).\n"
    ),
    "questions/Q2-answered.md": (
        "---\nkind: question\nid: Q2\nname: Done?\nstatus: answered\n---\nx\n\n## Trail\n- 2026-08-03 — answered by [[D1]].\n"
    ),
    "hypotheses/H1-acme-wins.md": (
        "---\nkind: hypothesis\nid: H1\nname: Acme wins\nstatus: superseded\nconfidence: low\n"
        "supported_by: [S1, H2]\ncontradicted_by: [S2, S99]\n---\n**Claim.** See [[S1]] and [[T2]].\n"
    ),
    "hypotheses/H2-fabrikam-loses.md": "---\nkind: hypothesis\nid: H2\nname: Fabrikam loses\nstatus: open\naddresses: [M1]\n---\nx\n",
    "mechanisms/M1-gate.md": "---\nkind: mechanism\nid: M1\nname: Gate\nstatus: partial\ndepends_on: [M2]\n---\nx\n",
    "mechanisms/M2-ledger.md": "---\nkind: mechanism\nid: M2\nname: Ledger\nstatus: refused\nrefused_because: declined\n---\nx\n",
    "questions/Q1-who-judges.md": "---\nkind: question\nid: Q1\nname: Who judges?\nstatus: open\nblocks: [M1]\n---\nx\n",
    "decisions/D1-ship-it.md": (
        "---\nkind: decision\nid: D1\nname: Ship it\nstatus: active\ndecided: 2026-08-02\nfrom_hypotheses: [H2]\nsettles: [Q1]\n---\nx\n"
    ),
    "probes/P1-measure.md": (
        "---\nkind: probe\nid: P1\nname: Measure\nstatus: done\ntests: [H2]\nsettles: [T1, T2]\n"
        "result: executed 2026-08-05 — Y held.\n---\n"
        "**The measurement.** Count.\n\n**Pre-registered outcomes.** If X, then Y.\n"
    ),
    "clusters/C1-horizon.md": "---\nkind: cluster\nid: C1\nname: Horizon\nfeeds: [H2]\n---\nx\n",
    "tensions.md": (
        "---\nkind: reference\nname: Tensions\n---\n# Tensions\n\n| T1 | open |\n\n"
        "## T1 — Who may judge\n\nBody one.\n\n"
        "## T3 — Is it moot — **CLOSED as posed, 2026-08-04**\n\n**State: closed.** An AST count of 565 tests settled it.\n\nMore.\n\n"
        "## T2 — Is it real — **CLOSED 2026-08-01**\n\nBody two. Closed by [[P1]].\n\n## Trail\n- x\n"
    ),
    "waves/2026-08-01-burn/A1-report.md": "# A1 report\n\nFindings.\n",
    "waves/2026-08-01-burn/A1-wire.txt": "wire\n",
    "tools/audit.py": "print(1)\n",
}


def _run(tmp_path: Path):
    c = init_and_build("typed", vault_root=tmp_path / "v", config_root=tmp_path / "c", pack="kernel")
    root = tmp_path / "k"
    for rel, text in _FILES.items():
        path = root / F / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    manifest = Manifest(tmp_path / "man")
    report = prep_typed(SourceScope(root), F, c.ontology.schemas, manifest, mapping=P160)
    return c, manifest, report


def _entries(manifest: Manifest) -> dict[str, Entry]:
    return {e.source_path.removeprefix(f"{F}/"): e for e in manifest.read_entries()}


def _rel(entry: Entry) -> set[tuple[str, str]]:
    return {(r["name"], r["target"].removeprefix(f"{F}/")) for r in entry.relations}


def test_each_kind_maps_with_its_fields(tmp_path: Path) -> None:
    c, manifest, _ = _run(tmp_path)
    e = _entries(manifest)
    assert (e["readme.md"].target_kind, e["readme.md"].frontmatter["horizon"], e["readme.md"].frontmatter["title"]) == (
        "project",
        "ongoing",
        "Acme Factory",
    )
    s1 = e["signals/S1-robin-said.md"]
    assert (s1.target_kind, s1.frontmatter["nature"], s1.frontmatter["strength"], s1.frontmatter["status"]) == (
        "signal",
        "assertion",
        "asserted",
        "live",
    )
    assert str(s1.frontmatter["date"]).startswith("2026-08-01")
    assert s1.frontmatter["slug"].startswith("s1-")
    assert "person: Robin Vale, 2026-08-01" in s1.clean_body
    assert s1.frontmatter["extra"]["k_frontmatter"]["origin"] == "Alex"
    assert e["signals/S2-old.md"].frontmatter["nature"] == "experience"
    assert e["hypotheses/H1-acme-wins.md"].target_kind == "claim"
    assert e["hypotheses/H1-acme-wins.md"].frontmatter["status"] == "retired"
    assert (e["mechanisms/M1-gate.md"].target_kind, e["mechanisms/M1-gate.md"].frontmatter["status"]) == ("option", "built")
    assert e["mechanisms/M2-ledger.md"].frontmatter["refused_because"] == "declined"
    assert (e["questions/Q1-who-judges.md"].target_kind, e["questions/Q1-who-judges.md"].frontmatter["kind"]) == ("question", "blocking")
    d1 = e["decisions/D1-ship-it.md"]
    assert (d1.target_kind, d1.frontmatter["status"]) == ("decision", "accepted")
    assert (e["probes/P1-measure.md"].target_kind, e["clusters/C1-horizon.md"].target_kind) == ("probe", "artifact")
    assert all(x.parent_source == f"{F}/readme.md" for k, x in e.items() if k != "readme.md")
    assert validate(manifest.dir, known_kinds=set(c.ontology.names())) == []


def test_links_are_typed_rerouted_and_inverted(tmp_path: Path) -> None:
    _, manifest, _ = _run(tmp_path)
    e = _entries(manifest)
    assert _rel(e["hypotheses/H1-acme-wins.md"]) >= {
        ("evidence", "signals/S1-robin-said.md"),
        ("depends_on", "hypotheses/H2-fabrikam-loses.md"),
        ("counter_evidence", "signals/S2-old.md"),
    }
    # S1 feeds H2, which does not list it: the inverse lands on H2.
    assert ("evidence", "signals/S1-robin-said.md") in _rel(e["hypotheses/H2-fabrikam-loses.md"])
    # S1 feeds H1, which already lists it: no duplicate.
    assert sorted(_rel(e["hypotheses/H1-acme-wins.md"])).count(("evidence", "signals/S1-robin-said.md")) == 1
    assert ("superseded_by", "signals/S1-robin-said.md") in _rel(e["signals/S2-old.md"])
    assert ("supported_by", "hypotheses/H2-fabrikam-loses.md") in _rel(e["mechanisms/M1-gate.md"])
    assert ("depends_on", "mechanisms/M2-ledger.md") in _rel(e["mechanisms/M1-gate.md"])
    assert ("about", "mechanisms/M1-gate.md") in _rel(e["questions/Q1-who-judges.md"])
    assert ("answered_by", "decisions/D1-ship-it.md") in _rel(e["questions/Q1-who-judges.md"])
    assert ("based_on", "hypotheses/H2-fabrikam-loses.md") in _rel(e["decisions/D1-ship-it.md"])
    assert _rel(e["probes/P1-measure.md"]) == {
        ("tests", "hypotheses/H2-fabrikam-loses.md"),
        ("settles", "tensions.md#T1"),
        ("result", "probes/P1-measure.md#result"),
    }
    assert "T2" in e["probes/P1-measure.md"].clean_body
    assert ("about", "hypotheses/H2-fabrikam-loses.md") in _rel(e["clusters/C1-horizon.md"])


def test_tensions_split_into_questions_and_the_register_stays_whole(tmp_path: Path) -> None:
    _, manifest, _ = _run(tmp_path)
    e = _entries(manifest)
    t1, t2 = e["tensions.md#T1"], e["tensions.md#T2"]
    assert (t1.target_kind, t1.frontmatter["kind"], t1.frontmatter["status"], t1.frontmatter["title"]) == (
        "question",
        "tension",
        "open",
        "Who may judge",
    )
    assert t2.frontmatter["status"] == "answered" and "Body two." in t2.clean_body
    assert e["tensions.md"].target_kind == "artifact"


def test_documents_skips_and_dangling_ids(tmp_path: Path) -> None:
    _, manifest, report = _run(tmp_path)
    e = _entries(manifest)
    assert e["waves/2026-08-01-burn/A1-report.md"].target_kind == "artifact"
    assert not {"signals/_index.md", "waves/2026-08-01-burn/A1-wire.txt", "tools/audit.py"} & e.keys()
    assert {f"{F}/signals/_index.md", f"{F}/waves/2026-08-01-burn/A1-wire.txt", f"{F}/tools/audit.py"} <= set(report.unmapped)
    assert report.dangling == [f"{F}/hypotheses/H1-acme-wins.md → S99"]


def test_body_links_to_legacy_ids_are_deferred(tmp_path: Path) -> None:
    _, manifest, _ = _run(tmp_path)
    body = _entries(manifest)["hypotheses/H1-acme-wins.md"].clean_body
    assert f"⟦k:{F}/signals/S1-robin-said.md|S1⟧" in body
    assert f"⟦k:{F}/tensions.md#T2|T2⟧" in body


def test_a_lead_in_the_kind_requires_as_a_section_becomes_a_heading(tmp_path: Path) -> None:
    _, manifest, _ = _run(tmp_path)
    body = _entries(manifest)["probes/P1-measure.md"].clean_body
    assert "## Outcomes\n\nIf X, then Y." in body
    assert "**The measurement.** Count." in body


def test_a_missing_required_link_is_recovered_from_the_trail(tmp_path: Path) -> None:
    _, manifest, _ = _run(tmp_path)
    e = _entries(manifest)
    assert ("superseded_by", "signals/S1-robin-said.md") in _rel(e["signals/S3-dup.md"])
    assert ("answered_by", "decisions/D1-ship-it.md") in _rel(e["questions/Q2-answered.md"])
    assert ("answered_by", "probes/P1-measure.md") in _rel(e["tensions.md#T2"])


def test_a_done_probes_result_becomes_a_signal_it_links(tmp_path: Path) -> None:
    c, manifest, _ = _run(tmp_path)
    e = _entries(manifest)
    result = e["probes/P1-measure.md#result"]
    assert (result.target_kind, str(result.frontmatter["date"]), result.frontmatter["nature"]) == ("signal", "2026-08-05", "measurement")
    assert "Y held." in result.clean_body
    assert ("result", "probes/P1-measure.md#result") in _rel(e["probes/P1-measure.md"])
    assert validate(manifest.dir, known_kinds=set(c.ontology.names())) == []


def test_a_plain_id_on_the_line_is_recovered_too(tmp_path: Path) -> None:
    _, manifest, _ = _run(tmp_path)
    assert ("superseded_by", "signals/S1-robin-said.md") in _rel(_entries(manifest)["signals/S4-older.md"])


def test_a_tension_closed_by_evidence_no_entity_holds_links_a_signal_of_it(tmp_path: Path) -> None:
    c, manifest, _ = _run(tmp_path)
    e = _entries(manifest)
    closing = e["tensions.md#T3-closing"]
    assert (closing.target_kind, str(closing.frontmatter["date"])) == ("signal", "2026-08-04")
    assert "An AST count of 565 tests settled it." in closing.clean_body
    assert ("answered_by", "tensions.md#T3-closing") in _rel(e["tensions.md#T3"])
    assert validate(manifest.dir, known_kinds=set(c.ontology.names())) == []
