from __future__ import annotations

import json
import shlex
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from a2kay.core.schema import RouteSpec


def mcp_call(route: RouteSpec) -> str:
    args = ", ".join(f"{name}={json.dumps(value)}" for name, value in route.args.items())
    return f"{route.verb}({args})"


def cli_call(route: RouteSpec) -> str:
    words = ["a2kay", route.verb]
    for name, value in route.args.items():
        flag = f"--{name.replace('_', '-')}"
        text = value if isinstance(value, str) else json.dumps(value)
        words.extend([f"{flag}={text}"] if text.startswith("-") else [flag, text])
    return shlex.join(words)
