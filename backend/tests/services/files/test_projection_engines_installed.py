"""Regression guard: the document-conversion engines a2kay depends on are actually installed.

WHY THIS EXISTS
---------------
`convert-md` is documented as *never raising* — an unconvertible attachment comes
back as a ``fidelity="failed"`` :class:`ConversionResult`, so
``vaultfiles/projection.py`` can always write a stub. That contract is good for the
attachment pipeline and terrible for dependency drift: when convert-md v0.3.0 moved
every document engine (mammoth / markitdown / python-pptx / openpyxl /
pymupdf4llm) behind a ``[documents]`` extra, a2kay's bare ``convert-md`` dependency
kept resolving and kept importing. Nothing crashed. Every PDF/docx/pptx/xlsx
attachment would simply have started converting to "failed" — a silent capability
loss, discoverable only by noticing that projections stopped containing text.

WHAT THIS CATCHES
-----------------
A declared engine that is not installed, a format with no engine chain, and a
legacy format with no LibreOffice. That check is convert-md's own
``missing_engines`` since v0.10.0; it started as a probe here that converted a junk
file per format and grepped the warnings for "unavailable", which depended on the
text of convert-md's error messages.

WHAT IT DOES NOT CATCH
----------------------
- Behavioural drift in an engine that still imports (worse markdown, dropped
  tables, a fidelity grade that shifted). ``test_xlsx_projection_produces_content``
  covers one format end to end.
- Anything while the shelf pin is frozen. It goes red at the moment someone bumps
  the pin, which is the only moment the fix is cheap.

HOW IT IS ARMED
---------------
It is a plain pytest test under ``tests/``, so it runs on ``just test`` and on
``just check`` (the DoD gate) with no separate invocation, no marker, and no opt-in
flag. CI (``.github/workflows/ci.yml``) runs ``just check`` too, so the guard is armed there as
well as on every developer run.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from convert_md import missing_engines

from a2kay.vaultfiles.projection import project

if TYPE_CHECKING:
    from pathlib import Path

# The formats a2kay's attachment pipeline promises to project. Each must resolve to
# a real, installed engine chain in convert-md.
DOCUMENT_FORMATS = (".pdf", ".docx", ".pptx", ".xlsx")


def test_document_engine_chains_are_installed() -> None:
    assert missing_engines(DOCUMENT_FORMATS, env=os.environ) == {}, (
        "a2kay must depend on `convert-md[documents]`: convert-md never raises, so a missing "
        "engine degrades silently to fidelity='failed' in production instead of failing here."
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
