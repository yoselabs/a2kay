import type { LinkRow, UiKind } from "@/gen/types";
import { humanise, orderedFields, uiHints } from "./entity-fields";

/** One entity a group points to. `withheld`: the server named it but kept its title (private): drawn as a word, not a link. */
export interface RefRow {
  ref: string;
  title: string | null;
  withheld: boolean;
  /** A small word on the right: the target's kind, when the group holds more than one. */
  note: string;
}

/** A heading, what it is about, and the entities under it. */
export interface LinkGroup {
  key: string;
  heading: string;
  sub: string;
  rows: RefRow[];
}

/** The edge name the body's `[[...]]` links carry. */
export const MENTION = "mention";

/** The kind a ref names: the part before the first slash. */
export const kindOf = (ref: string): string => ref.split("/")[0] ?? ref;

interface RefLike {
  ref: string;
  title?: string | null;
  sensitivity?: string | null;
}

/** A field value as a ref: a bare ref string, or a `{ref, title}` object; anything else is none. */
export function asRef(value: unknown): RefLike | null {
  if (typeof value === "string" && value) return { ref: value };
  if (typeof value === "object" && value !== null && typeof (value as RefLike).ref === "string")
    return value as RefLike;
  return null;
}

const row = (like: RefLike, note: string): RefRow => ({
  ref: like.ref,
  title: like.title ?? null,
  withheld: Boolean(like.sensitivity) && !like.title,
  note,
});

/** The refs a link field holds, in order. */
export function refsOf(value: unknown): RefLike[] {
  return (Array.isArray(value) ? value : [value]).map(asRef).filter((like): like is RefLike => like !== null);
}

/**
 * The groups under "Links": one per link field with a value (in the panel's field order; `ui.hide` is respected; heading is the
 * field, sub the kinds it may point to), then one per other outgoing edge the entity read carries, then the body's mentions.
 * A mention that does not resolve (no ref) has no row here: the body's margin says it waits.
 */
export function outGroups(kind: UiKind | undefined, values: Record<string, unknown>, links: LinkRow[]): LinkGroup[] {
  const hidden = uiHints(kind).hide;
  const groups: LinkGroup[] = [];
  for (const field of orderedFields(kind)) {
    const name = field.name as string;
    if (field.type !== "link" || hidden.includes(name)) continue;
    const refs = refsOf(values[name]);
    if (!refs.length) continue;
    const targets = field.link_to ?? [];
    groups.push({
      key: name,
      heading: humanise(name),
      sub: targets.join(", "),
      rows: refs.map((like) => row(like, targets.length === 1 ? "" : kindOf(like.ref))),
    });
  }
  const byEdge = new Map<string, RefRow[]>();
  for (const link of links) {
    if (link.dir === "in" || !link.ref || groups.some((group) => group.key === link.edge)) continue;
    const rows = byEdge.get(link.edge) ?? [];
    if (!rows.some((existing) => existing.ref === link.ref)) rows.push(row({ ...link, ref: link.ref }, ""));
    byEdge.set(link.edge, rows);
  }
  const mentions = byEdge.get(MENTION) ?? [];
  byEdge.delete(MENTION);
  for (const [edge, rows] of byEdge) groups.push({ key: edge, heading: humanise(edge), sub: "", rows });
  if (mentions.length) groups.push({ key: MENTION, heading: "mentions", sub: "from the body", rows: mentions });
  return groups;
}

/**
 * The panels under "Linked from": one per `incoming` entry of the kind (the kind that links in, and its field); `ui.order` names a
 * field to pull to the front. An inline kind (an item held inside another entity) is no `type` a find may take, so it has no panel.
 */
export function incomingGroups(
  kind: UiKind | undefined,
  kinds: UiKind[] = [],
): { key: string; from: string; field: string }[] {
  const inline = new Set(kinds.filter((k) => k.storage === "inline").map((k) => k.name));
  const order = uiHints(kind).order;
  const seen = new Set<string>();
  const all = (kind?.incoming ?? []).flatMap((entry) => {
    const key = `${entry.kind}.${entry.field}`;
    if (!entry.kind || !entry.field || inline.has(entry.kind) || seen.has(key)) return [];
    seen.add(key);
    return [{ key, from: entry.kind, field: entry.field }];
  });
  const rank = (field: string) => {
    const at = order.indexOf(field);
    return at < 0 ? order.length : at;
  };
  return all
    .map((entry, at) => ({ entry, at }))
    .sort((a, b) => rank(a.entry.field) - rank(b.entry.field) || a.at - b.at)
    .map(({ entry }) => entry);
}
