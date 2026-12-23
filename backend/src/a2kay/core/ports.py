"""The numbers a2kay's processes agree on to talk: the shared server's port, and how long one verb may run.

The agent endpoint, the owner API and the web UI share it (ADR 0078): one server, one
port. 8000 is where every web and API dev tool starts, so a2kay does not claim it; 7842
is unassigned and below the ephemeral range, so nothing hands it out by chance.
"""

from __future__ import annotations

DEFAULT_PORT = 7842

#: How long one verb may run on the server, in seconds: a cold reindex of a large vault takes minutes.
CALL_TIMEOUT_SECONDS = 30 * 60.0

__all__ = ["CALL_TIMEOUT_SECONDS", "DEFAULT_PORT"]
