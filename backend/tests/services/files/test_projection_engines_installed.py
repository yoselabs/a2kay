from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from convert_md import missing_engines

from a2kay.vaultfiles.projection import project

if TYPE_CHECKING:
    from pathlib import Path

DOCUMENT_FORMATS = (".pdf", ".docx", ".pptx", ".xlsx")


def test_document_engine_chains_are_installed() -> None:
    assert missing_engines(DOCUMENT_FORMATS, env=os.environ) == {}, (
        "a2kay must depend on `convert-md[documents]`: convert-md never raises, so a missing "
        "engine degrades silently to fidelity='failed' in production instead of failing here."
    )


def test_xlsx_projection_produces_content(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["AlphaHeader", "BetaHeader"])
    ws.append(["GammaValue", 42])
    path = tmp_path / "book.xlsx"
    wb.save(path)

    result = project(path)

    assert result.fidelity != "failed", f"xlsx conversion failed: {result.warnings}"
    assert "AlphaHeader" in result.body_markdown
    assert "GammaValue" in result.body_markdown
