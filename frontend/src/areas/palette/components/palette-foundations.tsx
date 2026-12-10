import { useLayoutEffect, useRef, useState } from "react";
import { KindPill, Stamp, StampFace } from "@/shared/components/stamp";
import { STATUS_PRESETS, Status } from "@/shared/components/status";
import { statusShape } from "@/shared/lib/status";
import { useTheme } from "@/shared/lib/theme";
import { Cap, Tile } from "@/shared/ui/surface";
import { Example, Section } from "./section";

const TOKENS = [
  { name: "bg", swatch: "bg-bg", text: "text-ink" },
  { name: "tile", swatch: "bg-tile", text: "text-ink" },
  { name: "well", swatch: "bg-well", text: "text-ink" },
  { name: "sheet", swatch: "bg-sheet", text: "text-ink" },
  { name: "ink", swatch: "bg-ink", text: "text-bg" },
  { name: "soft", swatch: "bg-soft", text: "text-bg" },
  { name: "muted-foreground", swatch: "bg-muted-foreground", text: "text-bg" },
  { name: "line", swatch: "bg-line", text: "text-ink" },
  { name: "acc", swatch: "bg-acc", text: "text-on-acc" },
  { name: "navy", swatch: "bg-navy", text: "text-on-navy" },
  { name: "navy-ink", swatch: "bg-navy-ink", text: "text-bg" },
  { name: "ok", swatch: "bg-ok", text: "text-bg" },
  { name: "warn", swatch: "bg-warn", text: "text-bg" },
  { name: "bad", swatch: "bg-bad", text: "text-bg" },
  { name: "idle", swatch: "bg-idle", text: "text-bg" },
];

/** The colour the browser resolved for a swatch, read after paint so it follows the theme scope the swatch sits in. */
function useResolvedColour(): [React.RefObject<HTMLDivElement | null>, string] {
  const ref = useRef<HTMLDivElement>(null);
  const theme = useTheme((s) => s.theme);
  const [value, setValue] = useState("");
  // biome-ignore lint/correctness/useExhaustiveDependencies: the theme is the trigger; the value is read from the DOM.
  useLayoutEffect(() => {
    if (ref.current) setValue(getComputedStyle(ref.current).backgroundColor);
  }, [theme]);
  return [ref, value];
}

function Swatch({ name, swatch, text }: (typeof TOKENS)[number]) {
  const [ref, value] = useResolvedColour();
  return (
    <li className="swatch">
      <div ref={ref} className={`flex h-14 items-end p-2 text-xs font-bold ${swatch} ${text}`}>
        Aa
      </div>
      <div className="px-2.5 py-2">
        <p className="font-mono text-xs">{name}</p>
        <p className="truncate font-mono text-[11px] leading-4 text-muted-foreground tabular-nums">{value || " "}</p>
      </div>
    </li>
  );
}

function Tokens() {
  return (
    <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
      {TOKENS.map((t) => (
        <Swatch key={t.name} {...t} />
      ))}
    </ul>
  );
}

export function Colour() {
  return (
    <Section
      id="colour"
      index="01"
      title="Colour"
      note="Harbor: mist surfaces, bronze amber for what acts, navy for structure. Semantic tokens, never raw values; each panel below is pinned to its own theme."
    >
      <div className="space-y-8">
        <Example label="Current theme">
          <Tokens />
        </Example>
        <Example label="Light, side by side">
          <div className="light rounded-[22px] bg-bg p-4 text-ink">
            <Tokens />
          </div>
        </Example>
        <Example label="Dark, side by side">
          <div className="dark rounded-[22px] bg-bg p-4 text-ink">
            <Tokens />
          </div>
        </Example>
      </div>
    </Section>
  );
}

const BUCKETS = [0, 1, 2, 3, 4, 5, 6, 7];
const SAMPLE_KINDS = ["kind-a", "kind-b", "kind-c", "kind-d", "kind-e", "kind-f", "kind-g", "kind-h"];

export function KindAccent() {
  return (
    <Section
      id="kind"
      index="02"
      title="Kind accent"
      note="A kind's id hashes to one of eight hues (mod 8). The stamp carries two letters; the name is always printed beside it."
    >
      <div className="space-y-8">
        <Example label="The eight buckets" className="flex flex-wrap gap-3">
          {BUCKETS.map((n) => (
            <span key={n} className={`k${n} flex items-center gap-2 text-xs text-soft`}>
              <StampFace>{`k${n}`}</StampFace>
            </span>
          ))}
        </Example>
        <Example label="A kind in use" className="flex flex-wrap items-center gap-x-8 gap-y-3">
          {SAMPLE_KINDS.slice(0, 4).map((k) => (
            <span key={k} className="flex items-center gap-3">
              <Stamp kind={k} />
              <KindPill kind={k} />
              <span className="id">{k}/0042</span>
            </span>
          ))}
        </Example>
        <Example label="Sizes" className="flex items-center gap-4">
          <Stamp kind="kind-a" size="lg" />
          <Stamp kind="kind-a" />
          <Stamp kind="kind-a" size="sm" />
        </Example>
      </div>
    </Section>
  );
}

/** The palette's fixed day, so the demo and its scenarios read the same on any date. */
export const DEMO_NOW = new Date(2026, 11, 10, 9, 0);

const DEMO_CLASSES = { "class-x": ["open", "active"], "class-y": ["done"] };
const DEMO_RULE = [
  { label: "Harbor migration, due in 5 days", value: "open", due: "2026-12-15" },
  { label: "Harbor migration, due tomorrow", value: "active", due: "2026-12-11" },
  { label: "Harbor migration, 3 days late", value: "open", due: "2026-12-07" },
  { label: "Harbor migration, finished", value: "done", due: "2026-12-07" },
];

export function StatusSection() {
  return (
    <Section
      id="status"
      index="03"
      title="Status"
      note="A shape and a free label. The shape tells the state apart (a dot, a half, a diamond, a ring); the label stays in ink, so colour is never the only signal."
    >
      <div className="grid gap-5 sm:grid-cols-2">
        <Tile>
          <Cap>Presets</Cap>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
            {STATUS_PRESETS.map((p) => (
              <Status key={p.label} {...p} />
            ))}
          </div>
        </Tile>
        <Tile>
          <Cap>The shape from the ontology's classes and the due date</Cap>
          <ul className="space-y-2">
            {DEMO_RULE.map((row) => (
              <li key={row.label}>
                <Status
                  label={row.label}
                  shape={statusShape({
                    value: row.value,
                    classes: DEMO_CLASSES,
                    waiting: "class-x",
                    due: row.due,
                    today: DEMO_NOW,
                  })}
                />
              </li>
            ))}
          </ul>
          <p className="mt-3 text-[13px] text-muted-foreground">
            Ring: not waiting. Dot: waiting. Half: waiting, due within two days. Diamond: waiting, past due.
          </p>
        </Tile>
      </div>
    </Section>
  );
}

const DEPTHS = [
  { name: "clay", note: "tile" },
  { name: "clay-s", note: "card" },
  { name: "clay-ink", note: "primary, count" },
  { name: "float", note: "nav, tooltip" },
  { name: "press", note: "well, input" },
  { name: "press-s", note: "tag" },
  { name: "paper", note: "reading sheet" },
];
const DEPTH_CLASS: Record<string, string> = {
  clay: "shadow-[var(--clay)]",
  "clay-s": "shadow-[var(--clay-s)]",
  "clay-ink": "shadow-[var(--clay-ink)] bg-navy text-on-navy",
  float: "shadow-[var(--float)]",
  press: "shadow-[var(--press)] bg-well",
  "press-s": "shadow-[var(--press-s)] bg-well",
  paper: "shadow-[var(--paper)] bg-sheet",
};

export function Depth() {
  return (
    <Section
      id="depth"
      index="04"
      title="Depth"
      note="Raised things have a lit top edge and a darker foot; sunk things are pressed in. Only the nav and tooltips float. The reading sheet is flat."
    >
      <ul className="grid grid-cols-2 gap-5 sm:grid-cols-4">
        {DEPTHS.map((d) => (
          <li key={d.name}>
            <div className={`depth ${DEPTH_CLASS[d.name]}`}>{d.name}</div>
            <p className="mt-2 text-xs text-muted-foreground">{d.note}</p>
          </li>
        ))}
      </ul>
    </Section>
  );
}

const SCALE = [
  {
    cls: "font-serif text-[42px] leading-[1.08] font-bold tracking-[-0.02em]",
    label: "title",
    size: "serif 42/1.08 700",
    sample: "Quarterly planning call",
  },
  { cls: "font-serif text-[26px] leading-tight font-bold tracking-[-0.01em]", label: "section", size: "serif 26 700" },
  { cls: "font-serif text-2xl leading-tight font-bold tracking-[-0.01em]", label: "sheet h2", size: "serif 24 700" },
  { cls: "font-serif text-[17px] leading-[1.72]", label: "reading", size: "serif 17/1.72 400" },
  { cls: "text-[15px] leading-[1.55]", label: "ui", size: "sans 15/1.55 400" },
  { cls: "text-sm font-semibold", label: "ui strong", size: "sans 14 600" },
  { cls: "text-[13px] text-muted-foreground", label: "meta", size: "sans 13 400" },
  {
    cls: "text-[11.5px] leading-4 font-bold tracking-[0.08em] uppercase text-muted-foreground",
    label: "caption",
    size: "sans 11.5 700 caps",
    sample: "Links",
  },
];

export function TypeScale() {
  return (
    <Section
      id="type"
      index="05"
      title="Type scale"
      note="Reading and titles in a serif; chrome in the system sans; ids in the system mono. Figures are tabular."
    >
      <div className="sheet p-0">
        {SCALE.map((s, i) => (
          <div key={s.label} className={`flex items-baseline gap-6 px-6 py-3 ${i ? "border-t border-rule" : ""}`}>
            <span className="w-24 shrink-0 font-mono text-xs text-muted-foreground">{s.label}</span>
            <span className={`${s.cls} grow truncate`}>{s.sample ?? "Quarterly review with Acme"}</span>
            <span className="shrink-0 font-mono text-xs text-muted-foreground">{s.size}</span>
          </div>
        ))}
        <div className="flex items-baseline gap-6 border-t border-rule px-6 py-3">
          <span className="w-24 shrink-0 font-mono text-xs text-muted-foreground">mono</span>
          <span className="id grow">meeting-a/quarterly-planning-call</span>
          <span className="shrink-0 font-mono text-xs text-muted-foreground">ui-monospace 12</span>
        </div>
        <div className="flex items-baseline gap-6 border-t border-rule px-6 py-3">
          <span className="w-24 shrink-0 font-mono text-xs text-muted-foreground">tabular</span>
          <span className="grow tabular-nums">1,111.00 and 8,888.00 line up</span>
          <span className="shrink-0 font-mono text-xs text-muted-foreground">tabular-nums</span>
        </div>
      </div>
    </Section>
  );
}

const STEPS = [
  { name: "6", bar: "w-[6px]" },
  { name: "8", bar: "w-[8px]" },
  { name: "10", bar: "w-[10px]" },
  { name: "14", bar: "w-[14px]" },
  { name: "20", bar: "w-[20px]" },
  { name: "28", bar: "w-[28px]" },
  { name: "64", bar: "w-[64px]" },
];
const RADII = [
  { name: "10", cls: "rounded-[10px]" },
  { name: "12", cls: "rounded-[12px]" },
  { name: "14", cls: "rounded-[14px]" },
  { name: "22", cls: "rounded-[22px]" },
];

export function Spacing() {
  return (
    <Section
      id="spacing"
      index="06"
      title="Spacing"
      note="Gaps of 14 between tiles, 20 to 22 inside them, a 28 page gutter, 36 px table cells. Radii: 10 controls, 12 buttons, 14 cards, 22 tiles."
    >
      <div className="grid gap-5 sm:grid-cols-2">
        <Tile>
          <ul className="space-y-2">
            {STEPS.map((s) => (
              <li key={s.name} className="flex items-center gap-4">
                <span className="w-10 font-mono text-xs text-muted-foreground tabular-nums">{s.name}</span>
                <span className={`h-3 rounded-sm bg-acc ${s.bar}`} />
              </li>
            ))}
          </ul>
        </Tile>
        <Tile className="flex flex-wrap items-end gap-4">
          {RADII.map((r) => (
            <div key={r.name} className="text-center">
              <div className={`size-16 bg-well shadow-[var(--press)] ${r.cls}`} />
              <p className="mt-2 font-mono text-xs text-muted-foreground tabular-nums">{r.name}</p>
            </div>
          ))}
        </Tile>
      </div>
    </Section>
  );
}
