import type { Token, Tokens } from "marked";
import type { ReactNode } from "react";
import { decodeEntities, isList, parseMarkdown, parseWikilink, safeHref, type Wikilink } from "@/shared/lib/markdown";

/** How a wikilink is drawn. The page that knows the entity's links supplies it; with none, the link is its name as text. */
export type WikilinkRenderer = (link: Wikilink) => ReactNode;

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
      return <code>{decodeEntities(text(token))}</code>;
    case "link": {
      const href = safeHref((token as Tokens.Link).href);
      return href ? (
        <a href={href} rel="noopener noreferrer">
          {inner}
        </a>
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
      <Cell key={key} data-align={cell.align ?? undefined}>
        <Inline tokens={cell.tokens} wikilink={wikilink} />
      </Cell>
    );
  });
}

function Table({ token, wikilink }: { token: Tokens.Table; wikilink: WikilinkRenderer }) {
  let offset = 0;
  return (
    <table>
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
    <li key={`${item.raw.length}:${item.text}`}>
      <Blocks tokens={item.tokens} wikilink={wikilink} />
    </li>
  ));
  return token.ordered ? <ol start={token.start === "" ? undefined : token.start}>{items}</ol> : <ul>{items}</ul>;
}

/** One block token as an element. Exported so a page can place the blocks itself (a margin beside each paragraph). */
export function MarkdownBlock({ token, wikilink = plain }: { token: Token; wikilink?: WikilinkRenderer }) {
  const children = (token as Tokens.Generic).tokens ?? [];
  if (isList(token)) return <List token={token} wikilink={wikilink} />;
  switch (token.type) {
    case "heading": {
      // The page's own title is the h1 and the sheet's heading the h2: a body heading starts at h3.
      const Tag = `h${Math.min((token as Tokens.Heading).depth + 2, 6)}` as "h3";
      return (
        <Tag>
          <Inline tokens={children} wikilink={wikilink} />
        </Tag>
      );
    }
    case "paragraph":
    case "text":
      return token.type === "paragraph" ? (
        <p>
          <Inline tokens={children} wikilink={wikilink} />
        </p>
      ) : (
        <Inline tokens={children} wikilink={wikilink} />
      );
    case "blockquote":
      return (
        <blockquote>
          <Blocks tokens={children} wikilink={wikilink} />
        </blockquote>
      );
    case "table":
      return <Table token={token as Tokens.Table} wikilink={wikilink} />;
    case "code":
      return (
        <pre>
          <code>{text(token)}</code>
        </pre>
      );
    case "hr":
      return <hr />;
    case "html":
      return <p>{text(token)}</p>;
    case "checkbox":
      return <InlineToken token={token} wikilink={wikilink} />;
    case "space":
    case "def":
      return null;
    default:
      return <p>{decodeEntities(text(token))}</p>;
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
    <div data-slot="markdown" className="md">
      <Blocks tokens={blocks} wikilink={wikilink} />
    </div>
  );
}
