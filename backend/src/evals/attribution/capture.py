"""Replay the call-attribution engine on the key's calls, through a running a2kay server, read only (a2kay-cc0s.1).

``predict`` is the engine on one call, fed exactly as the attribute-calls job feeds it
(``bundled_jobs/attribute_calls.py``): the calendar ``event_title`` (never the call's own title, which the bad tags
rebuilt), the last transcript attachment's turns joined as the opening, every project, company and person with its
aliases, the hybrid search cut to 500 characters and 5 hits per kind, and every person as a first-name rival. Unlike
the job it skips nothing the call already links: the key's tags are already linked, and skipping them would score
them as misses. It keeps every candidate's raw evidence, so the tier is computed at scoring time.

``capture`` asks the server that owns the vault, at the CLI endpoint it publishes (``cli.url`` in the instance's
config folder), and calls read verbs only: ``graph_query``, ``entity_read``, ``entity_attachment`` and
``search_search``. With no server up it refuses; it never opens the vault's files. No model is called: the search
uses the embeddings the server already holds.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Final, NotRequired, TypedDict, cast

from mcp_call import McpEndpoint

from a2kay.core.calls.call_attribution import KINDS, Known, candidates
from a2kay.core.calls.call_evidence import Turn, parse_turns, score
from a2kay.core.vault.layout import VaultLayout
from a2kay.wire.models import AttachmentResult

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence
    from pathlib import Path

    from evals.attribution.score import Candidate, Prediction

#: The job's search: 5 hits per kind, the query cut to 500 characters (``attribute_calls._search``).
PER_KIND: Final = 5
SEARCH_CHARS: Final = 500
_PAGE = 200
_TIMEOUT = 300.0


def predict(
    *, call: str, event_title: str | None, transcript: str | None, known: Sequence[Known], search: Callable[[str, str], Sequence[str]]
) -> Prediction:
    """One call's candidates with their raw evidence, as the job would find and score them."""
    turns: list[Turn] = parse_turns(transcript) if transcript else []
    opening = " ".join(turn.text for turn in turns)
    by_ref = {k.ref: k for k in known}
    people = [k for k in known if k.ref.startswith("person/")]

    def cut_search(text: str, kind: str) -> Sequence[str]:
        return list(search(text[:SEARCH_CHARS], kind))[:PER_KIND]

    rows: list[Candidate] = []
    for c in candidates(event_title=event_title, opening=opening, known=known, search=cut_search, per_kind=PER_KIND):
        if c.ref in by_ref:
            e = score(by_ref[c.ref], event_title=event_title, turns=turns, rivals=people)
            rows.append({"ref": c.ref, "via": list(c.via), "in_title": e.in_title, "mentions": e.mentions, "segments": e.segments})
    return {"call": call, "event_title": event_title, "transcript": transcript is not None, "candidates": rows}


class _Row(TypedDict):
    ref: str
    title: NotRequired[str | None]
    fields: NotRequired[dict[str, object] | None]


class _Page(TypedDict):
    items: list[_Row]
    next_cursor: NotRequired[str | None]


class _Held(TypedDict):
    fields: NotRequired[dict[str, object] | None]
    meta: dict[str, list[dict[str, str]]]


class Server:
    """The read verbs ``capture`` needs, on the server that owns the vault."""

    def __init__(self, endpoint: McpEndpoint) -> None:
        self._endpoint = endpoint

    def _call(self, verb: str, **arguments: object) -> dict[str, object]:
        result = self._endpoint.call(verb, arguments)
        if result.is_error or result.structured is None:
            text = " ".join(str(block.get("text", "")) for block in result.content)
            msg = f"{verb} failed: {text}"
            raise RuntimeError(msg)
        return result.structured

    def known(self) -> list[Known]:
        """Every project, company and person, as the job lists them."""
        found: list[Known] = []
        for kind in KINDS:
            cursor: str | None = None
            while True:
                page = cast(
                    "_Page", self._call("graph_query", type=kind, fields=["aliases"], limit=_PAGE, **({"cursor": cursor} if cursor else {}))
                )
                for row in page["items"]:
                    aliases = (row.get("fields") or {}).get("aliases") or ()
                    title = row.get("title") or row["ref"].split("/", 1)[1]
                    found.append(Known(row["ref"], title, aliases if isinstance(aliases, str) else tuple(cast("list[str]", aliases))))
                cursor = page.get("next_cursor")
                if not cursor:
                    break
        return found

    def call(self, ref: str) -> tuple[str | None, str | None, list[str]]:
        """A call's event title, its last transcript's text (``None`` without one) and its linked projects."""
        held = cast("_Held", self._call("entity_read", ref=ref, section="*"))
        fields = held.get("fields") or {}
        transcripts = [a for a in held["meta"].get("attachments", []) if a.get("role") == "transcript"]
        text: str | None = None
        if transcripts:
            data = self._call("entity_attachment", ref=ref, name=transcripts[-1]["name"])
            held_bytes = AttachmentResult.model_validate_json(json.dumps(data)).bytes or b""  # the wire model is the codec
            text = held_bytes.decode("utf-8", errors="replace")
        linked = cast("list[dict[str, str] | str]", fields.get("projects") or [])
        projects = [link["ref"] if isinstance(link, dict) else link for link in linked]
        return cast("str | None", fields.get("event_title")), text, projects

    def search(self, text: str, kind: str) -> list[str]:
        found = cast("_Page", self._call("search_search", query=text, kinds=[kind], limit=PER_KIND))
        return [hit["ref"] for hit in found["items"]]


def endpoint_url(instance: str = "default", config_root: Path | None = None) -> str:
    """The CLI endpoint of the running server for ``instance``; refuses when none is up."""
    path = VaultLayout.resolve(instance, None, config_root).cli_url_path
    try:
        url = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        url = ""
    if not url:
        msg = f"no running a2kay server for instance {instance!r} ({path} is missing): start it, this eval never opens the vault itself"
        raise RuntimeError(msg)
    return url


def capture(calls: Iterable[str], *, url: str, out: Path, live_tags: Path | None = None) -> int:
    """Write one prediction per call to ``out`` (JSON lines); return how many calls it captured.

    ``live_tags``, when given, gets each call's projects as the vault holds them now, to compare with the key."""
    tags: list[dict[str, object]] = []
    count = 0
    with McpEndpoint(url, timeout=_TIMEOUT, client_name="a2kay-eval-attribution") as endpoint, out.open("w", encoding="utf-8") as sink:
        server = Server(endpoint)
        known = server.known()
        for ref in calls:
            event_title, transcript, projects = server.call(ref)
            sink.write(
                json.dumps(predict(call=ref, event_title=event_title, transcript=transcript, known=known, search=server.search)) + "\n"
            )
            tags.append({"call": ref, "projects": projects})
            count += 1
    if live_tags is not None:
        live_tags.write_text("".join(json.dumps(row) + "\n" for row in tags), encoding="utf-8")
    return count


__all__ = ["PER_KIND", "SEARCH_CHARS", "Server", "capture", "endpoint_url", "predict"]
