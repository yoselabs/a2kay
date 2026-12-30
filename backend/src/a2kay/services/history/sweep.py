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
                        log.warning("history sweep left out: too large %s; refused %s", len(report.too_large), len(report.refused))
                    if on_report is not None:
                        on_report(report)
                except Exception:
                    log.exception("history sweep failed; the owner should inspect local history", exc_info=RuntimeError("details withheld"))
            await asyncio.sleep(tick)

    return service


__all__ = ["INTERVAL", "make_workspace_sweep_service"]
