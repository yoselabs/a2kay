"""Fakes and helpers the warm-service tests share (``test_cold_start``, ``test_keep_warm``): a model that must not load, a
deterministic stand-in for one, a small vault, and a poll that waits for a condition."""

from __future__ import annotations

import asyncio
import hashlib
from typing import TYPE_CHECKING, NoReturn

from a2kay.app import build_components
from a2kay.services.search import embed
from tests._vault import init_plugin_vault, install_fixture_kinds

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.app import Components


def refuse_model(*_args: object, **_kwargs: object) -> NoReturn:
    msg = "the embedding model must not load on this path"
    raise AssertionError(msg)


def fake_vector(text: str) -> list[float]:
    digest = hashlib.sha256(text.encode()).digest()
    return [digest[i % len(digest)] / 255.0 for i in range(embed.EMBED_DIM)]


def fake_documents(texts: list[str]) -> list[list[float]]:
    return [fake_vector(t) for t in texts]


def components(tmp_path: Path) -> Components:
    vault, config = tmp_path / "vault", tmp_path / "cfg"
    layout = init_plugin_vault("kay-test", vault_root=vault, config_root=config, plugin="numbered")
    install_fixture_kinds(layout.ontology_dir)
    notes = layout.vault_root / "Notes"
    notes.mkdir(parents=True, exist_ok=True)
    # Written by hand before the process started: the older file a cold build must still find.
    (notes / "zephyr-notes.md").write_text(
        "---\ntype: note\ntitle: Zephyr notes\n---\n# Zephyr\nThe quorvex relay predates every entity.\n", encoding="utf-8"
    )
    return build_components("kay-test", vault_root=vault, config_root=config)


DRIVE_LIMIT = 60.0


async def poll(done: Callable[[], bool]) -> None:
    """Wait for ``done`` to hold, at most ``DRIVE_LIMIT``; the caller's assertion says what failed."""
    for _ in range(int(DRIVE_LIMIT / 0.01)):  # each sleep lasts at least 10 ms, so a loaded host only lengthens the wait
        if done():
            return
        await asyncio.sleep(0.01)
