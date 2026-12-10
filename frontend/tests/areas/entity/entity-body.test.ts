import { expect, it } from "vitest";
import { bodyBlocks, mentionResolver } from "@/areas/entity/lib/entity-body";
import type { LinkRow, UiKind } from "@/gen/types.gen";
import { parseWikilink } from "@/shared/lib/markdown";

const kind: UiKind = { name: "kind-a", fields: [{ name: "boss", type: "link" }] };
const row = (text: string, ref: string | null, over: Partial<LinkRow> = {}): LinkRow => ({
  dir: "out",
  edge: "mention",
  text,
  ref,
  ...over,
});
const link = (text: string) => parseWikilink(text);

it("a wikilink is the outgoing row whose text is what was written between the brackets", () => {
  const resolve = mentionResolver(kind, {}, [
    row("kind-b/x|Ex", "kind-b/x", { title: "X" }),
    row("other", "kind-b/o", { dir: "in" }),
  ]);
  expect(resolve(link("kind-b/x|Ex"))).toEqual({ ref: "kind-b/x", title: "X", label: "mentioned", withheld: false });
  expect(resolve(link("other"))).toBeNull();
});

it("a row matches by the target when the text was written with an alias the row does not keep", () => {
  const resolve = mentionResolver(kind, {}, [row("kind-b/x", "kind-b/x", { title: "X" })]);
  expect(resolve(link("kind-b/x|Ex"))?.ref).toBe("kind-b/x");
});

it("a row with no ref is a link that waits for its target, named as written", () => {
  const resolve = mentionResolver(kind, {}, [row("kind-b/ghost", null)]);
  expect(resolve(link("kind-b/ghost"))).toEqual({
    ref: null,
    title: "kind-b/ghost",
    label: "mentioned",
    withheld: false,
  });
  expect(resolve(link("kind-b/ghost|Boo"))?.title).toBe("Boo");
});

it("a link the entity read left out because a field holds it is found there, labelled by the field", () => {
  const resolve = mentionResolver(kind, { boss: { ref: "kind-b/b", title: "Bea" } }, []);
  expect(resolve(link("kind-b/b"))).toEqual({ ref: "kind-b/b", title: "Bea", label: "boss", withheld: false });
  expect(mentionResolver(kind, { boss: "kind-b/b" }, [])(link("kind-b/b"))?.title).toBe("kind-b/b");
});

it("a row for a ref a field also holds takes the field's label", () => {
  const resolve = mentionResolver(kind, { boss: { ref: "kind-b/b", title: "Bea" } }, [row("kind-b/b", "kind-b/b")]);
  expect(resolve(link("kind-b/b"))).toMatchObject({ title: "Bea", label: "boss" });
});

it("a link with no row and no field is nothing at all", () => {
  expect(mentionResolver(kind, {}, [])(link("kind-b/zz"))).toBeNull();
});

it("a private row with no title is withheld", () => {
  const resolve = mentionResolver(kind, {}, [row("kind-b/p", "kind-b/p", { sensitivity: "private" })]);
  expect(resolve(link("kind-b/p"))?.withheld).toBe(true);
});

it("each block lists the entities it mentions once, in the order written, and a block with no link has none", () => {
  const resolve = mentionResolver(kind, {}, [
    row("kind-b/x", "kind-b/x", { title: "X" }),
    row("kind-b/y", "kind-b/y", { title: "Y" }),
    row("gone", null),
  ]);
  const blocks = bodyBlocks(
    "See [[kind-b/y]] and [[kind-b/x]] and [[kind-b/y]].\n\nNo links.\n\n- [[gone]]\n- [[nowhere]]\n",
    resolve,
  );
  expect(blocks.map((b) => b.margin.map((m) => m.key))).toEqual([["kind-b/y", "kind-b/x"], [], ["text:gone"]]);
  expect(blocks[0]?.margin[0]).toMatchObject({ kind: "kind-b", label: "mentioned" });
  expect(blocks[2]?.margin[0]).toMatchObject({ ref: null, kind: null });
  expect(new Set(blocks.map((b) => b.key)).size).toBe(3);
});
