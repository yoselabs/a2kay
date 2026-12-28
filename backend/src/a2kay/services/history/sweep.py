"""The daily workspace sweep — the rest of the tree into history (server-owned-history D20).

Verb writes and hand edits to entities are committed as they happen. Everything else an
owner leaves in the vault — a scratch file, an exported sheet — reaches history here: once
on the first serve that has never swept, then once a day. The stamp that says when it last
ran is machine-local (the instance's derived root), never in the vault.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Protocol

from atomic_io import atomic_write_text

from a2kay.services.history.commits import History, SweepReport, sweep_workspace

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.core.writes.write_scope import WriteScope

log = logging.getLogger(__name__)

INTERVAL = timedelta(hours=24)


class _SweepComponents(Protocol):
    @property
    def layout(self) -> VaultLayout: ...
    @property
    def write_scope(self) -> WriteScope: ...
    @property
    def history(self) -> History: ...


def _last(stamp: Path) -> datetime | None:
    try:
        return datetime.fromisoformat(stamp.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def make_workspace_sweep_service(
    components: _SweepComponents,
    *,
    stamp: Path | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    tick: float = 60.0,
    on_report: Callable[[SweepReport], None] | None = None,
) -> Callable[[object], Coroutine[object, object, None]]:
    """Build the sweep as one of serve's services: ``async def service(ctx)``.

    It checks every ``tick`` seconds whether a day has passed since the stamp (or whether
    there is no stamp) and sweeps when it has. ``on_report`` receives each sweep's report —
    what was committed, and what was too large or refused.
    """
    where = stamp or components.layout.derived_root / "history-sweep.stamp"

    async def service(_ctx: object) -> None:
        while True:
            last = _last(where)
            now = clock()
            if last is None or now - last >= INTERVAL:
                try:
                    report = await sweep_workspace(components.write_scope, components.history, vault=components.layout.vault_root)
                    where.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write_text(where, now.isoformat())
                    if report.too_large or report.refused:
                        log.warning("history sweep left out: too large %s; refused %s", report.too_large, report.refused)
                    if on_report is not None:
                        on_report(report)
                except Exception:
                    # A failed sweep must not end the service; the next tick tries again.
                    log.exception("history sweep failed")
            await asyncio.sleep(tick)

    return service


__all__ = ["INTERVAL", "make_workspace_sweep_service"]
