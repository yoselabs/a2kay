"""A route's two spellings (ADR 0067): the MCP call and the terminal command.

A kind declares a route as data (``ask``, ``verb``, ``args``). An agent over MCP is shown
``find(type="project", order="-when")``; the owner, or an agent at a terminal, is shown
``a2kay find --type project --order=-when``. One source, two renderings, so neither is a
translation the reader must get right (0 of 16 route-shaped calls ran as typed when the
spelling was left to the reader).

The CLI reads every non-scalar flag as JSON and takes a bare word for a string, so a string is
written bare, anything else as JSON. A value that starts with ``-`` (``-when``) is joined to its
flag with ``=``, or the parser reads it as another flag.
"""

from __future__ import annotations

import json
import shlex
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from a2kay.core.schema import RouteSpec


def mcp_call(route: RouteSpec) -> str:
    """``route`` as the tool call an MCP client makes: ``find(type="project", limit=5)``."""
    args = ", ".join(f"{name}={json.dumps(value)}" for name, value in route.args.items())
    return f"{route.verb}({args})"


def cli_call(route: RouteSpec) -> str:
    """``route`` as the command a terminal runs: ``a2kay find --type project --limit 5``."""
    words = ["a2kay", route.verb]
    for name, value in route.args.items():
        flag = f"--{name.replace('_', '-')}"
        text = value if isinstance(value, str) else json.dumps(value)
        words.extend([f"{flag}={text}"] if text.startswith("-") else [flag, text])
    return shlex.join(words)
