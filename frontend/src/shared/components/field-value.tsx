import type { UiField } from "@/gen/types";
import { statusShape } from "@/shared/lib/status";
import { formatDuration, parseWhen, relativeDay } from "@/shared/lib/time";
import { Anchor, FOCUS_RING } from "./link";
import { Status } from "./status";
import { Tag } from "./tag";

/** What a status shape needs beyond the field: the queue's waiting class and the item's due date (both read from the ontology and the item). */
export interface StatusContext {
  waiting?: string | null;
  due?: string | null;
}

/** Absent, by the one notion the backend uses (AGENTS.md): null, "", [] and {} are absent; 0 and false are values. */
export function isEmptyValue(value: unknown): boolean {
  if (value === null || value === undefined || value === "") return true;
  if (Array.isArray(value)) return value.length === 0;
  return typeof value === "object" && Object.keys(value).length === 0;
}

const toText = (value: unknown): string =>
  typeof value === "string" ? value : (JSON.stringify(value) ?? String(value));

/** Keys for a list of values that may repeat: the value, and how many equal ones came before. */
function keysOf(values: unknown[]): string[] {
  const seen = new Map<string, number>();
  return values.map((value) => {
    const text = toText(value);
    const n = seen.get(text) ?? 0;
    seen.set(text, n + 1);
    return `${text}#${n}`;
  });
}

interface Ref {
  ref: string;
  title?: string | null;
  sensitivity?: string | null;
}

function asRef(value: unknown): Ref | null {
  if (typeof value === "string") return { ref: value };
  if (typeof value === "object" && value !== null && typeof (value as Ref).ref === "string") return value as Ref;
  return null;
}

function Link({ value }: { value: unknown }) {
  const ref = asRef(value);
  if (!ref) return toText(value);
  // A withheld entity comes back without its title: a ring and one word, no link (the UI reads at normal visibility).
  if (ref.sensitivity && !ref.title) return <Status shape="idle" label="private" />;
  return <Anchor href={`/ui/e/${ref.ref}`}>{ref.title ?? ref.ref}</Anchor>;
}

function Structured({ value }: { value: unknown }) {
  const entries: [string, unknown][] = Array.isArray(value)
    ? value.map((row, n) => [String(n + 1), row])
    : typeof value === "object" && value !== null
      ? Object.entries(value)
      : [];
  if (!entries.length) return toText(value);
  return (
    <details>
      <summary
        className={`cursor-pointer rounded-sm text-primary ${FOCUS_RING}`}
      >{`${entries.length} ${entries.length === 1 ? "item" : "items"}`}</summary>
      <dl className="mt-1.5 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 font-normal text-xs">
        {entries.map(([key, entry]) => (
          <div key={key} className="contents">
            <dt>{key}</dt>
            <dd className="wrap-anywhere">{toText(entry)}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

function One({ field, value, now, context }: { field: UiField; value: unknown; now: Date; context: StatusContext }) {
  if (field.classes && typeof value === "string") {
    const shape = statusShape({
      value,
      classes: field.classes,
      waiting: context.waiting,
      due: context.due,
      today: now,
    });
    return <Status shape={shape} label={value} />;
  }
  switch (field.type) {
    case "datetime": {
      const relative = relativeDay(value, now);
      return relative && parseWhen(value) ? (
        <time dateTime={String(value)} title={String(value)}>
          {relative}
        </time>
      ) : (
        toText(value)
      );
    }
    case "bool":
      return value ? "yes" : "no";
    case "link":
      return <Link value={value} />;
    case "object":
    case "inline":
      return <Structured value={value} />;
    case "int":
      return field.format === "duration" && typeof value === "number" ? formatDuration(value) : toText(value);
    default:
      return toText(value);
  }
}

/** One field's value, drawn by what the ontology says its type is (ADR 0082): the UI knows types, never which field is which.
 * Text only: a string is a text node. `now` is the clock for relative days (a test injects it). */
export function FieldValue({
  field,
  value,
  now = new Date(),
  context = {},
}: {
  field: UiField;
  value: unknown;
  now?: Date;
  context?: StatusContext;
}) {
  if (isEmptyValue(value)) return null;
  const structured = field.type === "object" || field.type === "inline";
  if (field.many && Array.isArray(value) && !structured) {
    const keys = keysOf(value);
    const tags = field.type === "string" && !field.classes;
    return (
      <span className="flex flex-wrap items-center gap-2">
        {value.map((item, n) => {
          const key = keys[n] ?? "";
          return tags ? (
            <Tag key={key}>{toText(item)}</Tag>
          ) : (
            <One key={key} field={{ ...field, many: false }} value={item} now={now} context={context} />
          );
        })}
      </span>
    );
  }
  return <One field={field} value={value} now={now} context={context} />;
}
