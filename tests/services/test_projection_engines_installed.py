"""Regression guard: the document-conversion engines a2kay depends on are actually installed.

WHY THIS EXISTS
---------------
`convert-md` is documented as *never raising* — an unconvertible attachment comes
back as a ``fidelity="failed"`` :class:`ConversionResult`, so
``services/projection.py`` can always write a stub. That contract is good for the
attachment pipeline and terrible for dependency drift: when convert-md v0.3.0 moved
every document engine (mammoth / markitdown / python-pptx / openpyxl /
pymupdf4llm) behind a ``[documents]`` extra, a2kay's bare ``convert-md`` dependency
kept resolving and kept importing. Nothing crashed. Every PDF/docx/pptx/xlsx
attachment would simply have started converting to "failed" — a silent capability
loss, discoverable only by noticing that projections stopped containing text.

WHAT THIS CATCHES
-----------------
Exactly one class of defect, but the class that hides best: **a declared engine is
not installed**. It is engine-list-agnostic on purpose — it walks whatever fallback
chain convert-md declares for each format and only inspects *why* conversion
failed. An engine that is present but chokes on the junk probe reports
``"<engine> failed on ..."``; an engine that is missing reports
``"<engine> unavailable: No module named ..."``. Only the second is a packaging
defect, and only the second fails this test.

WHAT IT DOES NOT CATCH
----------------------
- Behavioural drift in an engine that still imports (worse markdown, dropped
  tables, a fidelity grade that shifted). Same blind spot the rest of the suite has.
- Anything at all while the shelf pins are frozen. This test runs against the
  pinned convert-md, so it goes green until someone bumps the pin. It converts a
  silent production degradation into a loud red test **at the moment of upgrade**,
  which is the only moment it could have been cheap to fix. Catching drift *before*
  the bump needs a reverse-dependency run against shelf HEAD, which lives outside
  this repo.

HOW IT IS ARMED
---------------
It is a plain pytest test under ``tests/``, so it runs on ``make test`` and on
``make check`` (the DoD gate) with no separate invocation, no marker, and no opt-in
flag. There is no CI in this repo — ``make check`` is self-invoked by a human or an
agent, and that is the honest limit of this guard's arming.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.services.projection import project

if TYPE_CHECKING:
    from pathlib import Path

# The formats a2kay's attachment pipeline promises to project. Each must resolve to
# a real, installed engine chain in convert-md.
DOCUMENT_FORMATS = (".pdf", ".docx", ".pptx", ".xlsx")


@pytest.mark.parametrize("suffix", DOCUMENT_FORMATS)
def test_document_engine_chain_is_installed(tmp_path: Path, suffix: str) -> None:
    """Every declared document format has an engine chain whose libraries import.

    Probes with a deliberately invalid file: a *present* engine fails on content
    (``"... failed on ..."``); an *absent* engine fails on import
    (``"... unavailable: ..."``). Only the latter is a dependency defect.
    """
    probe = tmp_path / f"probe{suffix}"
    probe.write_bytes(b"not a real document")

    result = project(probe)

    unsupported = [w for w in result.warnings if w.startswith("unsupported_format")]
    assert not unsupported, f"convert-md no longer declares an engine chain for {suffix}: {unsupported}"

    unavailable = [w for w in result.warnings if "unavailable" in w]
    assert not unavailable, (
        f"{suffix} attachments cannot be converted — an engine library is missing: {unavailable}. "
        "a2kay must depend on `convert-md[documents]`; convert-md never raises, so this degrades "
        "silently to fidelity='failed' in production instead of failing at install time."
    )


def test_xlsx_projection_produces_content(tmp_path: Path) -> None:
    """End-to-end capability check on one real document, not just an import probe.

    Import probes prove a library is present; this proves the chain still turns a
    real workbook into markdown. xlsx is the cheap case — the fixture builder
    (openpyxl) is a declared dev dependency, so the test authors its own input.
    """
    openpyxl = pytest.importorskip("openpyxl")

    wb = openpyxl.Workbook()
    ws = wb.active
    # Marker words carry no markdown-significant characters on purpose: engines in the
    # chain legitimately escape `_`/`*` (markitdown renders `a_b` as `a\_b`), and this
    # test is about capability, not about which engine's escaping policy won.
    ws.append(["AlphaHeader", "BetaHeader"])
    ws.append(["GammaValue", 42])
    path = tmp_path / "book.xlsx"
    wb.save(path)

    result = project(path)

    assert result.fidelity != "failed", f"xlsx conversion failed: {result.warnings}"
    assert "AlphaHeader" in result.body_markdown
    assert "GammaValue" in result.body_markdown
