"""Unit tests for the projection backend seam + managed body region (D5).

Pure, no I/O. What is left here is what the projection job tests and the attachment
scenarios do not reach: embedded sentinels, the fidelity callout, the absent reconvert verb.
"""

from __future__ import annotations

from convert_md import ConversionResult

from a2kay.routers.entity import EntityRouter
from a2kay.services.projection import (
    PROJECTION_END,
    PROJECTION_START,
    render_region,
    render_stub_body,
    replace_region,
)


def test_high_fidelity_body_unchanged() -> None:
    high = ConversionResult(body_markdown="content", engine="x@1", fidelity="high")
    assert render_stub_body(high) == "content"


def test_no_reconvert_verb_on_entity_router() -> None:
    verb_names = {fn.__name__ for fn in EntityRouter.tools}
    assert "reconvert" not in verb_names
    assert "convert_inline" not in verb_names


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
