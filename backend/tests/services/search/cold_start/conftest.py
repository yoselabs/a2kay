from __future__ import annotations

import pytest

from a2kay.services.search import embed
from tests.services.search._warm_support import fake_documents, fake_vector, refuse_model


@pytest.fixture(autouse=True)
def no_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embed, "embed_documents", refuse_model)
    monkeypatch.setattr(embed, "embed_query", refuse_model)


@pytest.fixture
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embed, "embed_documents", fake_documents)
    monkeypatch.setattr(embed, "embed_query", fake_vector)
