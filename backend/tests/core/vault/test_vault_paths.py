from __future__ import annotations

from a2kay.core.vault import vault_paths as vp


def test_config_keys_on_a_directory_not_a_filename() -> None:
    assert vp.is_config(".a2kay/prompt.md")
    assert vp.is_config("Projects/.hidden/x.md")
    assert not vp.is_config("Projects/136/.keep.md")


def test_a_note_inside_an_attachments_folder_is_not_indexable() -> None:
    assert not vp.is_indexable("Conversations/2026/10/2026-10-13_17-31-22Z.attachments/2026-10-13_17-31-22Z.md")
    assert not vp.is_indexable("Projects/harbor/attachments/2026-10-13-notes.md")
    assert vp.is_attachment("Projects/harbor/attachments/2026-10-13-notes.md")
    assert vp.is_indexable("Projects/harbor/docs/attachments-plan.md")
