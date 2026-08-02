"""LLM provider seam for jobs — a2kay policy over the `anyllm` package (ADR 0019).

`ctx.llm` is a pluggable adapter. The adapters + factory live in `anyllm`
(``claude-code-cli`` default subscription-billed, ``anthropic-api`` secondary);
a2kay reads its machine-local ``registry.yml`` and translates `anyllm` errors into
its own typed errors (see :mod:`a2kay.services.llm.select`). Plain CRUD never needs
a provider.

``LLMAdapter`` is a2kay's own seam type (declared in
:mod:`a2kay.services.llm.select`), not a re-export of an `anyllm` name: the
job-facing contract stays sync + flat + ``str`` while `anyllm`'s provider protocol
evolved to async + structured in its v0.2.0.
"""

from __future__ import annotations

from a2kay.services.llm.select import LLMAdapter, select_provider

__all__ = ["LLMAdapter", "select_provider"]
