import type { UiField, UiKind } from "@/gen/types";
import { type Shape, statusShape } from "@/shared/lib/status";
import { dayDiff, parseWhen } from "@/shared/lib/time";

const SHORT = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });

/** A due date for a table cell or a card: "18 Jan"; `null` when `value` is no date. */
export function shortDate(value: unknown): string | null {
  const when = parseWhen(value);
  return when ? SHORT.format(when) : null;
}

/** What a due date says of one item: its shape (a dot, a half, a diamond, a ring) and the words beside it ("overdue 2 d", "20 Jan"). */
export function dueStatus(input: { due: unknown; live: boolean; today: Date }): { shape: Shape; label: string } | null {
  const date = shortDate(input.due);
  if (!date) return null;
  const left = dayDiff(input.due, input.today) ?? 0;
  const shape = statusShape({ live: input.live, due: String(input.due), today: input.today });
  if (input.live && left < 0) return { shape, label: `overdue ${-left} d` };
  if (input.live && left === 0) return { shape, label: "due today" };
  return { shape, label: input.live && left === 1 ? "due tomorrow" : date };
}

/** One piece of a card's meta line. */
export type MetaItem =
  | { key: string; type: "due"; shape: Shape; label: string }
  | { key: string; type: "value"; field: UiField; value: unknown }
  | { key: string; type: "flag"; label: string }
  | { key: string; type: "link"; ref: string; title: string };

const present = (value: unknown) =>
  !(value === null || value === undefined || value === "" || (Array.isArray(value) && value.length === 0));

/** The first entity a link-typed value points to, as ref and title. */
function firstRef(value: unknown): { ref: string; title: string } | null {
  const one = Array.isArray(value) ? value[0] : value;
  if (typeof one === "string") return { ref: one, title: one };
  if (typeof one === "object" && one !== null && typeof (one as { ref?: unknown }).ref === "string") {
    const r = one as { ref: string; title?: string | null };
    return { ref: r.ref, title: r.title ?? r.ref };
  }
  return null;
}

/**
 * The meta line of a card, from what the ontology says (ADR 0082): the kind's summary fields in order (the queue's due field as a
 * shape and words, a true flag as its name, any other value as it is), then the queue's owner and due when the summary lacks
 * them, then the first single link by its title. A field that is many, an object or inline never appears; an empty value is skipped.
 */
export function cardMeta(input: {
  kind: UiKind;
  due: string | null;
  owner: string | null;
  link: UiField | undefined;
  fields: Record<string, unknown>;
  live: boolean;
  today: Date;
}): MetaItem[] {
  const { kind, fields } = input;
  const byName = new Map((kind.fields ?? []).map((f) => [f.name ?? "", f]));
  const names = [...new Set([...(kind.summary ?? []), input.due, input.owner].filter((n): n is string => Boolean(n)))];
  const out: MetaItem[] = [];
  for (const name of names) {
    const field = byName.get(name) ?? ({ name } as UiField);
    const value = fields[name];
    if (!present(value) || field.many || field.type === "object" || field.type === "inline" || field.type === "link")
      continue;
    if (name === input.due) {
      const due = dueStatus({ due: value, live: input.live, today: input.today });
      if (due) out.push({ key: name, type: "due", ...due });
    } else if (field.type === "bool") {
      if (value === true || value === "true") out.push({ key: name, type: "flag", label: name.replaceAll("_", " ") });
    } else {
      out.push({ key: name, type: "value", field, value });
    }
  }
  const link = input.link?.name ? firstRef(fields[input.link.name]) : null;
  if (input.link?.name && link) out.push({ key: input.link.name, type: "link", ...link });
  return out;
}
