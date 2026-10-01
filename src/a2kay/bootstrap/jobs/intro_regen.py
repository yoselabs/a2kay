"""intro-regen — distills the discovery "active context" overlay (ADR 0015, ADR 0024).

Regenerates ``.a2kay/context.distilled.md`` — the overlay that enriches ``intro``'s
``memory`` section — from a light sample of recent activity, distilled by the LLM.
It writes ONLY the un-indexed overlay through ``ctx.write_context_overlay``; it never
creates, updates, moves, or deletes an entity.

Schedule-only (no ``triggers``): the memory overlay is a periodic digest of recent
activity, not a reaction to a single entity edit. A per-entity trigger would re-distill
the whole digest on every document edit — chatty and the wrong shape. (profile-regen differs
because a kernel IS one entity whose edit should reflect promptly.)

Under ``serve`` this runs as a LoopbackCtx job: ``ctx.write_context_overlay`` funnels
back through the one single-writer core over the spoke, so the subprocess opens no store
and writes no vault file directly. ``ctx.llm`` stays local to the subprocess.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from a2kay.jobsdk import JobCtx


__a2kay_job__ = {
    "name": "intro-regen",
    "schedule": "1d",
    "needs": ["llm"],
    "kinds": ["artifact"],
    "timeout_seconds": 300,
}


def run(ctx: JobCtx) -> dict[str, Any]:
    # A light sample of recent activity: the highest-volume type is a good proxy
    # for "what the user is working on" (mirrors profile-regen's freshness sample).
    recent_titles = [t for t in (getattr(i, "title", None) for i in ctx.list(type_="artifact", limit=15).items) if t]

    # Nothing to summarize → a clean no-op, not an error (a fresh vault is valid).
    if not recent_titles:
        return {"distilled": False, "reason": "no_activity"}

    recent_summary = "\n".join(f"- {t}" for t in recent_titles)

    prompt = (
        "You are distilling a personal knowledge base's recent activity into a short\n"
        "'active context' brief for an agent that is about to start work. Below is a\n"
        "sample of recently-touched items.\n\n"
        "Write a concise brief (a few sentences) describing what the user appears to be\n"
        "working on right now and where attention is focused. Output only the brief prose.\n\n"
        f"## Recent activity\n{recent_summary}\n"
    )
    brief = ctx.llm.complete(prompt).strip()

    ctx.write_context_overlay(body=brief)

    return {
        "distilled": True,
        "recent": len(recent_titles),
        "distilled_chars": len(brief),
    }
