import { Search } from "lucide-react";
import { Anchor } from "@/shared/components/link";
import { KindPill, Stamp } from "@/shared/components/stamp";
import { STATUS_PRESETS, Status } from "@/shared/components/status";
import { Tag } from "@/shared/components/tag";
import { Button } from "@/shared/ui/legacy/button";
import { Input } from "@/shared/ui/legacy/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/legacy/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui/legacy/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/shared/ui/legacy/tooltip";
import { Cap, Sheet, Tile } from "@/shared/ui/surface";
import { Example, Section } from "./section";

export function Buttons() {
  return (
    <Section
      id="buttons"
      index="07"
      title="Buttons"
      note="Raised slabs. The primary is bronze amber and there is one per view. Pressed sinks in."
    >
      <div className="space-y-6">
        <Example label="Variants" className="flex flex-wrap items-center gap-3">
          <Button variant="primary">Open entity</Button>
          <Button>Copy link</Button>
          <Button variant="ghost">History</Button>
        </Example>
        <Example label="Sizes" className="flex flex-wrap items-center gap-3">
          <Button size="sm">Small</Button>
          <Button>Default</Button>
          <Button size="icon" aria-label="Search">
            <Search className="size-4" />
          </Button>
        </Example>
        <Example label="Disabled" className="flex flex-wrap items-center gap-3">
          <Button variant="primary" disabled>
            Open entity
          </Button>
          <Button disabled>Copy link</Button>
          <Button variant="ghost" disabled>
            History
          </Button>
        </Example>
      </div>
    </Section>
  );
}

export function Inputs() {
  return (
    <Section
      id="inputs"
      index="08"
      title="Inputs"
      note="Pressed-in wells. Text fields share one height, edge and focus ring."
    >
      <div className="grid max-w-3xl gap-6 sm:grid-cols-2">
        <Example label="Default">
          <Input placeholder="Search the vault" aria-label="Search the vault" />
        </Example>
        <Example label="With value">
          <Input defaultValue="Robin Vale" aria-label="Name" />
        </Example>
        <Example label="Invalid">
          <Input defaultValue="not a date" aria-invalid aria-label="Date" />
        </Example>
        <Example label="Disabled">
          <Input disabled defaultValue="Read only" aria-label="Read only" />
        </Example>
      </div>
    </Section>
  );
}

export function Badges() {
  return (
    <Section
      id="badges"
      index="09"
      title="Badges"
      note="A kind wears its hue, a tag stays neutral, a status carries its shape."
    >
      <div className="space-y-6">
        <Example label="Kind" className="flex flex-wrap items-center gap-3">
          {["kind-a", "kind-b", "kind-c"].map((k) => (
            <KindPill key={k} kind={k} />
          ))}
        </Example>
        <Example label="Tag" className="flex flex-wrap items-center gap-2">
          <Tag>fabrikam</Tag>
          <Tag>renewal</Tag>
          <Tag>q3</Tag>
        </Example>
        <Example label="Status" className="flex flex-wrap items-center gap-5">
          {STATUS_PRESETS.map((p) => (
            <Status key={p.label} {...p} />
          ))}
        </Example>
      </div>
    </Section>
  );
}

export function Cards() {
  return (
    <Section
      id="card"
      index="10"
      title="Card"
      note="A tile is the one container: a lit edge, a darker foot. Inside a well, a card is the small version."
    >
      <div className="grid max-w-3xl gap-6 sm:grid-cols-2">
        <Tile>
          <Cap count={2}>Open</Cap>
          <p className="font-semibold">Renewal with Contoso</p>
          <p className="mt-1 text-sm text-soft">Owned by Robin Vale, due Friday.</p>
          <div className="row mt-4">
            <Button variant="primary" size="sm">
              Open
            </Button>
            <Button variant="ghost" size="sm">
              Later
            </Button>
          </div>
        </Tile>
        <div className="col">
          <div className="card">
            <Stamp kind="kind-a" />
            <b>Confirm seat count</b>
            <div className="who">
              Robin Vale <Status shape="warn" label="due soon" />
            </div>
          </div>
        </div>
      </div>
    </Section>
  );
}

const ROWS: {
  name: string;
  kind: string;
  owner: string;
  links: string;
  words: string;
  arr: string;
  updated: string;
  status: (typeof STATUS_PRESETS)[number];
  selected?: boolean;
}[] = [
  {
    name: "Acme",
    kind: "kind-a",
    owner: "Robin Vale",
    links: "142",
    words: "3,410",
    arr: "1,204.50",
    updated: "13 Nov 2026",
    status: STATUS_PRESETS[0] as (typeof STATUS_PRESETS)[number],
  },
  {
    name: "Fabrikam onboarding",
    kind: "kind-b",
    owner: "Mira Solen",
    links: "87",
    words: "1,926",
    arr: "688.00",
    updated: "12 Nov 2026",
    status: STATUS_PRESETS[1] as (typeof STATUS_PRESETS)[number],
    selected: true,
  },
  {
    name: "Freeze Contoso scope",
    kind: "kind-c",
    owner: "Tobin Ashe",
    links: "9",
    words: "212",
    arr: "312.75",
    updated: "12 Nov 2026",
    status: STATUS_PRESETS[2] as (typeof STATUS_PRESETS)[number],
  },
  {
    name: "Budget review",
    kind: "kind-d",
    owner: "Robin Vale",
    links: "19",
    words: "1,048",
    arr: "96.20",
    updated: "26 Nov 2026",
    status: STATUS_PRESETS[3] as (typeof STATUS_PRESETS)[number],
  },
];

export function Tables() {
  return (
    <Section
      id="table"
      index="11"
      title="Table"
      note="Hairlines, no pills, 37 px rows. Figures are tabular and right-aligned; the kind is a stamp and its name."
    >
      <Sheet className="tb">
        <Cap count={ROWS.length}>Entities linked to Acme</Cap>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Entity</TableHead>
              <TableHead>Kind</TableHead>
              <TableHead>Owner</TableHead>
              <TableHead>Status</TableHead>
              <TableHead numeric>Links</TableHead>
              <TableHead numeric>Words</TableHead>
              <TableHead numeric>ARR (k)</TableHead>
              <TableHead>Updated</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {ROWS.map((r) => (
              <TableRow key={r.name} data-state={r.selected ? "selected" : undefined}>
                <TableCell className="nm">
                  <Anchor href="/ui/palette">{r.name}</Anchor>
                </TableCell>
                <TableCell className="kd">
                  <Stamp kind={r.kind} size="sm" className="mr-2 align-middle" />
                  {r.kind}
                </TableCell>
                <TableCell>{r.owner}</TableCell>
                <TableCell>
                  <Status {...r.status} />
                </TableCell>
                <TableCell numeric>{r.links}</TableCell>
                <TableCell numeric>{r.words}</TableCell>
                <TableCell numeric>{r.arr}</TableCell>
                <TableCell className="dt">{r.updated}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Sheet>
    </Section>
  );
}

export function TabsDemo() {
  return (
    <Section id="tabs" index="12" title="Tabs" note="A segmented control: a pressed-in track with a raised active tab.">
      <Tabs defaultValue="fields" className="max-w-xl">
        <TabsList>
          <TabsTrigger value="fields">Fields</TabsTrigger>
          <TabsTrigger value="body">Body</TabsTrigger>
          <TabsTrigger value="links">Links</TabsTrigger>
        </TabsList>
        <TabsContent value="fields" className="text-soft">
          Owner, status and dates sit here.
        </TabsContent>
        <TabsContent value="body" className="text-soft">
          The prose of the entity.
        </TabsContent>
        <TabsContent value="links" className="text-soft">
          What it points to and what points back.
        </TabsContent>
      </Tabs>
    </Section>
  );
}

export function Tooltips() {
  return (
    <Section
      id="tooltip"
      index="13"
      title="Tooltip"
      note="Short hints on hover or focus. They float; never the only place a fact lives."
    >
      <Tooltip>
        <TooltipTrigger asChild>
          <Button>Hover or focus me</Button>
        </TooltipTrigger>
        <TooltipContent>Updated 2 hours ago by Robin Vale</TooltipContent>
      </Tooltip>
    </Section>
  );
}
