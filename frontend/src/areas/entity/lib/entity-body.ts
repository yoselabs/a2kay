import type { Token } from "marked";
import type { LinkRow, UiKind } from "@/gen/types.gen";
import { humanise, orderedFields } from "@/lib/entity-fields";
import { kindOf, refsOf } from "@/lib/entity-links";
import { parseMarkdown, type Wikilink, wikilinksIn } from "@/lib/markdown";

/** What a body's `[[...]]` stands for: the entity it names (`ref` null: the link waits for its target), how to call it, and why it is here. */
interface Mention {
  ref: string | null;
  title: string;
  /** The field that also holds the entity ("part of"), else "mentioned". */
  label: string;
  withheld: boolean;
}

export interface MarginRow extends Mention {
  /** The ref, or the text as written when there is none: one row per distinct key in a block. */
  key: string;
  kind: string | null;
}

/** A top-level block of the body and the entities it mentions, each once. */
export interface BodyBlock {
  key: string;
  token: Token;
  margin: MarginRow[];
}

export type MentionResolver = (link: Wikilink) => Mention | null;

const MENTIONED = "mentioned";

/**
 * How a body's wikilinks are told apart (design section 2, "Body and margin"). A link is the entity read's outgoing `links[]`
 * row whose `text` is what was written between the brackets; a row with no `ref` is a link that waits for its target. The
 * entity read leaves out a link a field already holds and caps the list, so a link with no row is looked up among the link
 * fields by the ref it wrote; with no row and no field it is no mention at all (nothing is claimed about it).
 */
export function mentionResolver(
  kind: UiKind | undefined,
  values: Record<string, unknown>,
  links: LinkRow[],
): MentionResolver {
  const held = new Map<string, { title: string | null; field: string }>();
  for (const field of orderedFields(kind)) {
    if (field.type !== "link") continue;
    for (const like of refsOf(values[field.name as string])) {
      if (!held.has(like.ref)) held.set(like.ref, { title: like.title ?? null, field: humanise(field.name as string) });
    }
  }
  const out = links.filter((link) => link.dir !== "in");
  return (link) => {
    const found = out.find((candidate) => candidate.text === link.text) ?? out.find((c) => c.text === link.target);
    const written = link.alias ?? link.target;
    if (found) {
      const ref = found.ref ?? null;
      const field = ref ? held.get(ref) : undefined;
      return {
        ref,
        title: found.title ?? field?.title ?? written,
        label: field?.field ?? MENTIONED,
        withheld: Boolean(found.sensitivity) && !found.title,
      };
    }
    const field = held.get(link.target);
    return field ? { ref: link.target, title: field.title ?? written, label: field.field, withheld: false } : null;
  };
}

/** The body's top-level blocks, each with the margin rows of the entities it mentions (one per distinct entity, in the order written). */
export function bodyBlocks(body: string, resolve: MentionResolver): BodyBlock[] {
  let offset = 0;
  return parseMarkdown(body).map((token) => {
    const key = `${token.type}:${offset}`;
    offset += token.raw.length;
    const margin = new Map<string, MarginRow>();
    for (const link of wikilinksIn(token)) {
      const mention = resolve(link);
      if (!mention) continue;
      const id = mention.ref ?? `text:${link.text}`;
      if (!margin.has(id)) margin.set(id, { ...mention, key: id, kind: mention.ref ? kindOf(mention.ref) : null });
    }
    return { key, token, margin: [...margin.values()] };
  });
}
