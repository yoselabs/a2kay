// happy-dom lays nothing out, so the rules that keep the page a page (nothing sideways, the focus ring, the weights of the
// headings) are asserted on the classes that carry them, and measured for real in a browser pass (`ab`, 1440x900: scrollWidth,
// computed weights, focus outline). The two rules that live in a stylesheet are read from it.

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { EntityBody } from "@/areas/entity/components/entity-body";
import type { EntityRead } from "@/gen/types";
import { ApiErrorView } from "@/shared/components/api-error";
import { FieldList } from "@/shared/components/field-list";
import { PageTitle, SectionTitle } from "@/shared/components/headings";
import { Anchor } from "@/shared/components/link";
import { Markdown } from "@/shared/components/markdown";

afterEach(cleanup);

const src = (path: string) => join(process.cwd(), "src", path); // vitest runs from frontend/
const classes = (el: Element | null | undefined) => [...(el?.classList ?? [])];

const MD = "## Head\n\n- a\n\n1. b\n\n> quoted\n\n```\nlong code line\n```\n\n| a |\n|---|\n| 1 |\n\n---";

it("a long unbreakable line cannot widen the page: code scrolls in its block and the text column may shrink", () => {
  const { container } = render(<Markdown body={MD} />);
  expect(classes(container.querySelector("pre"))).toEqual(expect.arrayContaining(["overflow-x-auto", "max-w-full"]));
  expect(classes(container.querySelector("table"))).toEqual(expect.arrayContaining(["overflow-x-auto", "max-w-full"]));
  const entity = {
    ref: "kind-a/one",
    title: "One",
    body: "A paragraph.",
    meta: {},
    fields: {},
    links: [],
  } as unknown as EntityRead;
  const page = render(<EntityBody entity={entity} kind={undefined} now={new Date()} />);
  const text = page.container.querySelector("[data-slot=par] > div");
  expect(classes(text)).toEqual(expect.arrayContaining(["min-w-0", "max-w-full", "wrap-break-word"]));
});

it("the body's Markdown is drawn with headings, lists, quotes, code and tables of its own, not the browser's reset", () => {
  const { container } = render(<Markdown body={MD} />);
  expect(classes(container.querySelector("h4"))).toEqual(expect.arrayContaining(["font-bold", "font-serif"]));
  expect(classes(container.querySelector("ul"))).toContain("list-disc");
  expect(classes(container.querySelector("ol"))).toContain("list-decimal");
  expect(classes(container.querySelector("blockquote"))).toContain("border-l-3");
  expect(classes(container.querySelector("pre"))).toContain("bg-muted");
  expect(classes(container.querySelector("code"))).toContain("font-mono");
  expect(classes(container.querySelector("hr"))).toContain("border-t");
  expect(classes(container.querySelector("td"))).toContain("px-3.5");
});

it("the headings are bold as the mockup draws them", () => {
  const { getByRole } = render(
    <>
      <PageTitle>Page</PageTitle>
      <SectionTitle>Section</SectionTitle>
      <ApiErrorView error={new Error("boom")} as="h3" />
    </>,
  );
  for (const level of [1, 2, 3]) expect(classes(getByRole("heading", { level })), `h${level}`).toContain("font-bold");
});

it("every link has the 2 px accent ring", () => {
  const { getByRole } = render(<Anchor href="/ui/">Overview</Anchor>);
  expect(classes(getByRole("link"))).toEqual(
    expect.arrayContaining(["focus-visible:ring-2", "focus-visible:ring-ring", "outline-none"]),
  );
  expect(readFileSync(src("shared/styles/base.css"), "utf8")).not.toMatch(/:focus-visible/);
});

it("the field panel keeps its own height beside a tall header", () => {
  const { getByRole } = render(<FieldList aria-label="Fields" items={[{ key: "a", label: "a", value: "1" }]} />);
  expect(classes(getByRole("term").parentElement)).toEqual(expect.arrayContaining(["self-start", "auto-rows-auto"]));
});

it("the body does not hyphenate, and leaves 80 px under the last block", () => {
  const base = readFileSync(src("shared/styles/base.css"), "utf8");
  expect(base).not.toContain("hyphens");
  expect(base).toMatch(/body\s*{[^}]*padding:\s*0 28px 80px/);
});
