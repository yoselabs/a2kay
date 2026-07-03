"""Surface detection — which client drove an invocation (ADR 0022).

Activity rows are tagged with the originating ``surface`` (claude.ai,
claude-code, cursor, cli, …) so the user can later see where a change came
from. a2kit does not yet expose the transport/client id on the per-call
context (a2kit ask A2), so v0.1 records ``unknown`` whenever that hint is
absent — never a guess. When A2 lands, callers pass the transport hint and the
mapping below resolves it.
"""

from __future__ import annotations

UNKNOWN = "unknown"

# Best-effort mapping from a transport/client hint to a stable surface label.
_HINTS: dict[str, str] = {
    "claude.ai": "claude.ai",
    "claude-ai": "claude.ai",
    "claude-code": "claude-code",
    "claudecode": "claude-code",
    "cursor": "cursor",
    "windsurf": "windsurf",
    "cli": "cli",
    "stdio": "claude-code",  # default stdio MCP consumer in v0.1 is claude-code
}


def detect_surface(transport_hint: str | None = None) -> str:
    """Resolve a surface label from a transport hint; ``unknown`` if absent.

    Never guesses: an unrecognized non-empty hint passes through verbatim so we
    keep the signal rather than collapsing it to ``unknown``.
    """
    if not transport_hint:
        return UNKNOWN
    return _HINTS.get(transport_hint.lower(), transport_hint)


__all__ = ["UNKNOWN", "detect_surface"]
