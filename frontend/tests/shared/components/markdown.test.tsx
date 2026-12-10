import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Markdown, MarkdownBlock } from "@/shared/components/markdown";
import { parseMarkdown, parseWikilink, safeHref, wikilinksIn } from "@/shared/lib/markdown";

afterEach(cleanup);
const html = (source: string, wikilink?: Parameters<typeof Markdown>[0]["wikilink"]) =>
  render(<Markdown body={source} wikilink={wikilink} />).container;

it("raw markup in the body is text, never an element", () => {
  const root = html("Hello <b>bold</b> <img src=x onerror=alert(1)>\n\n<script>alert(1)</script>\n\n<div>block</div>");
  expect(root.querySelector("[data-slot=markdown] :is(b, img, script, div)")).toBeNull();
  expect(root.textContent).toContain("<b>bold</b>");
  expect(root.textContent).toContain("<script>alert(1)</script>");
});

it("an entity reads as its character, as text", () => {
  expect(html("Fish &amp; chips &lt;3 &quot;hi&quot; it&#39;s").textContent).toBe(`Fish & chips <3 "hi" it's`);
});

it("headings sit below the page title, whatever depth they were written at", () => {
  const root = html("# One\n\n## Two\n\n###### Six");
  expect([...root.querySelectorAll("h1,h2,h3,h4,h5,h6")].map((h) => h.tagName)).toEqual(["H3", "H4", "H6"]);
});

it("paragraphs, emphasis, code and line breaks map to elements", () => {
  const root = html("a **strong** and *em* and ~~gone~~ and `code`  \nnext line\n\n---\n\n> quoted");
  expect(root.querySelector("strong")?.textContent).toBe("strong");
  expect(root.querySelector("em")?.textContent).toBe("em");
  expect(root.querySelector("del")?.textContent).toBe("gone");
  expect(root.querySelector("code")?.textContent).toBe("code");
  expect(root.querySelector("br")).not.toBeNull();
  expect(root.querySelector("hr")).not.toBeNull();
  expect(root.querySelector("blockquote")?.textContent).toBe("quoted");
});

it("a fenced block keeps its text exactly", () => {
  const root = html("```js\nconst a = <b>1</b>;\n  indented\n```");
  expect(root.querySelector("pre code")?.textContent).toBe("const a = <b>1</b>;\n  indented");
});

it("lists keep their order, their start and their nesting", () => {
  const root = html("3. three\n4. four\n   - inner\n\n- a\n- b");
  const [ordered, bullet] = [...root.querySelectorAll("[data-slot=markdown] > ol, [data-slot=markdown] > ul")];
  expect(ordered?.tagName).toBe("OL");
  expect(ordered?.getAttribute("start")).toBe("3");
  expect(ordered?.querySelector("ul li")?.textContent).toBe("inner");
  expect(bullet?.querySelectorAll("li")).toHaveLength(2);
});

it("a task item shows its state as text and no checkbox", () => {
  const root = html("- [x] done\n- [ ] open");
  expect(root.querySelector("input")).toBeNull();
  expect([...root.querySelectorAll("li")].map((li) => li.textContent)).toEqual(["[x] done", "[ ] open"]);
});

it("a table keeps its header, its alignment and its cells", () => {
  const root = html("| a | b |\n|:--|--:|\n| 1 | 2 |");
  expect([...root.querySelectorAll("th")].map((th) => th.textContent)).toEqual(["a", "b"]);
  expect(root.querySelector("td")?.getAttribute("data-align")).toBe("left");
  expect([...root.querySelectorAll("td")].map((td) => td.textContent)).toEqual(["1", "2"]);
  expect(root.querySelectorAll("td")[1]?.getAttribute("data-align")).toBe("right");
});

it("a link to a web page, a mail address or a page of this site stays a link", () => {
  const root = html("[a](https://example.com/x) [b](mailto:a@example.com) [c](/ui/palette) [d](#top)");
  expect([...root.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual([
    "https://example.com/x",
    "mailto:a@example.com",
    "/ui/palette",
    "#top",
  ]);
  expect(root.querySelector("a")?.getAttribute("rel")).toBe("noopener noreferrer");
});

it("a link to a script, data or any other scheme is only its text", () => {
  const root = html("[x](javascript:alert(1)) [y](data:text/html;base64,AAAA) [z](vbscript:q) [w](JaVaScRiPt:1)");
  expect(root.querySelector("a")).toBeNull();
  expect(root.textContent).toBe("x y z w");
});

it("an image is its alt text: nothing loads from the body", () => {
  const root = html("![a chart](https://example.com/c.png)");
  expect(root.querySelector("img")).toBeNull();
  expect(root.textContent).toBe("a chart");
});

it("safeHref lets through exactly the schemes the body may link to", () => {
  expect(safeHref("https://a.example")).toBe("https://a.example");
  expect(safeHref(" HTTP://a.example")).toBe("HTTP://a.example");
  expect(safeHref("javascript:1")).toBeNull();
  expect(safeHref("//evil.example/x")).toBeNull();
  expect(safeHref("")).toBeNull();
});

it("a wikilink is a token the caller renders; with no caller it is its name as text", () => {
  const root = html("See [[kind-a/item-1|the first item]] and [[kind-b/item-2]].");
  expect(root.querySelector("a")).toBeNull();
  expect(root.textContent).toBe("See the first item and kind-b/item-2.");
});

it("the caller's renderer receives each wikilink, in order, with its target and alias", () => {
  const seen: string[] = [];
  const root = html("[[kind-a/one|One]] then **[[kind-b/two]]**", (link) => {
    seen.push(`${link.target}|${link.alias}`);
    return <a href={`/ui/e/${link.target}`}>{link.alias ?? link.target}</a>;
  });
  expect(seen).toEqual(["kind-a/one|One", "kind-b/two|null"]);
  expect(root.querySelector("strong a")?.getAttribute("href")).toBe("/ui/e/kind-b/two");
});

it("brackets in code, or an unclosed pair, are not wikilinks", () => {
  expect(parseMarkdown("`[[kind-a/one]]` and [[unclosed and [[ ]]").flatMap(wikilinksIn)).toEqual([]);
});

it("wikilinksIn lists the wikilinks of a block, nested ones included, as written", () => {
  const [block] = parseMarkdown("- *[[kind-a/one|One]]*\n- [[kind-b/two]]");
  expect(block && wikilinksIn(block)).toEqual([
    { text: "kind-a/one|One", target: "kind-a/one", alias: "One" },
    { text: "kind-b/two", target: "kind-b/two", alias: null },
  ]);
});

it("a wikilink splits at the first bar and trims its parts", () => {
  expect(parseWikilink(" kind-a/one | A | B ")).toEqual({
    text: " kind-a/one | A | B ",
    target: "kind-a/one",
    alias: "A | B",
  });
  expect(parseWikilink("kind-a/one|")).toEqual({ text: "kind-a/one|", target: "kind-a/one", alias: null });
});

it("blank lines are not blocks; each paragraph, list and heading is one block", () => {
  expect(parseMarkdown("a\n\n\n\nb\n\n- c\n- d\n\n# e").map((t) => t.type)).toEqual([
    "paragraph",
    "paragraph",
    "list",
    "heading",
  ]);
});

it("an empty body draws nothing", () => {
  expect(html("").childElementCount).toBe(0);
  expect(screen.queryByRole("paragraph")).toBeNull();
});

it("a wikilink inside a table cell is found and drawn", () => {
  const body = "| who |\n|---|\n| [[kind-a/one\\|One]] |";
  expect(
    parseMarkdown(body)
      .flatMap(wikilinksIn)
      .map((l) => l.target),
  ).toEqual(["kind-a/one"]);
  expect(html(body, (link) => <a href={link.target}>{link.alias}</a>).querySelector("td a")?.textContent).toBe("One");
});

it("a token the renderer does not know yet is shown as its text, never dropped or parsed", () => {
  const token = { type: "future-thing", raw: "x", text: "a &amp; <b>b</b>" };
  const root = render(<MarkdownBlock token={token} />).container;
  expect(root.textContent).toBe("a & <b>b</b>");
  expect(root.querySelector("b")).toBeNull();
});
