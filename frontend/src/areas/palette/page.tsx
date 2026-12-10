import { useEffect, useState } from "react";
import { Badges, Buttons, Cards, Inputs, Tables, TabsDemo, Tooltips } from "./components/palette-components";
import { FieldValues, MarkdownSample } from "./components/palette-fields";
import { Colour, Depth, KindAccent, Spacing, StatusSection, TypeScale } from "./components/palette-foundations";
import { BoardColumn, EmptyState, EntityHeader, ErrorViews, Loading } from "./components/palette-patterns";
import "./palette.css";

const NAV = [
  ["colour", "Colour"],
  ["kind", "Kind accent"],
  ["status", "Status"],
  ["depth", "Depth"],
  ["type", "Type scale"],
  ["spacing", "Spacing"],
  ["buttons", "Buttons"],
  ["inputs", "Inputs"],
  ["badges", "Badges"],
  ["card", "Card"],
  ["table", "Table"],
  ["tabs", "Tabs"],
  ["tooltip", "Tooltip"],
  ["loading", "Loading"],
  ["empty", "Empty state"],
  ["entity", "Entity header"],
  ["board", "Board column"],
  ["errors", "Error views"],
  ["fields", "Field values"],
  ["markdown", "Markdown body"],
] as const;

/** The section nearest the top of the viewport, so the nav can mark where the reader is. */
function useActiveSection(): string {
  const [active, setActive] = useState<string>(NAV[0][0]);
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        const hit = entries.find((e) => e.isIntersecting);
        if (hit) setActive(hit.target.id);
      },
      { rootMargin: "-20% 0px -70% 0px" },
    );
    for (const [id] of NAV) {
      const el = document.getElementById(id);
      if (el) observer.observe(el);
    }
    return () => observer.disconnect();
  }, []);
  return active;
}

function scrollTo(id: string) {
  const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(id)?.scrollIntoView({ behavior: calm ? "auto" : "smooth" });
}

export function PalettePage() {
  const active = useActiveSection();
  return (
    <div className="flex gap-10 pt-6">
      <nav aria-label="Sections" className="side hidden w-44 shrink-0 lg:block">
        <ul>
          {NAV.map(([id, label]) => (
            <li key={id}>
              <a
                href={`#${id}`}
                aria-current={active === id ? "true" : undefined}
                onClick={(e) => {
                  e.preventDefault();
                  scrollTo(id);
                }}
              >
                {label}
              </a>
            </li>
          ))}
        </ul>
      </nav>
      <div className="min-w-0 grow space-y-16 pb-16">
        <div className="max-w-prose">
          <h1 className="font-serif text-[42px] leading-[1.08] font-bold tracking-[-0.02em]">Palette</h1>
          <p className="mt-3 text-soft">
            Every colour, size and component the pages are built from, live, in either theme. Change it here first.
          </p>
        </div>
        <Colour />
        <KindAccent />
        <StatusSection />
        <Depth />
        <TypeScale />
        <Spacing />
        <Buttons />
        <Inputs />
        <Badges />
        <Cards />
        <Tables />
        <TabsDemo />
        <Tooltips />
        <Loading />
        <EmptyState />
        <EntityHeader />
        <BoardColumn />
        <ErrorViews />
        <FieldValues />
        <MarkdownSample />
      </div>
    </div>
  );
}
