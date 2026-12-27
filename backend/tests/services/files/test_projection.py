"""What projects, and how a projection reads (ADR 0054). Pure, no I/O but a tmp folder.

What the job tests and the attachment scenarios do not reach: the choice by format, the
fidelity callout, the text search reads for each attachment, and the absent reconvert verb.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from convert_md import ConversionResult

from a2kay.core.entity import AttachmentEntry, AttachmentProjection
from a2kay.routers.entity import EntityRouter
from a2kay.vaultfiles.projection import initial, readable, render
from tests._verbs import verbs_of

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("name", "media_type", "expected"),
    [
        pytest.param("deck.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation", "pending", id="a-deck"),
        pytest.param("contract.pdf", "application/pdf", "pending", id="a-pdf"),
        pytest.param("snapshot.html", "text/html", "pending", id="a-web-page-is-text-but-converts"),
        pytest.param("call.wav", "audio/wav", "none", id="a-recording-has-no-converter"),
        pytest.param("genome.gz", "application/gzip", "none", id="data-has-no-converter"),
        pytest.param("transcript.md", "text/markdown", None, id="markdown-reads-as-itself"),
        pytest.param("berths.csv", "text/csv", None, id="a-csv-reads-as-itself"),
    ],
)
def test_what_a_new_attachment_records_is_chosen_by_its_format(name: str, media_type: str, expected: str | None) -> None:
    found = initial(name, media_type)
    assert (found.status if found is not None else None) == expected


def test_a_file_with_no_converter_says_why() -> None:
    assert initial("call.wav", "audio/wav") == AttachmentProjection(status="none", reason="no_converter")


def test_high_fidelity_text_is_the_converted_markdown() -> None:
    high = ConversionResult(body_markdown="content", engine="x@1", fidelity="high")
    assert render(high) == "content"


def test_partial_fidelity_leads_with_a_callout_naming_what_was_lost() -> None:
    result = ConversionResult(body_markdown="body", engine="markitdown@1", fidelity="partial", lost=["tables", "headers"])
    text = render(result)
    assert text.startswith("> [!warning] Conversion fidelity: partial")
    assert "Lost: tables, headers" in text


def _entry(name: str, media_type: str, projection: AttachmentProjection | None) -> AttachmentEntry:
    return AttachmentEntry(name=name, media_type=media_type, size=1, role="supporting", projection=projection)


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        pytest.param(
            _entry("deck.pdf", "application/pdf", AttachmentProjection(status="done", file="deck.pdf.md")), "mirror", id="a-done-projection"
        ),
        pytest.param(_entry("deck.pdf", "application/pdf", AttachmentProjection(status="pending")), None, id="a-pending-projection"),
        pytest.param(_entry("transcript.md", "text/markdown", None), "prose", id="a-transcript"),
        pytest.param(_entry("berths.csv", "text/csv", None), None, id="data-is-not-searched"),
        pytest.param(_entry("gone.md", "text/markdown", None), None, id="a-file-not-on-disk"),
    ],
)
def test_the_text_search_reads_for_an_attachment(tmp_path: Path, entry: AttachmentEntry, expected: str | None) -> None:
    (tmp_path / "deck.pdf.md").write_text("mirror", encoding="utf-8")
    (tmp_path / "transcript.md").write_text("prose", encoding="utf-8")
    (tmp_path / "berths.csv").write_text("1,berth", encoding="utf-8")
    assert readable(tmp_path, entry) == expected


def test_no_reconvert_verb_on_entity_router() -> None:
    verb_names = {v.name.removeprefix("entity_") for v in verbs_of(EntityRouter)}
    assert "reconvert" not in verb_names
    assert "convert_inline" not in verb_names
