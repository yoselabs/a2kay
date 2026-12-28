from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from a2kay.services.jobs.ctx import JobCtx


__a2kay_job__ = {
    "name": "profile-regen",
    "schedule": "1d",
    "triggers": ["profile.updated"],
    "needs": ["llm"],
    "timeout_seconds": 300,
}

_PROFILE_TYPE = "profile"
_PROFILE_ID = "me"


def run(ctx: JobCtx) -> dict[str, Any]:
    from a2kay.core.typed_errors import NotFoundError  # noqa: PLC0415

    try:
        kernel = ctx.read(type_=_PROFILE_TYPE, id_=_PROFILE_ID)
    except NotFoundError:
        return {"distilled": False, "reason": "no_kernel"}
    kernel_body = kernel.body or ""

    backlinks = ctx.graph.backlinks(type_=_PROFILE_TYPE, id_=_PROFILE_ID)
    links_summary = "\n".join(f"- {b['source_uri']} ({b['edge_type']})" for b in backlinks) or "(none yet)"

    recent_titles = [t for t in (getattr(i, "title", None) for i in ctx.list(type_="note", limit=10).items) if t]
    recent_summary = "\n".join(f"- {t}" for t in recent_titles) or "(none yet)"

    prompt = (
        "You are distilling a personal knowledge base into a short identity overlay.\n"
        "Below is the hand-written profile kernel, then the entities that link to the\n"
        "profile (the user's work projecting their identity), then recent activity.\n\n"
        "Write a concise third-person narrative (a few short paragraphs) that enriches\n"
        "the kernel with what the linked work and recent activity reveal. Do NOT\n"
        "contradict or restate the kernel verbatim. Output only the overlay prose.\n\n"
        f"## Profile kernel\n{kernel_body}\n\n"
        f"## Linked work ({len(backlinks)} backlinks)\n{links_summary}\n\n"
        f"## Recent activity\n{recent_summary}\n"
    )
    narrative = ctx.llm.complete(prompt).strip()

    ctx.write_distilled(type_=_PROFILE_TYPE, id_=_PROFILE_ID, body=narrative)

    return {
        "distilled": True,
        "kernel_chars": len(kernel_body),
        "backlinks": len(backlinks),
        "recent": len(recent_titles),
        "distilled_chars": len(narrative),
    }
