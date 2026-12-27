"""a2kay's seam over the shelf's ``any-file`` (entity-attachments, D-2).

The name, path, sniff and twin rules themselves are tested in ``any-file``; these pin what
a2kay adds: a refused name or an escaping reference is ``invalid_argument`` naming the
argument, and the media types any host allows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError
from a2kay.core.vault.attachments import resolve_within, safe_attachment_name
from a2kay.vaultfiles.attachments import _media_type_allowed, _resolve_media_type

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("bad", ["", "..", "../evil", "/abs.txt"])
def test_a_refused_name_is_invalid_argument(bad: str) -> None:
    with pytest.raises(A2KayError) as exc:
        safe_attachment_name(bad)
    assert exc.value.code == "invalid_argument"
    assert exc.value.details == {"argument": "name", "value": bad}
    assert str(exc.value).startswith("invalid_attachment_name:")


@pytest.mark.parametrize("ref", ["../../etc/passwd", "/etc/passwd"])
def test_an_escaping_reference_is_invalid_argument(tmp_path: Path, ref: str) -> None:
    root = tmp_path / "vault"
    root.mkdir(parents=True)
    with pytest.raises(A2KayError) as exc:
        resolve_within(root, ref)
    assert exc.value.code == "invalid_argument"
    assert exc.value.details["argument"] == "name"
    assert str(exc.value).startswith("attachment_out_of_bounds:")


@pytest.mark.parametrize("name", ["budget.xlsx", "letter.docx", "deck.pptx", "notes.odt", "calls.jsonl", "genome.vcf.gz"])
def test_office_and_data_files_are_allowed_on_any_host(name: str) -> None:
    """a2kay-6cqa: python:3.12-slim has no /etc/mime.types, and .xlsx/.docx were refused there."""
    assert _media_type_allowed(_resolve_media_type(name, None))
