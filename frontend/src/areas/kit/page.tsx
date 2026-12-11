import { PageSub, PageTitle } from "@/shared/components/headings";
import { Anchor } from "@/shared/components/link";
import { Parts } from "./components/parts";
import { Pieces } from "./components/pieces";
import { BodySpecimen } from "./components/specimen-body";
import { Tokens } from "./components/tokens";

const PARTS = [
  ["tokens", "Theme tokens"],
  ["components", "Kit components"],
  ["stamp", "Kind stamp"],
  ["status", "Status"],
  ["custom", "Pages' own pieces"],
  ["fields", "Field list"],
  ["markdown", "Markdown body"],
] as const;

/** The kit page: every token, shadcn component and custom piece the pages are built from, in either theme. Also the page the screenshots are taken of. */
export function KitPage() {
  return (
    <div className="grid gap-12 pb-12">
      <div>
        <PageTitle>Kit</PageTitle>
        <PageSub>The theme, the shadcn components and the pieces on top of them. Change one here first.</PageSub>
        <nav aria-label="Sections" className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
          {PARTS.map(([id, label]) => (
            <Anchor key={id} href={`#${id}`}>
              {label}
            </Anchor>
          ))}
        </nav>
      </div>
      <Tokens />
      <Parts />
      <Pieces />
      <BodySpecimen />
    </div>
  );
}
