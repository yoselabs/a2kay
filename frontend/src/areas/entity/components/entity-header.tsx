import { LockKeyhole } from "lucide-react";
import type { ReactNode } from "react";
import type { EntityRead, UiKind } from "@/gen/types";
import { FieldList } from "@/shared/components/field-list";
import { FieldValue } from "@/shared/components/field-value";
import { KindPill, Stamp } from "@/shared/components/stamp";
import { Tile } from "@/shared/components/tile";
import { Badge } from "@/shared/ui/badge";
import { type FieldRow, fieldRows, statusContext, statusField, summaryLine } from "../lib/entity-fields";
import { kindOf } from "../lib/entity-links";

/** The sentence under a title: the soft ink, a line a reader can follow. */
export function Lede({ children }: { children: ReactNode }) {
  return (
    <p data-slot="lede" className="mb-3.5 max-w-[60ch] text-[15.5px] text-soft">
      {children}
    </p>
  );
}

/** A small pressed-in chip: a fact about the entity that is not a field. */
function Chip({ children, ...props }: React.ComponentProps<"span">) {
  return (
    <Badge
      variant="secondary"
      data-slot="chip"
      className="rounded-md bg-muted px-2.5 font-semibold text-soft shadow-(--press-s)"
      {...props}
    >
      {children}
    </Badge>
  );
}

/** How private the entity is, as a chip with a lock. */
function Lock({ level }: { level: string }) {
  return (
    <Chip data-slot="lock">
      <LockKeyhole />
      {level}
    </Chip>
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
    <FieldList
      aria-label="Fields"
      items={rows.map((row) => ({
        key: row.key,
        label: row.label,
        value: row.lock ? <Lock level={String(row.values[0])} /> : <RowValue row={row} now={now} context={context} />,
      }))}
    />
  );
}

/** The header tile: who the entity is (stamp, kind, ref, status, title, summary line) and the field panel beside it. */
export function EntityHeader({ entity, kind, now }: { entity: EntityRead; kind: UiKind | undefined; now: Date }) {
  const values = entity.fields ?? {};
  const status = statusField(kind, values);
  const summary = summaryLine(kind, values, now);
  const name = kindOf(entity.ref);
  return (
    <Tile
      data-slot="entity-header"
      className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_23.75rem] gap-7 px-6.5 py-6"
    >
      <div>
        <div className="mb-3.5 flex items-center gap-3">
          <Stamp kind={name} size="lg" />
          <div data-slot="entity-meta" className="flex flex-wrap items-center gap-2">
            <KindPill kind={name} />
            <span data-slot="entity-ref" className="font-mono text-muted-foreground text-xs">
              {entity.ref}
            </span>
            {status ? (
              <FieldValue field={status.field} value={status.value} now={now} context={statusContext(kind, values)} />
            ) : null}
            {entity.sensitivity ? <Lock level={entity.sensitivity} /> : null}
            {entity.meta?.effective_trust === "low" ? <Chip>trust: low</Chip> : null}
          </div>
        </div>
        <h1 className="mb-3 text-balance font-bold font-serif text-display leading-[1.08] tracking-tight">
          {entity.title ?? entity.ref}
        </h1>
        {summary ? <Lede>{summary}</Lede> : null}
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
  const label = "font-semibold text-soft";
  return (
    <p data-slot="entity-footer" className="mt-4 flex flex-wrap gap-x-6.5 text-muted-foreground text-xs">
      {meta.created ? (
        <span>
          <b className={label}>Created</b> {stamp(meta.created)}
        </span>
      ) : null}
      {meta.updated ? (
        <span>
          <b className={label}>Updated</b> {stamp(meta.updated)}
        </span>
      ) : null}
      {meta.version ? (
        <span>
          <b className={label}>Version</b> <span className="font-mono">{meta.version}</span>
        </span>
      ) : null}
      {files.length ? (
        <span>
          <b className={label}>Attachments</b> {files.length} · {files.join(", ")}
        </span>
      ) : null}
    </p>
  );
}
