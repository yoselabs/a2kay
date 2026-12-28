from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from a2kay.services.jobs.ctx import JobCtx


__a2kay_job__ = {
    "name": "intro-regen",
    "schedule": "1d",
    "needs": ["llm"],
    "timeout_seconds": 300,
}


def run(ctx: JobCtx) -> dict[str, Any]:
    recent_titles = [t for t in (getattr(i, "title", None) for i in ctx.list(type_="note", limit=15).items) if t]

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
