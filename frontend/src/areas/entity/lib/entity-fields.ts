import type { UiField, UiKind } from "@/gen/types";
import { isEmptyValue } from "@/shared/components/field-value";
import { formatDuration, relativeDay } from "@/shared/lib/time";

export interface UiHints {
  order: string[];
  hide: string[];
  together: string[][];
  queue: { status?: string; waiting?: string; due?: string };
}

const strings = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
const text = (value: unknown): string | undefined => (typeof value === "string" && value ? value : undefined);

export function uiHints(kind: UiKind | undefined): UiHints {
  const ui = (kind?.ui ?? {}) as Record<string, unknown>;
  const queue = (ui.queue ?? {}) as Record<string, unknown>;
  const together = Array.isArray(ui.together) ? ui.together.map(strings).filter((group) => group.length > 0) : [];
  return {
    order: strings(ui.order),
    hide: strings(ui.hide),
    together,
    queue: { status: text(queue.status), waiting: text(queue.waiting), due: text(queue.due) },
  };
}

const TITLE = "title";
const SENSITIVITY = "sensitivity";
const LONG_LINKS = 3;

export const humanise = (name: string): string => name.replaceAll("_", " ");

export function orderedFields(kind: UiKind | undefined): UiField[] {
  const declared = (kind?.fields ?? []).filter((field): field is UiField & { name: string } => Boolean(field.name));
  const first = uiHints(kind).order.flatMap((name) => declared.filter((field) => field.name === name));
  return [...new Set([...first, ...declared])];
}

export interface FieldRow {
  key: string;
  label: string;
  fields: UiField[];
  values: unknown[];
  slots: number[];
  lock: boolean;
}

export function fieldRows(kind: UiKind | undefined, values: Record<string, unknown>): FieldRow[] {
  const hints = uiHints(kind);
  const fields = orderedFields(kind);
  const byName = new Map(fields.map((field) => [field.name as string, field]));
  const shown = (name: string): UiField | undefined => {
    const field = byName.get(name);
    if (!field || name === TITLE || hints.hide.includes(name)) return undefined;
    const value = values[name];
    if (isEmptyValue(value)) return undefined;
    if (field.type === "link" && field.many && Array.isArray(value) && value.length > LONG_LINKS) return undefined;
    return field;
  };
  const rows: FieldRow[] = [];
  const taken = new Set<string>();
  for (const field of fields) {
    const name = field.name as string;
    if (taken.has(name)) continue;
    const group = hints.together.find((names) => names.includes(name));
    const members = (group ?? [name]).filter((member) => !taken.has(member));
    for (const member of members) taken.add(member);
    const slots = members.flatMap((member, at) => (shown(member) ? [at] : []));
    const present = slots.map((at) => shown(members[at] as string) as UiField);
    const first = present[0];
    if (!first) continue;
    rows.push({
      key: members.join("+"),
      label: humanise(first.name as string),
      fields: present,
      values: present.map((member) => values[member.name as string]),
      slots,
      lock: first.name === SENSITIVITY,
    });
  }
  return rows;
}

export function statusField(
  kind: UiKind | undefined,
  values: Record<string, unknown>,
): { field: UiField; value: string } | null {
  const queued = uiHints(kind).queue.status;
  const classed = orderedFields(kind).filter((field) => field.classes);
  const candidates = [...classed.filter((field) => field.name === queued), ...classed];
  for (const field of candidates) {
    const value = values[field.name as string];
    if (typeof value === "string" && value) return { field, value };
  }
  return null;
}

function plain(field: UiField, value: unknown, now: Date): string | null {
  if (isEmptyValue(value)) return null;
  if (Array.isArray(value)) {
    const parts = value.map((item) => plain({ ...field, many: false }, item, now)).filter(Boolean);
    return parts.length ? parts.join(", ") : null;
  }
  if (typeof value === "object") {
    const ref = value as { ref?: unknown; title?: unknown };
    return typeof ref.title === "string" && ref.title ? ref.title : typeof ref.ref === "string" ? ref.ref : null;
  }
  if (field.type === "datetime") return relativeDay(value, now) ?? String(value);
  if (field.type === "int" && field.format === "duration" && typeof value === "number") return formatDuration(value);
  if (typeof value === "boolean") return value ? "yes" : "no";
  return String(value);
}

export function summaryLine(kind: UiKind | undefined, values: Record<string, unknown>, now: Date): string {
  const byName = new Map((kind?.fields ?? []).map((field) => [field.name, field]));
  return (kind?.summary ?? [])
    .map((name) => plain(byName.get(name) ?? { name }, values[name], now))
    .filter((part): part is string => Boolean(part))
    .join(" · ");
}

export function statusContext(kind: UiKind | undefined, values: Record<string, unknown>) {
  const { waiting, due } = uiHints(kind).queue;
  const dueValue = due ? values[due] : undefined;
  return { waiting: waiting ?? null, due: typeof dueValue === "string" ? dueValue : null };
}
