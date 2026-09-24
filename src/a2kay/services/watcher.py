"""On-serve filesystem watcher: out-of-band edits → reconcile → bus (a2kay-fs-watcher).

a2kay's change bus fires on a2kay's *own* verb writes. An out-of-band edit
(Obsidian, ``git pull``) never calls a verb, so nothing fires and the index goes
stale until someone runs ``admin reconcile``. This on-serve service closes that
gap event-drivenly: it watches the vault with ``watchfiles`` (native FS events —
inotify/FSEvents), and on a debounced burst of ``.md`` changes runs the same
in-process ``admin.reconcile`` the reactive-reconcile path already uses, which
re-indexes the divergence AND publishes ``ChangeEvent``s so reactive jobs fire.

It is the *automatic driver* of reconcile — identical to what
``test_reactive_reconcile_e2e`` does by hand, on every FS burst instead of once.

Runs on **every** ``serve`` (freshness is index-only and needs no spoke); reactive
jobs additionally fire only when the job-trigger service (the spoke) is present.
a2kay's own writes are seen too but are harmless: ``reconcile`` is content-hash
based, so an already-indexed file shows no divergence → no bus event, no double
fire (worst case: a redundant scan, coalesced by the debounce).
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any, Protocol

from watchfiles import awatch

from a2kay.core import vault_paths

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine

    from watchfiles import Change

    from a2kay.core.layout import VaultLayout

log = logging.getLogger(__name__)

# watchfiles' own DefaultFilter drops .git/__pycache__/editor-temp files. On top of
# that we only care about entity markdown: skip non-.md, a2kay internals, and the
# indexer-skipped distilled overlays (which reconcile ignores anyway).
_DEFAULT_DEBOUNCE_MS = 1600


def _is_entity_md(_change: Change, path: str) -> bool:
    """watchfiles filter: only out-of-band-relevant entity ``.md`` files."""
    # `path` here is ABSOLUTE, so only the name-shaped rules apply: `is_config` keys on
    # dot-DIRECTORIES and would exclude every vault that happens to live under one.
    if not path.endswith(".md") or vault_paths.is_derived(path):
        return False
    return "/.a2kay/" not in path.replace("\\", "/")


class _WatcherComponents(Protocol):
    # Read-only members: `app.Components` is a frozen dataclass, so a read-write
    # protocol member is not satisfied by it (and would make the protocol invariant).
    @property
    def layout(self) -> VaultLayout: ...
    # AdminRouter, but its `reconcile` is decorator-wrapped; we only call
    # `.reconcile()` on it, so type it loosely rather than mismatch the wrapper.
    @property
    def admin_router(self) -> Any: ...


class _ServeContextLike(Protocol):
    internal_url: str | None


def make_fs_watcher_service(
    components: _WatcherComponents,
    *,
    debounce_ms: int = _DEFAULT_DEBOUNCE_MS,
) -> Callable[[_ServeContextLike], Coroutine[Any, Any, None]]:
    """Build the on-serve FS-watcher service (one of the ``serve_services``).

    Returns ``async def service(ctx)``. It watches ``layout.vault_root`` for entity
    ``.md`` changes and, per debounced burst, runs ``admin.reconcile`` in-process —
    reusing the reactive-reconcile → bus path so out-of-band edits both refresh the
    index and fire reactive jobs. Unlike the scheduler it is **not** spoke-gated:
    freshness is valuable on every serve. Cancelled cleanly on serve shutdown.
    """

    async def service(_ctx: _ServeContextLike) -> None:
        vault = components.layout.vault_root
        stop = asyncio.Event()
        try:
            async for _changes in awatch(
                vault,
                watch_filter=_is_entity_md,
                debounce=debounce_ms,
                stop_event=stop,
                recursive=True,
            ):
                try:
                    await components.admin_router.reconcile()
                except Exception:
                    # A reconcile failure must not kill the watch loop.
                    log.exception("fs-watcher: reconcile failed for an out-of-band change")
        except asyncio.CancelledError:
            stop.set()
            raise

    return service


__all__ = ["make_fs_watcher_service"]
