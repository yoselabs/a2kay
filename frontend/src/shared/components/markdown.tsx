import type { Token, Tokens } from "marked";
import type { ReactNode } from "react";
import { decodeEntities, isList, parseMarkdown, parseWikilink, safeHref, type Wikilink } from "@/shared/lib/markdown";
import { cn } from "@/shared/lib/utils";
import { Anchor } from "./link";

/** How a wikilink is drawn. The page that knows the entity's links supplies it; with none, the link is its name as text. */
export type WikilinkRenderer = (link: Wikilink) => ReactNode;

/** The classes each element of a body is drawn with: the one place the Markdown look lives (no stylesheet names these elements). */
const LOOK = {
  p: "mb-[1.05em]",
  heading: "mt-[1.4em] mb-[0.5em] font-bold font-serif leading-tight",
  h3: "text-[22px]",
  h4: "text-[19px]",
  ul: "mb-[1.05em] list-disc pl-[1.4em]",
  ol: "mb-[1.05em] list-decimal pl-[1.4em]",
  li: "[&>p]:m-0",
  quote: "mb-[1.05em] border-border border-l-3 pl-4 text-soft [&>:last-child]:mb-0",
  pre: "mb-[1.05em] max-w-full overflow-x-auto rounded-xl bg-muted px-3.5 py-3 text-[13px] leading-normal shadow-(--press-s)",
  code: "font-mono text-[0.88em]",
  hr: "my-[1.4em] border-0 border-border border-t",
  table: "mb-[1.05em] block max-w-full border-collapse overflow-x-auto font-sans text-sm",
  cell: "border-rule border-b px-3.5 py-1.5 text-left data-[align=center]:text-center data-[align=right]:text-right",
  head: "border-border",
};

const plain: WikilinkRenderer = (link) => link.alias ?? link.target;

/** Tokens with a stable key each: the offset of the token in its source, not its place in the list. */
function keyed(tokens: Token[]): [string, Token][] {
  let offset = 0;
  return tokens.map((token) => {
    const key = `${token.type}:${offset}`;
    offset += token.raw.length;
    return [key, token];
  });
}

const text = (token: Token): string => String((token as Tokens.Generic).text ?? "");

function Inline({ tokens, wikilink }: { tokens: Token[]; wikilink: WikilinkRenderer }) {
  return (
    <>
      {keyed(tokens).map(([key, token]) => (
        <InlineToken key={key} token={token} wikilink={wikilink} />
      ))}
    </>
  );
}

function InlineToken({ token, wikilink }: { token: Token; wikilink: WikilinkRenderer }) {
  const children = (token as Tokens.Generic).tokens;
  const inner = <Inline tokens={children ?? []} wikilink={wikilink} />;
  switch (token.type) {
    case "strong":
      return <strong>{inner}</strong>;
    case "em":
      return <em>{inner}</em>;
    case "del":
      return <del>{inner}</del>;
    case "br":
      return <br />;
    case "codespan":
      return <code className={LOOK.code}>{decodeEntities(text(token))}</code>;
    case "link": {
      const href = safeHref((token as Tokens.Link).href);
      return href ? (
        <Anchor href={href} rel="noopener noreferrer">
          {inner}
        </Anchor>
      ) : (
        inner
      );
    }
    case "wikilink":
      return wikilink(parseWikilink(text(token)));
    case "checkbox":
      return (token as Tokens.Checkbox).checked ? "[x] " : "[ ] ";
    case "html":
      // Raw markup is shown as the characters the author typed, never parsed.
      return text(token);
    default:
      // text, escape, image (its alt text) and anything the lexer adds later: the characters, as a text node.
      return children ? inner : decodeEntities(text(token));
  }
}

function Cells({ cells, tag, wikilink }: { cells: Tokens.TableCell[]; tag: "th" | "td"; wikilink: WikilinkRenderer }) {
  const Cell = tag;
  let offset = 0;
  return cells.map((cell) => {
    const key = `${tag}:${offset}`;
    offset += cell.text.length + 1;
    return (
      <Cell key={key} data-align={cell.align ?? undefined} className={cn(LOOK.cell, tag === "th" && LOOK.head)}>
        <Inline tokens={cell.tokens} wikilink={wikilink} />
      </Cell>
    );
  });
}

function Table({ token, wikilink }: { token: Tokens.Table; wikilink: WikilinkRenderer }) {
  let offset = 0;
  return (
    <table className={LOOK.table}>
      <thead>
        <tr>
          <Cells cells={token.header} tag="th" wikilink={wikilink} />
        </tr>
      </thead>
      <tbody>
        {token.rows.map((row) => {
          const key = `row:${offset}`;
          offset += row.reduce((n, cell) => n + cell.text.length + 1, 1);
          return (
            <tr key={key}>
              <Cells cells={row} tag="td" wikilink={wikilink} />
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function List({ token, wikilink }: { token: Tokens.List; wikilink: WikilinkRenderer }) {
  const items = token.items.map((item) => (
    <li key={`${item.raw.length}:${item.text}`} className={LOOK.li}>
      <Blocks tokens={item.tokens} wikilink={wikilink} />
    </li>
  ));
  return token.ordered ? (
    <ol className={LOOK.ol} start={token.start === "" ? undefined : token.start}>
      {items}
    </ol>
  ) : (
    <ul className={LOOK.ul}>{items}</ul>
  );
}

/** One block token as an element. Exported so a page can place the blocks itself (a margin beside each paragraph). */
export function MarkdownBlock({ token, wikilink = plain }: { token: Token; wikilink?: WikilinkRenderer }) {
  const children = (token as Tokens.Generic).tokens ?? [];
  if (isList(token)) return <List token={token} wikilink={wikilink} />;
  switch (token.type) {
    case "heading": {
      // The page's own title is the h1 and the sheet's heading the h2: a body heading starts at h3.
      const level = Math.min((token as Tokens.Heading).depth + 2, 6);
      const Tag = `h${level}` as "h3";
      return (
        <Tag className={cn(LOOK.heading, level === 3 ? LOOK.h3 : level === 4 ? LOOK.h4 : "text-base")}>
          <Inline tokens={children} wikilink={wikilink} />
        </Tag>
      );
    }
    case "paragraph":
    case "text":
      return token.type === "paragraph" ? (
        <p className={LOOK.p}>
          <Inline tokens={children} wikilink={wikilink} />
        </p>
      ) : (
        <Inline tokens={children} wikilink={wikilink} />
      );
    case "blockquote":
      return (
        <blockquote className={LOOK.quote}>
          <Blocks tokens={children} wikilink={wikilink} />
        </blockquote>
      );
    case "table":
      return <Table token={token as Tokens.Table} wikilink={wikilink} />;
    case "code":
      return (
        // A scrolling code block must take keyboard focus (axe scrollable-region-focusable); a focusable pre needs a role and a name.
        // biome-ignore lint/a11y/useSemanticElements: the text is a pre; a section would drop its whitespace and monospace semantics
        // biome-ignore lint/a11y/noNoninteractiveTabindex: the block scrolls, so keyboard users must be able to focus it
        <pre className={LOOK.pre} role="region" aria-label="Code" tabIndex={0}>
          <code className="font-mono">{text(token)}</code>
        </pre>
      );
    case "hr":
      return <hr className={LOOK.hr} />;
    case "html":
      return <p className={LOOK.p}>{text(token)}</p>;
    case "checkbox":
      return <InlineToken token={token} wikilink={wikilink} />;
    case "space":
    case "def":
      return null;
    default:
      return <p className={LOOK.p}>{decodeEntities(text(token))}</p>;
  }
}

function Blocks({ tokens, wikilink }: { tokens: Token[]; wikilink: WikilinkRenderer }) {
  return (
    <>
      {keyed(tokens).map(([key, token]) => (
        <MarkdownBlock key={key} token={token} wikilink={wikilink} />
      ))}
    </>
  );
}

/** A Markdown body as React elements. Text is text: raw HTML shows as the characters typed, a link keeps only a safe scheme,
 * an image is its alt text. A `[[target|alias]]` goes to `wikilink`, which draws it. */
export function Markdown({ body, wikilink = plain }: { body: string; wikilink?: WikilinkRenderer }) {
  const blocks = parseMarkdown(body);
  if (!blocks.length) return null;
  return (
    <div data-slot="markdown" className="[&>:first-child]:mt-0">
      <Blocks tokens={blocks} wikilink={wikilink} />
    </div>
  );
}
