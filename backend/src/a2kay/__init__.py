"""a2kay — personal knowledge base as an MCP application.

The package root imports nothing. It used to re-export ``build_components``, so importing
ANY a2kay module — a job's ``a2kay.core.uri``, the CLI's first line — first loaded the
composition root and every service behind it, and a module that only wanted the version
had to read installed metadata to avoid reaching ``app`` (architecture review
candidate 3). Import the composition root from :mod:`a2kay.app`.
"""

from __future__ import annotations

__version__ = "0.1.0"

__all__ = ["__version__"]
