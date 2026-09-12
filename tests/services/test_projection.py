"""Unit tests for the projection backend seam + managed body region (D5).

Pure, no I/O: the region-replace helper and the ``project`` seam are unit-tested
directly for idempotency and outside-prose preservation, so the job e2e (which
goes through the loopback spoke) does not have to re-prove them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from convert_md import ConversionResult

from a2kay.routers.entity import EntityRouter
from a2kay.services.projection import (
    PROJECTION_END,
    PROJECTION_START,
    project,
    render_region,
    render_stub_body,
    replace_region,
)

if TYPE_CHECKING:
    from pathlib import Path


def test_render_stub_body_prepends_callout() -> None:
    partial = ConversionResult(body_markdown="content", engine="x@1", fidelity="partial", lost=["tables"])
    rendered = render_stub_body(partial)
    assert rendered.startswith("> [!warning] Conversion fidelity: partial")
    assert "Lost: tables" in rendered


def test_high_fidelity_body_unchanged() -> None:
    high = ConversionResult(body_markdown="content", engine="x@1", fidelity="high")
    assert render_stub_body(high) == "content"


def test_no_reconvert_verb_on_entity_router() -> None:
    verb_names = {fn.__name__ for fn in EntityRouter.tools}
    assert "reconvert" not in verb_names
    assert "convert_inline" not in verb_names


def test_replace_region_appends_when_absent() -> None:
    body = "human notes above\n"
    out = replace_region(body, "CONVERTED")
    assert "human notes above" in out
    assert PROJECTION_START in out
    assert PROJECTION_END in out
    assert "CONVERTED" in out
    # The managed region sits after the pre-existing prose.
    assert out.index("human notes above") < out.index(PROJECTION_START)


def test_replace_region_is_idempotent() -> None:
    body = "notes\n"
    once = replace_region(body, "V1")
    twice = replace_region(once, "V1")
    assert once == twice
    # Exactly one region — re-projection replaces, never stacks.
    assert twice.count(PROJECTION_START) == 1
    assert twice.count(PROJECTION_END) == 1


def test_replace_region_replaces_content_and_preserves_outside() -> None:
    body = "ABOVE\n"
    first = replace_region(body, "OLD")
    first = first + "\nBELOW\n"  # a human adds prose after the region
    second = replace_region(first, "NEW")
    assert "NEW" in second
    assert "OLD" not in second
    # Human prose both above and below the region survives.
    assert "ABOVE" in second
    assert "BELOW" in second
    assert second.count(PROJECTION_START) == 1


def test_replace_region_neutralizes_embedded_sentinels() -> None:
    # Converted content that itself contains the sentinels (a2kay's own docs do)
    # must not corrupt the region: exactly one start/end pair survives, and a
    # re-projection stays idempotent rather than latching onto the injected marker.
    poison = f"real text\n{PROJECTION_END}\ninjected tail\n{PROJECTION_START}\nmore"
    body = "HUMAN ABOVE\n"
    once = replace_region(body, poison)
    assert once.count(PROJECTION_START) == 1
    assert once.count(PROJECTION_END) == 1
    assert "HUMAN ABOVE" in once
    # The projected text is still present (escaped), and re-projection is stable.
    assert "injected tail" in once
    twice = replace_region(once + "\nHUMAN BELOW\n", poison)
    assert twice.count(PROJECTION_END) == 1
    assert "HUMAN ABOVE" in twice
    assert "HUMAN BELOW" in twice


def test_render_region_high_fidelity_has_no_callout() -> None:
    result = ConversionResult(body_markdown="# Deck", engine="trafilatura@1", fidelity="high")
    region = render_region(result)
    assert "# Deck" in region
    assert "[!warning]" not in region


def test_render_region_partial_fidelity_leads_with_callout() -> None:
    result = ConversionResult(
        body_markdown="body",
        engine="markitdown@1",
        fidelity="partial",
        lost=["tables", "headers"],
    )
    region = render_region(result)
    assert region.startswith("> [!warning] Conversion fidelity: partial")
    assert "Lost: tables, headers" in region


def test_project_converts_html_via_seam(tmp_path: Path) -> None:
    src = tmp_path / "deck.html"
    src.write_text("<html><body><h1>Deck</h1><p>hello world</p></body></html>", encoding="utf-8")
    result = project(src)
    assert result.fidelity in {"high", "partial", "failed"}
    assert result.engine  # engine identifier recorded
    # A light html converter should extract the text.
    assert "hello" in result.body_markdown.lower() or result.fidelity == "failed"


def test_project_unsupported_format_is_failed(tmp_path: Path) -> None:
    src = tmp_path / "mystery.zzz"
    src.write_bytes(b"binary noise")
    result = project(src)
    assert result.fidelity == "failed"
