import type { UiField } from "@/gen/types";
import { FieldList } from "@/shared/components/field-list";
import { FieldValue } from "@/shared/components/field-value";
import { GlossNote, GlossRow } from "@/shared/components/gloss";
import { Anchor } from "@/shared/components/link";
import { PulseCell, QuietCell } from "@/shared/components/pulse-cell";
import { KindPill, Stamp, StampFace } from "@/shared/components/stamp";
import { STATUS_PRESETS, Status } from "@/shared/components/status";
import { Tag } from "@/shared/components/tag";
import { Caption, Sheet, Tile } from "@/shared/components/tile";
import { statusShape } from "@/shared/lib/status";
import { Section, Specimen } from "./section";

/** The kit page's fixed day, so a screenshot and its scenarios read the same on any date. */
const DEMO_NOW = new Date(2026, 11, 10, 9, 0);

const CLASSES = { "class-x": ["open", "active"], "class-y": ["done"] };
const DUE = [
  ["Harbor migration, due in 5 days", "open", "2026-12-15"],
  ["Harbor migration, due tomorrow", "active", "2026-12-11"],
  ["Harbor migration, 3 days late", "open", "2026-12-07"],
  ["Harbor migration, finished", "done", "2026-12-07"],
] as const;
const FIELDS: [string, UiField, unknown, { waiting?: string; due?: string }?][] = [
  ["Datetime", { type: "datetime" }, "2026-12-07T14:00:00Z"],
  ["Date", { type: "datetime" }, "2026-12-10"],
  ["Later", { type: "datetime" }, "2026-12-24"],
  ["Duration", { type: "int", format: "duration" }, 3120],
  ["Flag", { type: "bool" }, true],
  ["Count", { type: "int" }, 1284],
  [
    "Class value",
    { type: "string", enum: ["open", "done"], classes: CLASSES },
    "open",
    { waiting: "class-x", due: "2026-12-11" },
  ],
  ["Tags", { type: "string", many: true }, ["planning", "q4"]],
  ["Link", { type: "link", link_to: ["kind-a"] }, { ref: "kind-a/item-1", title: "First item" }],
  ["Withheld", { type: "link" }, { ref: "kind-a/item-2", sensitivity: "private" }],
];

/** The pieces the pages add to the kit: stamps, statuses, tiles, the field list, links and the pulse and margin cells. */
export function Pieces() {
  return (
    <>
      <Section
        id="stamp"
        title="Kind stamp"
        note="A kind's id hashes to one of eight hues (k0 to k7). Two letters on the stamp; the kind's name is always printed beside it."
      >
        <Specimen label="The eight buckets">
          {[0, 1, 2, 3, 4, 5, 6, 7].map((n) => (
            <StampFace key={n} className={`k${n}`}>{`k${n}`}</StampFace>
          ))}
        </Specimen>
        <Specimen label="A kind in use, three sizes">
          <Stamp kind="kind-a" size="lg" />
          <Stamp kind="kind-a" />
          <KindPill kind="kind-a" />
          <Stamp kind="kind-b" size="sm" />
          <KindPill kind="kind-b" />
          <StampFace empty>--</StampFace>
        </Specimen>
      </Section>
      <Section
        id="status"
        title="Status"
        note="A shape and a free label: dot (waiting), half (due within two days), diamond (past due), ring (not waiting). The label stays ink, so colour is never the only signal."
      >
        <Specimen label="Presets" className="flex flex-wrap gap-6">
          {STATUS_PRESETS.map((p) => (
            <Status key={p.label} {...p} />
          ))}
        </Specimen>
        <Specimen label="From the ontology's classes and the due date" className="grid gap-2">
          {DUE.map(([label, value, due]) => (
            <Status
              key={label}
              label={label}
              shape={statusShape({ value, classes: CLASSES, waiting: "class-x", due, today: DEMO_NOW })}
            />
          ))}
        </Specimen>
      </Section>
      <Section
        id="custom"
        title="Pages' own pieces"
        note="Tile and Sheet, the Field list, Link, Tag, a pulse-strip cell and a margin gloss: small compositions of utilities over the kit."
      >
        <Specimen label="Tile (raised) and Sheet (flat, where reading happens)" className="grid gap-4 sm:grid-cols-2">
          <Tile>
            <Caption count={3}>Caption</Caption>A tile holds a block of a page.
          </Tile>
          <Sheet>A sheet holds the body text.</Sheet>
        </Specimen>
        <Specimen label="Link and Tag">
          <Anchor href="/ui/">A link in text</Anchor>
          <Anchor href="/ui/" tone="quiet">
            A name
          </Anchor>
          <Tag>planning</Tag>
        </Specimen>
        <Specimen label="Pulse-strip cells: busy, busier, quiet" className="grid w-24 grid-cols-3 gap-1">
          <PulseCell kind="kind-a" aria-label="A busy day" />
          <PulseCell kind="kind-a" high aria-label="A busier day" />
          <QuietCell />
        </Specimen>
        <Specimen label="Margin gloss" className="grid max-w-xs gap-2 text-soft text-xs">
          <GlossRow lead={<Stamp kind="kind-a" size="sm" />}>
            <Anchor href="/ui/e/kind-a/robin-vale" tone="quiet" className="font-semibold">
              Robin Vale
            </Anchor>
            <GlossNote>owner</GlossNote>
          </GlossRow>
          <GlossRow lead={<span aria-hidden />}>
            <Status shape="bad" label="Unknown page" />
            <GlossNote>link waits for its target</GlossNote>
          </GlossRow>
        </Specimen>
      </Section>
      <Section
        id="fields"
        title="Field list"
        note="One renderer per field type, chosen by what the ontology says the field is. Days count from the fixed demo day, 10 Dec 2026."
      >
        <Tile className="max-w-2xl">
          <FieldList
            aria-label="Field values"
            items={FIELDS.map(([label, field, value, context]) => ({
              key: label,
              label,
              value: <FieldValue field={field} value={value} now={DEMO_NOW} context={context} />,
            }))}
          />
        </Tile>
      </Section>
    </>
  );
}
