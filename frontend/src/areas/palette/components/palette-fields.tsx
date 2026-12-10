import type { UiField } from "@/gen/types";
import { FieldList } from "@/shared/components/field-list";
import { FieldValue } from "@/shared/components/field-value";
import { Anchor } from "@/shared/components/link";
import { Markdown } from "@/shared/components/markdown";
import { Sheet, Tile } from "@/shared/ui/surface";
import { DEMO_NOW } from "./palette-foundations";
import { Example, Section } from "./section";

const DEMO_CLASSES = { "class-x": ["open"], "class-y": ["done"] };

const ROWS: { label: string; field: UiField; value: unknown; context?: { waiting?: string; due?: string } }[] = [
  { label: "Datetime", field: { type: "datetime" }, value: "2026-12-07T14:00:00Z" },
  { label: "Date", field: { type: "datetime" }, value: "2026-12-10" },
  { label: "Later", field: { type: "datetime" }, value: "2026-12-24" },
  { label: "Duration", field: { type: "int", format: "duration" }, value: 3120 },
  { label: "Flag", field: { type: "bool" }, value: true },
  { label: "Count", field: { type: "int" }, value: 1284 },
  { label: "Text", field: { type: "string" }, value: "Robin Vale" },
  {
    label: "Class value",
    field: { type: "string", enum: ["open", "done"], classes: DEMO_CLASSES },
    value: "open",
    context: { waiting: "class-x", due: "2026-12-11" },
  },
  { label: "Tags", field: { type: "string", many: true }, value: ["planning", "q4"] },
  { label: "Link", field: { type: "link", link_to: ["kind-a"] }, value: { ref: "kind-a/item-1", title: "First item" } },
  { label: "Withheld", field: { type: "link" }, value: { ref: "kind-a/item-2", sensitivity: "private" } },
  {
    label: "Links",
    field: { type: "link", many: true },
    value: [
      { ref: "kind-a/item-1", title: "First item" },
      { ref: "kind-b/item-3", title: "Third item" },
    ],
  },
  { label: "Object", field: { type: "object" }, value: { region: "north", weight: 3, nested: { a: [1, 2] } } },
];

export function FieldValues() {
  return (
    <Section
      id="fields"
      index="19"
      title="Field values"
      note="One renderer per field type, chosen from what the ontology says the field is. Days are counted from a fixed demo day (10 Dec 2026), with the written value on hover."
    >
      <Tile className="max-w-2xl">
        <FieldList
          items={ROWS.map((row) => ({
            key: row.label,
            label: row.label,
            value: <FieldValue field={row.field} value={row.value} now={DEMO_NOW} context={row.context} />,
          }))}
        />
      </Tile>
    </Section>
  );
}

const BODY = `The renewal moves to the new schedule. Owner: [[kind-a/robin-vale|Robin Vale]], with [[kind-b/fabrikam-pilot]] as the first wave.

## What changes

- One manifest for every site
- A **late truck** changes one line, not five
- Read the [Acme page](https://example.com/acme) first

> Open question: does the pilot wait for the full manifest?

1. Freeze scope
2. Run the dry run

| Site | Wave |
|:-----|-----:|
| North | 1 |
| South | 2 |

Raw markup stays text: <b>not bold</b> and <script>alert(1)</script>. A [script link](javascript:alert(1)) is only its words, and [run the script](data:text/html;base64,AAAA) too.

\`\`\`
plain code, kept exactly
\`\`\`
`;

export function MarkdownSample() {
  return (
    <Section
      id="markdown"
      index="20"
      title="Markdown body"
      note="The body as text nodes. Raw HTML stays characters, a link keeps only a safe scheme, an image is its alt text. A [[kind/id|name]] goes to the page, here drawn as a link."
    >
      <Example label="On the reading sheet, wikilinks resolved to links">
        <Sheet className="prose max-w-3xl">
          <Markdown
            body={BODY}
            wikilink={(link) => <Anchor href={`/ui/e/${link.target}`}>{link.alias ?? link.target}</Anchor>}
          />
        </Sheet>
      </Example>
    </Section>
  );
}
