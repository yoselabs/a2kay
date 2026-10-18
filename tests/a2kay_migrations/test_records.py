"""The records step of ``a2kay migrate`` (``a2kay_migrations/records.py``, ADR 0054).

The scenario in ``migrate_an_older_vault.feature`` drives the main path through the CLI: an inline
transcript split out, a projection region written beside its attachment, the rest scheduled. What is
left here are the edges it does not reach.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ruamel.yaml import YAML

from a2kay.app import init_vault
from a2kay.bootstrap.install import read_ledger
from a2kay_migrations.records import migrate_records

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout

_CALL = "Conversations/2026/10/2026-10-06_10-00-00Z.md"
_FOLDER = "Conversations/2026/10/2026-10-06_10-00-00Z.attachments"
_TRANSCRIPT = "[00:00] S1: We ship on Friday.\n\n[00:04] S2: Agreed.\n\n[00:09] S1: Settled.\n"


def _vault(tmp_path: Path) -> VaultLayout:
    return init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _put(layout: VaultLayout, rel: str, text: str) -> None:
    path = layout.vault_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read(layout: VaultLayout, rel: str) -> str:
    return (layout.vault_root / rel).read_text(encoding="utf-8")


def _roles(layout: VaultLayout, rel: str) -> dict[str, str]:
    front: dict[str, Any] = YAML(typ="safe").load(_read(layout, rel).split("---\n")[1])
    return {a["name"]: a["role"] for a in front.get("attachments") or []}


def _run(layout: VaultLayout) -> list[str]:
    said: list[str] = []
    migrate_records(layout, said.append)
    return said


def test_an_attachment_already_holding_the_transcript_becomes_it_and_no_copy_is_written(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, f"{_FOLDER}/2026-10-06_10-00-00Z.md", _TRANSCRIPT)
    _put(
        layout,
        _CALL,
        "---\ntitle: Harbor weekly\ntype: conversation\nattachments:\n"
        "  - {name: 2026-10-06_10-00-00Z.md, media_type: text/markdown, size: 70, role: supporting}\n"
        f"---\n## Summary\n\nWe ship on Friday.\n\n{_TRANSCRIPT}",
    )

    said = _run(layout)

    assert any("1 attachment(s) became the call's transcript" in s for s in said)
    assert not (layout.vault_root / _FOLDER / "2026-10-06_10-00-00Z.transcript.md").exists()
    note = _read(layout, _CALL)
    assert _roles(layout, _CALL) == {"2026-10-06_10-00-00Z.md": "transcript"}
    assert "[00:04]" not in note
    assert "{file: 2026-10-06_10-00-00Z.md, kind: transcript}" in note


def test_a_pointer_sentence_goes_and_a_stamped_attachment_is_the_transcript(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, f"{_FOLDER}/recorder.md", _TRANSCRIPT)
    _put(
        layout,
        _CALL,
        "---\ntitle: Harbor weekly\ntype: conversation\nattachments:\n"
        "  - {name: recorder.md, media_type: text/markdown, size: 70, role: supporting}\n"
        "---\nVerbatim transcript is the attachment `recorder.md`. Not copied into this body.\n",
    )

    said = _run(layout)

    assert any("1 pointer sentence(s) removed" in s for s in said)
    note = _read(layout, _CALL)
    assert "Verbatim transcript" not in note
    assert _roles(layout, _CALL) == {"recorder.md": "transcript"}
    assert "minutes: pending" in note


def test_a_transcript_a_heading_interrupts_is_left_and_named(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    body = f"## Summary\n\nWe ship.\n\n{_TRANSCRIPT}\n## Notes\n\nMore.\n"
    _put(layout, _CALL, f"---\ntitle: Harbor weekly\ntype: conversation\n---\n{body}")

    said = _run(layout)

    assert any("whose transcript a heading interrupts" in s and _CALL in s for s in said)
    assert _read(layout, _CALL).endswith(body)


def test_transcript_sections_and_a_single_stamped_line_move_with_the_transcript(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    tail = "[00:00] S1: Thank you.\n\n## Mic channel transcript\n\n[00:02] me: Bye.\n"
    _put(layout, _CALL, f"---\ntitle: Harbor weekly\ntype: conversation\n---\n## Summary\n\nA short goodbye.\n\n{tail}")

    _run(layout)

    assert _read(layout, _CALL).endswith("---\n## Summary\n\nA short goodbye.\n")
    assert _read(layout, f"{_FOLDER}/2026-10-06_10-00-00Z.transcript.md") == tail


def test_speaker_channels_become_speakers(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(
        layout,
        _CALL,
        (
            "---\ntitle: Harbor weekly\ntype: conversation\nextra:\n  speakers:\n    me: microphone\n    S1: system\n"
            "---\n## Summary\n\nWe ship.\n"
        ),
    )

    _run(layout)

    note = _read(layout, _CALL)
    assert "{label: me, basis: microphone channel}" in note
    assert "{label: S1, basis: system channel}" in note
    assert "extra:" not in note


def test_a_kind_file_loses_its_projection_and_the_inline_kinds_arrive(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    (layout.ontology_dir / "record.yml").unlink()
    ledger = read_ledger(layout)
    del ledger["record.yml"]
    layout.shipped_ledger.write_text("".join(f"{k}: {v}\n" for k, v in ledger.items()), encoding="utf-8")
    doc = layout.ontology_dir / "doc.yml"
    doc.write_text(doc.read_text(encoding="utf-8") + "projection:\n  source_role: source\n", encoding="utf-8")

    said = _run(layout)

    assert "projection" not in YAML(typ="safe").load(doc.read_text(encoding="utf-8"))
    assert (layout.ontology_dir / "record.yml").is_file()
    assert "record.yml" in read_ledger(layout)  # noted as shipped, so a second run has nothing to record
    assert any("removed it from doc.yml" in s for s in said)
    assert any("added the inline kinds record" in s for s in said)


def test_a_projection_marked_done_with_no_region_waits_again(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(
        layout,
        "Docs/pier-brief.md",
        "---\ntitle: Pier brief\ntype: doc\nattachments:\n  - {name: pier.pdf, media_type: application/pdf, size: 4, role: source}\n"
        "projection_status: done\nprojection: {engine: docling, fidelity: high}\n---\nThe brief.\n",
    )

    _run(layout)

    note = _read(layout, "Docs/pier-brief.md")
    assert "projection_status" not in note
    assert "{status: pending}" in note
    assert "docling" not in note


def test_a_projection_job_copy_writing_the_managed_region_is_replaced(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    copy = layout.jobs_dir / "project_attachment.py"
    copy.write_text("from a2kay.services.projection import replace_region\n", encoding="utf-8")

    said = _run(layout)

    assert "replace_region" not in copy.read_text(encoding="utf-8")
    assert any("replaced .a2kay/jobs/project_attachment.py" in s and "trust_vault" in s for s in said)


def test_a_second_run_changes_nothing_and_says_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(
        layout,
        _CALL,
        "---\ntitle: Harbor weekly\ntype: conversation\naudio: [a.wav]\ntranscriber: a speech model\n---\n## Summary\n\nWe ship.\n\n---\n\n"
        + _TRANSCRIPT,
    )
    _run(layout)
    before = _read(layout, _CALL)

    assert _run(layout) == []
    assert _read(layout, _CALL) == before
