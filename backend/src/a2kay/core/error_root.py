"""The root of a2kay's typed errors, and the one error the address model itself raises.

Apart from the catalogue (``typed_errors``, which re-exports both and holds every other code) because ``uri``
raises ``InvalidArgumentError`` while the catalogue names ``Entity``, which names ``uri``.
"""

from __future__ import annotations

from typing import ClassVar

from a2effect import AppError, ErrorKind


class A2KayError(AppError, abstract=True):
    """Root of every a2kay-raised typed error; abstract, so it is never raised itself.

    ``kind`` is narrowed from the base's ``ClassVar[str]`` to a2effect's ``ErrorKind``
    literal. The base is deliberately open — ``a2effect.register_error_kind`` lets a
    consumer add one — but a2kay registers none, so for a2kay the open annotation only
    meant a ``kind`` with a typo in it type-checked here and failed at dispatch instead.
    """

    kind: ClassVar[ErrorKind]


class InvalidArgumentError(A2KayError, ValueError):
    """A parameter's value is outside its valid set or malformed. ``details``:
    ``argument``, ``allowed`` (when there is a set), ``value`` (when it helps).

    Also a ``ValueError``: a type or id that cannot form a ``kay://`` address raises this
    from :mod:`a2kay.core.uri`, and a reader that skips unaddressable text catches it."""

    kind: ClassVar[ErrorKind] = "input"
    code = "invalid_argument"
