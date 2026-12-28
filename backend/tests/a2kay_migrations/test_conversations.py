"""The conversation step of ``a2kay migrate`` (``a2kay_migrations/recordings/conversations.py``, ADR 0063).

The scenario in ``migrate_an_older_vault.feature`` drives the main path through the CLI. What is left here
are the edges it does not reach.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay.bootstrap.install import record_shipped
from a2kay_migrations.migrate import migrate_vault
from a2kay_migrations.recordings.conversations import migrate_conversations

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_CALL = "Calls/2026/10/2026-10-06_10-00-00Z.md"
_CONVERSATION = "Conversations/2026/10/2026-10-06_10-00-00Z.md"


def _old_kind(layout: VaultLayout) -> str:
    """The shipped conversation kind as the vault held it when it was `call`."""
    shipped = (layout.ontology_dir / "conversation.yml").read_text(encoding="utf-8")
    return shipped.replace("name: conversation", "name: call").replace("Conversations/", "Calls/").replace("started_at", "recorded_at")


def _vault(tmp_path: Path, *, edited: bool = False) -> VaultLayout:
    """A kernel vault as format 5 left it: `call.yml` (unedited unless ``edited``) and a call in `Calls/`."""
    layout = init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    old = layout.ontology_dir / "call.yml"
    old.write_text(_old_kind(layout), encoding="utf-8")
    (layout.ontology_dir / "conversation.yml").unlink()
    record_shipped(layout, {"call.yml": old})  # the ledger notes the copy as unedited
    if edited:
        old.write_text(
            "name: call\nid: {type: instant}\nfile_pattern: Calls/{yyyy}/{mm}/{id}.md\nwhen_to_use: A call we had.\n"
            "shape: leaf\ntime: recorded_at\nsummary: [recorded_at]\nfields:\n"
            "  - {name: title, type: string, required: true}\n  - {name: recorded_at, type: datetime, required: false}\n",
            encoding="utf-8",
        )
    _put(layout, _CALL, "---\ntitle: Harbor weekly\ntype: call\nrecorded_at: '2026-10-06T10:00:00Z'\n---\n## Summary\nWe ship.\n")
    _put(layout, "Calls/2026/10/2026-10-06_10-00-00Z.attachments/2026-10-06_10-00-00Z.transcript.md", "[00:00] S1: We ship.\n")
    return layout


def _put(layout: VaultLayout, rel: str, text: str) -> None:
    path = layout.vault_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read(layout: VaultLayout, rel: str) -> str:
    return (layout.vault_root / rel).read_text(encoding="utf-8")


def _run(layout: VaultLayout) -> list[str]:
    said: list[str] = []
    migrate_conversations(layout, said.append)
    return said


def test_an_unedited_call_kind_becomes_the_shipped_conversation_and_the_call_moves_with_its_files(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    said = _run(layout)
    assert "the kind call is conversation now: ontology/call.yml -> conversation.yml" in said
    assert not (layout.ontology_dir / "call.yml").exists()
    kind = (layout.ontology_dir / "conversation.yml").read_text(encoding="utf-8")
    assert "name: conversation" in kind
    assert "medium" in kind
    assert "call.yml" not in layout.shipped_ledger.read_text(encoding="utf-8")
    text = _read(layout, _CONVERSATION)
    assert "type: conversation\n" in text
    assert "started_at: '2026-10-06T10:00:00Z'" in text
    assert "recorded_at" not in text
    assert (layout.vault_root / "Conversations/2026/10/2026-10-06_10-00-00Z.attachments/2026-10-06_10-00-00Z.transcript.md").is_file()
    assert not (layout.vault_root / "Calls").exists()


def test_an_edited_call_kind_is_renamed_retargeted_and_given_the_new_fields(tmp_path: Path) -> None:
    layout = _vault(tmp_path, edited=True)
    _run(layout)
    kind = (layout.ontology_dir / "conversation.yml").read_text(encoding="utf-8")
    assert "A call we had." in kind
    assert "file_pattern: Conversations/{yyyy}/{mm}/{id}.md" in kind
    assert "time: started_at" in kind
    assert "summary: [started_at]" in kind
    assert "recorded_at" not in kind
    for name in ("medium", "channel", "ended_at"):
        assert f"name: {name}" in kind


def test_every_link_to_a_call_points_at_the_conversation_and_a_word_in_prose_does_not(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(
        layout,
        "Projects/harbor/observations/2026/10/ship-friday.md",
        "---\ntitle: Robin says we ship on Friday (a call/meeting recap)\ntype: observation\n"
        "derived_from: ['[[call/2026-10-06_10-00-00Z|Harbor weekly]]']\nabout:\n  - call/2026-10-06_10-00-00Z\n---\n"
        "Said on kay://entity/call/2026-10-06_10-00-00Z.\n",
    )
    _run(layout)
    text = _read(layout, "Projects/harbor/observations/2026/10/ship-friday.md")
    assert "[[conversation/2026-10-06_10-00-00Z|Harbor weekly]]" in text
    assert "  - conversation/2026-10-06_10-00-00Z\n" in text
    assert "kay://entity/conversation/2026-10-06_10-00-00Z" in text
    assert "(a call/meeting recap)" in text


def test_a_kind_file_the_vault_edited_has_its_links_to_call_retargeted(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    record = layout.ontology_dir / "record.yml"
    record.write_text(
        record.read_text(encoding="utf-8").replace(
            "enum: [audio, transcript, notes, chat, email]", "enum: [audio, transcript, notes, chat]"
        )
    )
    observation = layout.ontology_dir / "observation.yml"
    observation.write_text(
        observation.read_text(encoding="utf-8").replace("link[conversation|", "link[call|").replace("happened", "came to pass")
    )
    said = _run(layout)
    assert "link[conversation|source|doc|inbox|journal|experiment]" in observation.read_text(encoding="utf-8")
    assert "enum: [audio, transcript, notes, chat, email]" in record.read_text(encoding="utf-8")
    assert any("ontology/observation.yml" in s for s in said)


def test_docs_and_sources_that_look_like_a_chat_or_mail_thread_are_named_once_and_left(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    mail = "---\ntitle: Re: gauge quote\ntype: doc\n---\nFrom: Robin Vale\nTo: Sam Rook\nSubject: gauge quote\n\nTwo gauges.\n"
    _put(layout, "Docs/re-gauge-quote.md", mail)
    _put(layout, "Sources/crane-chat.md", "---\ntitle: Crane chat\ntype: source\nsource_type: chat export\n---\nThe crane group.\n")
    _put(layout, "Docs/brief.md", "---\ntitle: Brief\ntype: doc\ndoc_type: brief\n---\nFrom here we sail.\n")
    said = _run(layout)
    named = [s for s in said if s.startswith("  looks like a conversation:")]
    assert named == ["  looks like a conversation: Docs/re-gauge-quote.md", "  looks like a conversation: Sources/crane-chat.md"]
    assert _read(layout, "Docs/re-gauge-quote.md") == mail
    assert _run(layout) == []


def test_the_retired_ids_of_call_join_conversation(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    ledger = layout.vault_root / ".a2kay" / "retired-ids.json"
    ledger.write_text(json.dumps({"call": ["2026-01-01_00-00-00Z"], "decision": 3}), encoding="utf-8")
    _run(layout)
    assert json.loads(ledger.read_text(encoding="utf-8")) == {"conversation": ["2026-01-01_00-00-00Z"], "decision": 3}


def test_a_second_run_says_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _run(layout)
    assert _run(layout) == []


def test_the_whole_migration_leaves_a_call_from_format_two_a_conversation_with_records(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _CALL, "---\ntitle: Harbor weekly\ntype: call\naudio: [a.wav]\n---\n## Summary\nWe ship.\n")
    migrate_vault(layout, lambda _s: None)
    text = _read(layout, _CONVERSATION)
    assert "type: conversation" in text
    assert "{file: a.wav, kind: audio, stored: false}" in text


@pytest.mark.parametrize(
    "value",
    [
        "source_lost: call/2026-10-06_10-00-00Z and call/2026-10-07_10-00-00Z were both\n  never recorded",
        "source_lost: call/2026-10-06_10-00-00Z and\n  call/2026-10-07_10-00-00Z were never recorded",
        "source_lost: >-\n  call/2026-10-06_10-00-00Z and call/2026-10-07_10-00-00Z\n  were lost",
        "derived_from: [call/2026-10-06_10-00-00Z, call/2026-10-07_10-00-00Z,\n  call/2026-10-08_10-00-00Z]",
    ],
)
def test_one_run_rewrites_every_call_ref_in_a_value_however_it_wraps(tmp_path: Path, value: str) -> None:
    layout = _vault(tmp_path)
    rel = "Projects/harbor/observations/2026/10/lost.md"
    _put(layout, rel, f"---\ntitle: Lost\ntype: observation\n{value}\n---\nBody.\n")
    _run(layout)
    text = _read(layout, rel)
    assert "call/2026" not in text
    assert text.count("conversation/2026") == value.count("call/2026")
    _run(layout)
    assert _read(layout, rel) == text
