"""The real read-the-call job as a filer (a2kay-ptj9.16), driven in-process over a throwaway vault with a faked model.

No model is called: `ScriptedModel` stands where the codex lane answers. Its `oracle` mode answers from the gold the way a
perfect reader would (quotes, names as said, due words), so what the score then measures is the job's own rules: resolving
parties, parents, dates, firmness, dedupe. Its `blank` mode hears nothing. The vault is built in a temp folder; the real
vault is never opened.
"""

from __future__ import annotations

import json
import os
import tempfile
from typing import TYPE_CHECKING, TypedDict, cast

from evals.commitments.gold import norm

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

    from evals.commitments.gold import Call, Gold, GoldTask
    from evals.commitments.score import FiledTask

_EVIDENCE = "Evidence follows as JSON:\n"


class _Heard(TypedDict):
    quote: str


class _Option(TypedDict):
    ref: str
    said: list[str]


class _Evidence(TypedDict, total=False):
    """The slice of the job's evidence JSON the scripted model reads: an extract has `transcript`, a judge `heard` and options."""

    transcript: str
    heard: _Heard
    open_tasks: list[_Option]


def _title_of(ref: str) -> str:
    return ref.split("/", 1)[1].replace("-", " ").title()


def _task_for(gold: Gold, quote: str) -> GoldTask | None:
    return next((g for g in gold.tasks if any(norm(quote) in norm(e) or norm(e) in norm(quote) for e in g.excerpts)), None)


class ScriptedModel:
    """What `ctx.llm` is to the job: `complete(prompt) -> str`. `oracle` answers from the gold, `blank` finds nothing."""

    def __init__(self, gold: Gold, mode: str = "oracle") -> None:
        self.gold = gold
        self.mode = mode
        self.prompts = 0

    def complete(self, prompt: str, **_: object) -> str:
        self.prompts += 1
        evidence: _Evidence = json.loads(prompt[prompt.index(_EVIDENCE) + len(_EVIDENCE) :])
        if "heard" in evidence:
            return self._judge(evidence)
        return self._extract(evidence)

    def _call_of(self, transcript: str) -> Call:
        return next(c for c in self.gold.calls.values() if c.transcript == transcript)

    def _extract(self, evidence: _Evidence) -> str:
        if self.mode == "blank":
            return json.dumps({"commitments": []})
        call = self._call_of(evidence["transcript"])
        names = {ref: label for label, ref in call.speakers.items() if ref}
        out: list[dict[str, object]] = []
        for task in self.gold.tasks:
            if call.id not in task.calls:
                continue
            quote = next(e for e in task.excerpts if norm(e) in norm(call.transcript))
            line = next(ln for ln in call.transcript.splitlines() if norm(quote) in norm(ln))
            speaker = line.split("] ", 1)[-1].split(":", 1)[0]
            if task.assignee is None:
                assignee = speaker if call.speakers.get(speaker, "x") is None and task.firmness != "unaccepted" else None
            else:
                assignee = speaker if call.speakers.get(speaker) == task.assignee else names.get(task.assignee, _title_of(task.assignee))
            out.append(
                {
                    "title": task.id.replace("-", " ").capitalize(),
                    "quote": quote,
                    "assignee": assignee,
                    "owed_to": [names.get(o, _title_of(o)) for o in task.owed_to],
                    "project": task.project,
                    "firmness": task.firmness,
                    "due_words": task.due_words.get(call.id),
                }
            )
        return json.dumps({"commitments": out})

    def _judge(self, evidence: _Evidence) -> str:
        task = _task_for(self.gold, evidence["heard"]["quote"])
        for option in evidence["open_tasks"]:
            if task and any(_task_for(self.gold, said) is task for said in option["said"]):
                return json.dumps({"verdict": "same", "task": option["ref"]})
        return json.dumps({"verdict": "different"})


def _ref_of(value: object) -> str | None:
    value = value.get("ref") if isinstance(value, dict) else getattr(value, "ref", value)
    return str(value) if value else None


def _links(value: object) -> list[str]:
    if not value:
        return []
    items = [value] if isinstance(value, (str, dict)) else list(cast("Iterable[object]", value))
    return [r for r in map(_ref_of, items) if r]


def file_with_job(gold: Gold, model: ScriptedModel, root: Path) -> tuple[list[FiledTask], dict[str, object]]:
    """Run `read-the-call` over every gold call in date order; return the filed tasks as predictions and the job's result."""
    os.environ.setdefault("A2KAY_FAKE_MODELS", "1")
    import asyncio  # noqa: PLC0415

    from a2kay.app import build_components, init_vault  # noqa: PLC0415 - heavy, and only this filer needs the app
    from a2kay.bootstrap.jobs import read_the_call  # noqa: PLC0415
    from a2kay.jobsdk.ctx import JobContext  # noqa: PLC0415
    from a2kay.services.llm import LLMAdapter  # noqa: PLC0415, TC001

    vault, cfg = root / "vault", root / "cfg"
    init_vault("eval", vault_root=vault, config_root=cfg)
    router = build_components("eval", vault_root=vault, config_root=cfg)

    def make(type_: str, id_: str, title: str, fields: dict[str, object], *, body: str = "Notes.\n", transcript: str | None = None) -> None:
        asyncio.run(router.entity_router.create(type_=type_, id_=id_, title=title, fields=fields, body=body, transcript=transcript))

    people = {ref: label for c in gold.calls.values() for label, ref in c.speakers.items() if ref}
    for ref, label in sorted(people.items()):
        make("person", ref.split("/")[1], label, {})
    projects = sorted({p for t in gold.tasks if (p := t.project)} | {p for c in gold.calls.values() for p in c.projects})
    for ref in projects:
        make("project", ref.split("/")[1], _title_of(ref), {"tags": ["roster"]})
    ids: dict[str, str] = {}
    for call in sorted(gold.calls.values(), key=lambda c: c.date):
        ref = f"conversation/{call.date.isoformat()}_10-00-00Z"
        ids[ref] = call.id
        speakers = [{"label": lb, **({"person": p} if p else {})} for lb, p in call.speakers.items()]
        fields: dict[str, object] = {
            "medium": "call",
            "started_at": f"{call.date.isoformat()}T10:00:00+00:00",
            "projects": list(call.projects),
            "people": [p for p in call.speakers.values() if p],
            "speakers": speakers,
        }
        make(
            type_="conversation",
            id_=ref.split("/")[1],
            title=call.id,
            fields=fields,
            body="## Summary\nA call.\n",
            transcript=call.transcript,
        )
    ctx = JobContext(
        entity_router=router.entity_router,
        graph_router=router.graph_router,
        meta_router=router.meta_router,
        search_router=router.search_router,
        llm=cast("LLMAdapter", model),
        job="read-the-call",
    )
    result = read_the_call.run(ctx, {"conversations": list(ids), "limit": len(ids)})
    predicted: list[FiledTask] = []
    for row in ctx.list(type_="task", limit=200).items:
        held = ctx.read(ref=row.ref)
        f = held.fields
        parent = _ref_of(held.ancestors[-1]) if held.ancestors else None
        predicted.append(
            {
                "assignee": _ref_of(f.get("assignee")),
                "owed_to": _links(f.get("owed_to")),
                "firmness": cast("str | None", f.get("firmness")),
                "due": str(f["due"]) if f.get("due") else None,
                "due_approximate": bool(f.get("due_approximate")),
                "project": parent if parent and parent.startswith("project/") else None,
                "derived_from": [ids.get(r, r) for r in _links(f.get("derived_from"))],
                "excerpts": [str(e.get("quote")) for e in cast("list[dict[str, object]]", f.get("excerpts") or []) if e.get("quote")],
            }
        )
    return predicted, result


def job_filer(mode: str = "oracle") -> Callable[[Gold], list[FiledTask]]:
    """The real job, faked model in `mode`, as a filer: a temp vault per run."""

    def filer(gold: Gold) -> list[FiledTask]:
        with tempfile.TemporaryDirectory(prefix="a2kay-commitments-eval-") as tmp:
            from pathlib import Path  # noqa: PLC0415

            return file_with_job(gold, ScriptedModel(gold, mode), Path(tmp))[0]

    return filer
