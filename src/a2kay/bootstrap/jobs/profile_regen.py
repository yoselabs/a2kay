"""profile-regen — the first real triggered job (ADR 0016 layer 2, ADR 0024).

Regenerates the emergent identity overlay ``Profile/me.distilled.md`` from the
hand-written kernel ``Profile/me.md`` plus the entities that link to it (which
project the user's identity through their work) plus recent activity, distilled
by the LLM. It writes ONLY the overlay through ``ctx.write_distilled`` — it never
touches the kernel (kernel edits stay a human action / future ``profile.suggest``).

Fires on a clock (``schedule``) to catch accreted backlink/activity drift, AND on
``profile.updated`` so a kernel edit is reflected promptly. Both routes share the
folded dispatcher's one in-flight set (ADR 0024), so it is never double-fired.

Under ``serve`` this runs as a LoopbackCtx job: every ``ctx`` call funnels back
through the one single-writer core over the spoke, so the subprocess opens no
store and writes no vault file directly. ``ctx.llm`` stays local to the subprocess.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from a2kay.jobsdk import JobCtx


__a2kay_job__ = {
    "name": "profile-regen",
    "schedule": "1d",
    "triggers": ["profile.updated"],
    "needs": ["llm"],
    "kinds": ["artifact"],
    "timeout_seconds": 300,
}

_PROFILE_TYPE = "profile"
_PROFILE_ID = "me"


def run(ctx: JobCtx) -> dict[str, Any]:
    # No kernel → nothing to distill. A vault may not have a profile yet; that is
    # a clean no-op, not an error. Presence is answered by ``read`` (the lean
    # surface folded ``exists`` away): a missing kernel raises NotFoundError.
    from a2kay.core.typed_errors import NotFoundError  # noqa: PLC0415 — kept local to the job

    try:
        kernel = ctx.read(ref=f"{_PROFILE_TYPE}/{_PROFILE_ID}", section="*")
    except NotFoundError:
        return {"distilled": False, "reason": "no_kernel"}
    kernel_body = kernel.body or ""

    # Backlinks project identity (Masui's user-page intent): the entities that
    # reference the profile reveal what the user works on.
    backlinks = ctx.graph.backlinks(type_=_PROFILE_TYPE, id_=_PROFILE_ID)
    links_summary = "\n".join(f"- {b['source_uri']} ({b['edge_type']})" for b in backlinks) or "(none yet)"

    # Recent activity: a light sample of the highest-volume type for freshness.
    recent_titles = [t for t in (getattr(i, "title", None) for i in ctx.list(type_="artifact", limit=10).items) if t]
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

    ctx.write_distilled(ref=f"{_PROFILE_TYPE}/{_PROFILE_ID}", body=narrative)

    return {
        "distilled": True,
        "kernel_chars": len(kernel_body),
        "backlinks": len(backlinks),
        "recent": len(recent_titles),
        "distilled_chars": len(narrative),
    }
