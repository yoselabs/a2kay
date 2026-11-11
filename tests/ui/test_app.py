"""The UI's own scripts keep ADR 0078 item 6: a page's text is built as text nodes, never as HTML."""

from __future__ import annotations

from pathlib import Path

import pytest

_UI = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "ui"
_VENDORED = {"markdown-it.js"}
_HTML_SINKS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "DOMParser", "createContextualFragment", "srcdoc")


@pytest.mark.parametrize("script", sorted(p.name for p in _UI.glob("*.js") if p.name not in _VENDORED))
def test_a_script_has_no_way_to_put_markup_in_the_page(script: str) -> None:
    text = (_UI / script).read_text(encoding="utf-8")
    assert [s for s in _HTML_SINKS if s in text] == []


def test_the_vendored_library_says_how_it_was_built() -> None:
    head = (_UI / "markdown-it.js").read_text(encoding="utf-8")[:600]
    assert "markdown-it 14.1.0" in head
    assert "esbuild" in head
