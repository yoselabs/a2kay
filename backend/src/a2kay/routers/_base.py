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
    slug: str
    group_description: str

    audit: AuditEmitter | None = None

    def __init__(self, *_args: object, **_kwargs: object) -> None:
        pass
