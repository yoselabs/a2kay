import { Fragment, type ReactNode } from "react";
import type { EntityRead, UiKind } from "@/gen/types.gen";
import { FieldValue } from "@/shared/components/field-value";
import { KindPill, Stamp } from "@/shared/components/stamp";
import { Tile } from "@/shared/ui/surface";
import { type FieldRow, fieldRows, statusContext, statusField, summaryLine } from "../lib/entity-fields";
import { kindOf } from "../lib/entity-links";

/** How private the entity is, as a chip with a lock drawn by the stylesheet. */
function Lock({ level }: { level: string }) {
  return (
    <span data-slot="lock" className="chip lock">
      {level}
    </span>
  );
}

/** The values of one row: a `ui.together` group reads `a to b (c)`, a field alone is its value. */
function RowValue({ row, now, context }: { row: FieldRow; now: Date; context: ReturnType<typeof statusContext> }) {
  const parts = row.fields.map((field, n) => ({
    slot: row.slots[n] ?? 0,
    node: <FieldValue field={field} value={row.values[n]} now={now} context={context} />,
    key: field.name ?? String(n),
  }));
  const lead = parts.filter((part) => part.slot === 0);
  const second = parts.filter((part) => part.slot === 1);
  const rest = parts.filter((part) => part.slot > 1);
  const out: ReactNode[] = [];
  for (const part of lead) out.push(<span key={part.key}>{part.node}</span>);
  for (const part of second)
    out.push(
      <span key={part.key}>
        {out.length ? " to " : null}
        {part.node}
      </span>,
    );
  if (rest.length) {
    out.push(
      <span key="rest">
        {out.length ? " (" : null}
        {rest.map((part, n) => (
          <span key={part.key}>
            {n ? ", " : null}
            {part.node}
          </span>
        ))}
        {out.length ? ")" : null}
      </span>,
    );
  }
  return <>{out}</>;
}

/** The fields the entity holds, one row each, laid out by the ontology (design section 2). */
function FieldPanel({ kind, values, now }: { kind: UiKind | undefined; values: Record<string, unknown>; now: Date }) {
  const rows = fieldRows(kind, values);
  if (!rows.length) return null;
  const context = statusContext(kind, values);
  return (
    <dl className="spec" aria-label="Fields">
      {rows.map((row) => (
        <Fragment key={row.key}>
          <dt>{row.label}</dt>
          <dd>
            {row.lock ? <Lock level={String(row.values[0])} /> : <RowValue row={row} now={now} context={context} />}
          </dd>
        </Fragment>
      ))}
    </dl>
  );
}

/** The header tile: who the entity is (stamp, kind, ref, status, title, summary line) and the field panel beside it. */
export function EntityHeader({ entity, kind, now }: { entity: EntityRead; kind: UiKind | undefined; now: Date }) {
  const values = entity.fields ?? {};
  const status = statusField(kind, values);
  const summary = summaryLine(kind, values, now);
  const name = kindOf(entity.ref);
  return (
    <Tile className="head">
      <div>
        <div className="top">
          <Stamp kind={name} size="lg" />
          <div className="row">
            <KindPill kind={name} />
            <span className="id">{entity.ref}</span>
            {status ? (
              <FieldValue field={status.field} value={status.value} now={now} context={statusContext(kind, values)} />
            ) : null}
            {entity.sensitivity ? <Lock level={entity.sensitivity} /> : null}
            {entity.meta?.effective_trust === "low" ? <span className="chip">trust: low</span> : null}
          </div>
        </div>
        <h1 className="title">{entity.title ?? entity.ref}</h1>
        {summary ? <p className="lede">{summary}</p> : null}
      </div>
      <FieldPanel kind={kind} values={values} now={now} />
    </Tile>
  );
}

const stamp = (when: string | null | undefined) => (when ? when.slice(0, 16).replace("T", " ") : null);

/** The footer line: when it was created and last changed, its version, and the names of its attachments. */
export function EntityFooter({ entity }: { entity: EntityRead }) {
  const meta = entity.meta ?? {};
  const files = (meta.attachments ?? []).map((file) => file.name).filter(Boolean);
  return (
    <p className="foot" data-slot="entity-footer">
      {meta.created ? (
        <span>
          <b>Created</b> {stamp(meta.created)}
        </span>
      ) : null}
      {meta.updated ? (
        <span>
          <b>Updated</b> {stamp(meta.updated)}
        </span>
      ) : null}
      {meta.version ? (
        <span>
          <b>Version</b> <span className="mono">{meta.version}</span>
        </span>
      ) : null}
      {files.length ? (
        <span>
          <b>Attachments</b> {files.length} · {files.join(", ")}
        </span>
      ) : null}
    </p>
  );
}
