import type { Token } from "marked";
import type { LinkRow, UiKind } from "@/gen/types";
import { parseMarkdown, type Wikilink, wikilinksIn } from "@/shared/lib/markdown";
import { humanise, orderedFields } from "./entity-fields";
import { kindOf, refsOf } from "./entity-links";

interface Mention {
  ref: string | null;
  title: string;
  label: string;
  withheld: boolean;
}

export interface MarginRow extends Mention {
  key: string;
  kind: string | null;
}

export interface BodyBlock {
  key: string;
  token: Token;
  margin: MarginRow[];
}

export type MentionResolver = (link: Wikilink) => Mention | null;

const MENTIONED = "mentioned";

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
