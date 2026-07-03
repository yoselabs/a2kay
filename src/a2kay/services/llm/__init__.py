"""LLM provider adapters for jobs (ADR 0019).

`ctx.llm` is a pluggable adapter. v0.1 ships ``claude-code-cli`` (default,
subscription-billed) and ``anthropic-api``. Provider selection reads machine-
local ``registry.yml``; plain CRUD never needs a provider.
"""

from __future__ import annotations

from a2kay.services.llm.anthropic_api import AnthropicApiAdapter
from a2kay.services.llm.base import LLMAdapter
from a2kay.services.llm.claude_code_cli import ClaudeCodeCliAdapter
from a2kay.services.llm.select import select_provider

__all__ = ["AnthropicApiAdapter", "ClaudeCodeCliAdapter", "LLMAdapter", "select_provider"]
