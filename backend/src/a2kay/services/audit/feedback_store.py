from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from lean_wire import is_empty, prune_dict
from pydantic import BaseModel, ConfigDict, field_validator

from a2kay.core.vault.slug import slugify
from a2kay.vaultfiles.documents import read_fields, write_document

if TYPE_CHECKING:
    import builtins
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.audit.store import AuditEntry, AuditStore

_TRAIL_WINDOW_SECONDS = 120.0
_TRAIL_LIMIT = 20


class FeedbackRecord(BaseModel):
    """One persisted feedback report — and the shape of its frontmatter.

    Field order IS the frontmatter's key order: what the reporter said first, then
    the machine context, then the timestamp. `path` is the one field that is not in
    the file, because it IS the file.

    This used to be stated three times — the frontmatter dict on the way out, the
    record built from the same values two lines later, and the record rebuilt
    field-by-field on the way back in. All three now come from here.
    """

    model_config = ConfigDict(frozen=True)

    situation: str = ""
    friction: str = ""
    suggestion: str | None = None
    kind: str = "ux"
    source_tool: str = "a2kay"
    instance: str = "default"
    a2kay_version: str = ""
    ts: str = ""
    path: str = ""

    @field_validator("situation", "friction", "suggestion", "kind", "source_tool", "instance", "a2kay_version", "ts", mode="before")
    @classmethod
    def _as_text(cls, value: object) -> object:
        return value if value is None or isinstance(value, str) else str(value)

    @classmethod
    def from_frontmatter(cls, *, path: str, frontmatter: Mapping[str, object]) -> FeedbackRecord:
        present = {key: value for key, value in frontmatter.items() if not is_empty(value)}
        return cls.model_validate({**present, "path": path})

    def frontmatter(self) -> dict[str, object]:
        return prune_dict(self.model_dump(mode="json", exclude={"path"}))


class FeedbackStore:
    def __init__(
        self,
        *,
        layout: VaultLayout,
        audit: AuditStore | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        trail_window_seconds: float = _TRAIL_WINDOW_SECONDS,
        trail_limit: int = _TRAIL_LIMIT,
    ) -> None:
        self._layout = layout
        self._audit = audit
        self._clock = clock
        self._trail_window_seconds = trail_window_seconds
        self._trail_limit = trail_limit

    def write(
        self,
        *,
        situation: str,
        friction: str,
        suggestion: str | None = None,
        kind: str = "ux",
        source_tool: str = "a2kay",
        instance: str = "default",
        a2kay_version: str = "",
    ) -> FeedbackRecord:
        ts = self._clock()
        ts_iso = ts.isoformat()
        directory = self._layout.feedback_dir
        directory.mkdir(parents=True, exist_ok=True)
        path = self._unique_path(directory, ts, situation or friction)

        record = FeedbackRecord(
            situation=situation,
            friction=friction,
            suggestion=suggestion,
            kind=kind,
            source_tool=source_tool,
            instance=instance,
            a2kay_version=a2kay_version,
            ts=ts_iso,
            path=str(path.relative_to(self._layout.vault_root)),
        )
        body = self._render_body(situation, friction, suggestion, instance, ts)
        write_document(path, record.frontmatter(), body)
        return record

    def list(
        self,
        *,
        kind: str | None = None,
        source_tool: str | None = None,
        since: datetime | None = None,
    ) -> builtins.list[FeedbackRecord]:
        directory = self._layout.feedback_dir
        if not directory.exists():
            return []
        records: list[FeedbackRecord] = []
        for file in directory.glob("*.md"):
            fm = read_fields(file)
            if fm is None:
                continue
            rec_kind = str(fm.get("kind", "ux"))
            rec_source = str(fm.get("source_tool", "a2kay"))
            rec_ts = str(fm.get("ts", ""))
            if kind is not None and rec_kind != kind:
                continue
            if source_tool is not None and rec_source != source_tool:
                continue
            if since is not None and (not rec_ts or _parse_ts(rec_ts) < since):
                continue
            records.append(FeedbackRecord.from_frontmatter(path=str(file.relative_to(self._layout.vault_root)), frontmatter=fm))
        records.sort(key=lambda r: r.ts, reverse=True)
        return records

    def _unique_path(self, directory: Path, ts: datetime, slug_source: str) -> Path:
        base = f"{ts.strftime('%Y%m%dT%H%M%S')}-{slugify(slug_source, fallback='feedback')}"
        candidate = directory / f"{base}.md"
        suffix = 1
        while candidate.exists():
            candidate = directory / f"{base}-{suffix}.md"
            suffix += 1
        return candidate

    def _render_body(self, situation: str, friction: str, suggestion: str | None, instance: str, ts: datetime) -> str:
        lines = [situation.strip(), "", f"**Friction:** {friction.strip()}"]
        if suggestion:
            lines += ["", f"**Suggestion:** {suggestion.strip()}"]
        lines += ["", "## Recent activity", ""]
        lines.append(self._render_trail(instance, ts))
        return "\n".join(lines).rstrip() + "\n"

    def _render_trail(self, instance: str, ts: datetime) -> str:
        rows = self._recent_audit(instance, ts)
        if not rows:
            return "_(no recent audit activity)_"
        out = ["| ts | verb | result | latency_ms |", "| --- | --- | --- | --- |"]
        out.extend(f"| {e.ts.isoformat()} | {e.verb} | {e.result} | {e.latency_ms} |" for e in rows)
        return "\n".join(out)

    def _recent_audit(self, instance: str, ts: datetime) -> builtins.list[AuditEntry]:
        if self._audit is None:
            return []
        since = ts - timedelta(seconds=self._trail_window_seconds)
        entries = self._audit.query(since=since, until=ts, limit=self._trail_limit)
        entries = [e for e in entries if e.instance == instance and e.verb != "meta.feedback"]
        entries.sort(key=lambda e: e.ts)
        return entries


def _parse_ts(value: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


__all__ = ["FeedbackRecord", "FeedbackStore"]
