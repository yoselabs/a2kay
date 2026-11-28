"""The one port a2kay's shared server listens on unless told otherwise.

The agent endpoint, the owner API and the web UI share it (ADR 0078): one server, one
port. 8000 is where every web and API dev tool starts, so a2kay does not claim it; 7842
is unassigned and below the ephemeral range, so nothing hands it out by chance.
"""

from __future__ import annotations

DEFAULT_PORT = 7842

__all__ = ["DEFAULT_PORT"]
