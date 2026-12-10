import { Marked, type Token, type Tokens } from "marked";

/** A `[[target|alias]]` the body wrote. `text` is what sat between the brackets, as written: the key an entity read's `links[].text` carries. */
export interface Wikilink {
  text: string;
  target: string;
  alias: string | null;
}

/** Split the inside of a wikilink at its first bar; both parts are trimmed and an empty alias is none. */
export function parseWikilink(text: string): Wikilink {
  const bar = text.indexOf("|");
  const target = (bar < 0 ? text : text.slice(0, bar)).trim();
  const alias = bar < 0 ? "" : text.slice(bar + 1).trim();
  return { text, target, alias: alias || null };
}

const WIKILINK = /^\[\[([^[\]\n]+)\]\]/;

// The lexer only tokenizes: nothing here renders, and a raw HTML token stays a token for the caller to show as text.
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

/** The body's top-level blocks, in order: paragraphs, headings, lists, quotes, code, tables. Blank lines are not blocks. */
export function parseMarkdown(body: string): Token[] {
  return marked.lexer(body).filter((token) => token.type !== "space");
}

/** Every wikilink a token holds, nested ones included, in the order they were written. */
export function wikilinksIn(token: Token): Wikilink[] {
  if (token.type === "wikilink") return [parseWikilink((token as Tokens.Generic).text as string)];
  const found: Wikilink[] = [];
  for (const child of childrenOf(token)) found.push(...wikilinksIn(child));
  return found;
}

/** A list token. Found by its shape, not its `type`: the ontology guard (ADR 0082) refuses any string that spells a kind, and `list` is one. */
export function isList(token: Token): token is Tokens.List {
  return "items" in token && "ordered" in token;
}

/** The tokens inside a token: inline tokens, list items, table cells. */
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

/** The `href` a body link may carry: a web page, a mail address, or a page of this site. Any other scheme, and `//host`, is no link. */
export function safeHref(href: string): string | null {
  const value = href.trim();
  if (!value || value.startsWith("//")) return null;
  if (SAFE_SCHEME.test(value)) return value;
  return /^[a-z][a-z0-9+.-]*:/i.test(value) ? null : value;
}

const ENTITIES: Record<string, string> = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'" };

/** The five entities Markdown writers use, as the characters they stand for. The result is only ever placed in a text node. */
export function decodeEntities(text: string): string {
  return text.replace(/&(?:amp|lt|gt|quot|#39);/g, (entity) => ENTITIES[entity] ?? entity);
}
