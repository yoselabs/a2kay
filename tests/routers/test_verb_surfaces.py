"""A verb's surfaces are checked when it is declared (mcp-surface, verb-surface-names).

An unknown name used to be dropped silently, leaving the verb mounted nowhere.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

import pytest

from a2kay.routers import _base as verb
from a2kay.routers._base import VERB_MARKER_ATTR

if TYPE_CHECKING:
    from collections.abc import Callable

_DECORATORS: list[Callable[..., Any]] = [verb.read, verb.write, verb.list_]


async def _noop() -> None:
    return None


def _expose(decorator: Callable[..., Any], surfaces: tuple[verb.Surface, ...] | None) -> tuple[str, ...]:
    fn = decorator(surfaces=surfaces)(_noop)
    marker: verb.VerbMarker = getattr(fn, VERB_MARKER_ATTR)
    return marker.expose


@pytest.mark.parametrize("decorator", _DECORATORS)
@pytest.mark.parametrize(
    ("surfaces", "match"),
    [
        # The cast defeats the Literal on purpose: this checks the runtime guard, which a caller
        # outside the type checker (or one that silences it) still hits.
        pytest.param(cast("tuple[verb.Surface, ...]", ("mpc", "cli")), r"'mpc'.*'mcp', 'api', 'cli'", id="unknown-surface"),
        pytest.param((), "no surface", id="empty-surface-list"),
    ],
)
def test_a_bad_surface_list_is_refused_at_declaration(
    decorator: Callable[..., Any], surfaces: tuple[verb.Surface, ...], match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        _expose(decorator, surfaces)


def test_known_surfaces_mount_in_canonical_order() -> None:
    assert _expose(verb.read, ("cli", "api")) == ("api", "cli")
    assert _expose(verb.read, None) == ("mcp", "api", "cli")
