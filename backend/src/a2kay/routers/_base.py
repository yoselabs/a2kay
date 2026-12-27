"""a2kay's verb-router base and its verb declarations.

A verb is declared once with the shelf's ``verbs``: `read` and `write` below are `verbs.read` and `verbs.write` with
a2kay's one policy folded in (the vault is a closed world: `open_world=False`). The registry name of a verb is
``<router slug>_<leaf>`` (what the job spoke and the CLI endpoint call it); the agent surface renames it in the
`shape` hook (``entity_read`` is ``read`` there).
"""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING

import verbs

if TYPE_CHECKING:
    from a2kay.services.audit.middleware import AuditEmitter

read = functools.partial(verbs.read, open_world=False)
write = functools.partial(verbs.write, open_world=False)
Surface = verbs.Surface


class Router:
    """Base for a2kay's verb routers: an MRO anchor with a `slug` namespace contract.

    Inert: each router marks its verbs with `@read`/`@write` and does its own dependency wiring in `__init__`;
    `verbs.App.include` collects the marked methods.
    """

    slug: str
    group_description: str

    #: The `@audited` emitter, injected by app wiring. Declared here so every router
    #: shares one typed DI contract instead of six untyped `self.audit = None` lines;
    #: `audited` reads it off `self` and no-ops when it is absent (CLI / unit tests).
    audit: AuditEmitter | None = None

    def __init__(self, *_args: object, **_kwargs: object) -> None:
        # a2kay routers call bare super().__init__(); the base has nothing to wire.
        pass
