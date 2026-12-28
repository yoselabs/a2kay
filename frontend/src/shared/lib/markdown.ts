import { Marked, type Token, type Tokens } from "marked";

export interface Wikilink {
  text: string;
  target: string;
  alias: string | null;
}

export function parseWikilink(text: string): Wikilink {
  const bar = text.indexOf("|");
  const target = (bar < 0 ? text : text.slice(0, bar)).trim();
  const alias = bar < 0 ? "" : text.slice(bar + 1).trim();
  return { text, target, alias: alias || null };
}

const WIKILINK = /^\[\[([^[\]\n]+)\]\]/;

const marked = new Marked({
  extensions: [
    {
      name: "wikilink",
      level: "inline",
      start: (src) => src.indexOf("[["),
      tokenizer(src) {
        const found = WIKILINK.exec(src);
        if (!found?.[1]?.trim()) return undefined;
        return { type: "wikilink", raw: found[0], text: found[1] };
      },
    },
  ],
});

export function parseMarkdown(body: string): Token[] {
  return marked.lexer(body).filter((token) => token.type !== "space");
}

export function wikilinksIn(token: Token): Wikilink[] {
  if (token.type === "wikilink") return [parseWikilink((token as Tokens.Generic).text as string)];
  const found: Wikilink[] = [];
  for (const child of childrenOf(token)) found.push(...wikilinksIn(child));
  return found;
}

export function isList(token: Token): token is Tokens.List {
  return "items" in token && "ordered" in token;
}

function childrenOf(token: Token): Token[] {
  const t = token as Tokens.Generic;
  if (isList(token)) return token.items;
  if (token.type === "table") {
    const table = token as Tokens.Table;
    return [...table.header, ...table.rows.flat()].flatMap((cell) => cell.tokens);
  }
  return t.tokens ?? [];
}

const SAFE_SCHEME = /^(https?|mailto):/i;

export function safeHref(href: string): string | null {
  const value = href.trim();
  if (!value || value.startsWith("//")) return null;
  if (SAFE_SCHEME.test(value)) return value;
  return /^[a-z][a-z0-9+.-]*:/i.test(value) ? null : value;
}

const ENTITIES: Record<string, string> = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'" };

export function decodeEntities(text: string): string {
  return text.replace(/&(?:amp|lt|gt|quot|#39);/g, (entity) => ENTITIES[entity] ?? entity);
}
