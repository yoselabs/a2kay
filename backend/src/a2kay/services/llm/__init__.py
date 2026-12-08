"""LLM provider seam for jobs — a2kay policy over the `any-llm` package (ADR 0019).

`ctx.llm` is a pluggable adapter. The adapters + factory live in `any-llm`
(``claude-code-cli`` default subscription-billed, ``anthropic-api`` secondary);
a2kay reads its machine-local ``registry.yml`` and translates `any-llm` errors into
its own typed errors (see :mod:`a2kay.services.llm.select`). Plain CRUD never needs
a provider.

``LLMAdapter`` is a2kay's own seam type (declared in
:mod:`a2kay.services.llm.select`), not a re-export of an `any-llm` name: the
job-facing contract stays sync + flat + ``str`` while `any-llm`'s provider protocol
evolved to async + structured in its v0.2.0.
"""

from __future__ import annotations

from a2kay.services.llm.select import LLMAdapter, select_provider

__all__ = ["LLMAdapter", "select_provider"]
