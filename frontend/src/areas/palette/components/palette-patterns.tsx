import { ApiError } from "@/shared/api/mutator";
import { ApiErrorView } from "@/shared/components/api-error";
import { FieldList } from "@/shared/components/field-list";
import { Anchor } from "@/shared/components/link";
import { KindPill, Stamp, StampFace } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { Tag } from "@/shared/components/tag";
import type { Shape } from "@/shared/lib/status";
import { Button } from "@/shared/ui/legacy/button";
import { Skeleton } from "@/shared/ui/legacy/skeleton";
import { Cap, Sheet, Tile } from "@/shared/ui/surface";
import { Section } from "./section";

export function Loading() {
  return (
    <Section
      id="loading"
      index="14"
      title="Loading"
      note="Pressed-in bars that keep the height of what is coming, so nothing jumps."
    >
      <Tile className="max-w-xl">
        <Cap>Loading</Cap>
        <Skeleton />
      </Tile>
    </Section>
  );
}

export function EmptyState() {
  return (
    <Section id="empty" index="15" title="Empty state" note="Say what is missing and what to do next, in one breath.">
      <Tile className="empty max-w-xl">
        <StampFace size="lg" empty className="mx-auto mb-3.5 grid">
          +
        </StampFace>
        <h4>No backlinks yet</h4>
        <p>No entity links to this one. Backlinks appear when another entity mentions it.</p>
        <Button>Browse entities</Button>
      </Tile>
    </Section>
  );
}

const SPEC = [
  ["Date", "12 Nov 2026"],
  ["Time", "14:00, 52 min"],
  ["Account", "Acme"],
  ["Attendees", "Robin Vale, Mira Solen, Tobin Ashe"],
  ["Words", "1,284"],
  ["Updated", "13 Nov 2026, 09:12"],
];

const LINKS = [
  { kind: "kind-c", title: "Freeze Contoso scope", rel: "decides" },
  { kind: "kind-b", title: "Fabrikam onboarding", rel: "mentions" },
  { kind: "kind-a", title: "Acme", rel: "about" },
];
const BACKLINKS = [
  { kind: "kind-d", title: "Budget review", rel: "follows" },
  { kind: "kind-e", title: "Renewal risk notes", rel: "cites" },
];

const KIND = "kind-d";

function LinkList({ items }: { items: { kind: string; title: string; rel: string }[] }) {
  return (
    <ul className="linklist">
      {items.map((l) => (
        <li key={l.title}>
          <Stamp kind={l.kind} />
          <Anchor href="/ui/palette">{l.title}</Anchor>
          <span className="rel">{l.rel}</span>
        </li>
      ))}
    </ul>
  );
}

export function EntityHeader() {
  return (
    <Section
      id="entity"
      index="16"
      title="Entity header"
      note="Where a thing is introduced: stamp, kind and id, a serif title, a spec well, then the reading sheet beside its links."
    >
      <div className="grid gap-[14px] lg:grid-cols-12">
        <Tile className="head lg:col-span-12">
          <div>
            <div className="top">
              <Stamp kind={KIND} size="lg" />
              <div>
                <KindPill kind={KIND} />
                <div className="id">{KIND}/quarterly-planning-call</div>
              </div>
            </div>
            <h3 className="title">Quarterly planning call</h3>
            <p className="lede">
              Robin Vale walked the group through the Acme renewal and the Fabrikam onboarding slip. Scope for Contoso
              is frozen until the data room opens.
            </p>
            <div className="row">
              <Tag>planning</Tag>
              <Tag>q4</Tag>
              <Status shape="ok" label="on track" />
            </div>
          </div>
          <FieldList items={SPEC.map(([term = "", value = ""]) => ({ key: term, label: term, value }))} />
        </Tile>
        <Sheet className="lg:col-span-8">
          <h4 className="sh font-serif text-2xl leading-tight font-bold">Minutes</h4>
          <p className="meta mt-1">Written by Robin Vale · 62 words · under a minute</p>
          <div className="prose">
            <div className="par">
              <p>
                Robin Vale opened with the Acme renewal. The draft contract is ready, but Acme asked for a twelve-month
                term and for the support tier to be priced separately.
              </p>
              <aside className="gloss">
                <div>
                  <Stamp kind="kind-a" size="sm" />
                  <span>
                    <Anchor href="/ui/palette">Acme</Anchor>
                    <small>mentioned</small>
                  </span>
                </div>
              </aside>
            </div>
            <div className="par">
              <p>
                Fabrikam onboarding has slipped by two weeks. Mira Solen will write to their sponsor on Monday and
                propose two dates.
              </p>
              <aside className="gloss">
                <div>
                  <Stamp kind="kind-b" size="sm" />
                  <span>
                    <Anchor href="/ui/palette">Fabrikam onboarding</Anchor>
                    <small>mentioned</small>
                  </span>
                </div>
              </aside>
            </div>
          </div>
        </Sheet>
        <div className="grid content-start gap-[14px] lg:col-span-4">
          <Tile>
            <Cap count={LINKS.length}>Links</Cap>
            <LinkList items={LINKS} />
          </Tile>
          <Tile>
            <Cap count={BACKLINKS.length}>Backlinks</Cap>
            <LinkList items={BACKLINKS} />
          </Tile>
          <div className="count">
            <b>5</b>
            <span>open tasks across Acme, Fabrikam and Contoso. One is blocked.</span>
          </div>
        </div>
      </div>
    </Section>
  );
}

const COLUMNS: {
  title: string;
  cards: { title: string; who: string; kind: string; status?: { label: string; shape: Shape }; tag?: string }[];
}[] = [
  {
    title: "Open",
    cards: [
      {
        title: "Send Acme renewal draft, both terms",
        who: "Robin Vale",
        kind: "kind-g",
        status: { label: "due soon", shape: "warn" },
      },
      { title: "Write to the Fabrikam sponsor", who: "Mira Solen", kind: "kind-g", tag: "q4" },
    ],
  },
  {
    title: "In progress",
    cards: [
      {
        title: "Read the Contoso data room, first batch",
        who: "Tobin Ashe",
        kind: "kind-g",
        status: { label: "on track", shape: "ok" },
      },
      {
        title: "Re-forecast the first-quarter budget",
        who: "Robin Vale",
        kind: "kind-g",
        status: { label: "blocked", shape: "bad" },
      },
    ],
  },
  {
    title: "Done",
    cards: [
      {
        title: "Circulate the call minutes",
        who: "Mira Solen",
        kind: "kind-g",
        status: { label: "closed", shape: "idle" },
      },
    ],
  },
];

export function BoardColumn() {
  return (
    <Section
      id="board"
      index="17"
      title="Board column"
      note="Pressed-in lanes of small raised cards, a stamp for the kind and a running count."
    >
      <div className="board">
        {COLUMNS.map((c) => (
          <div key={c.title} className="col">
            <h3>
              {c.title} <span>{c.cards.length}</span>
            </h3>
            {c.cards.map((card) => (
              <div key={card.title} className="card">
                <Stamp kind={card.kind} />
                <b>{card.title}</b>
                <div className="who">
                  {card.who}
                  {card.status ? <Status {...card.status} /> : <Tag>{card.tag}</Tag>}
                </div>
              </div>
            ))}
          </div>
        ))}
      </div>
    </Section>
  );
}

export function ErrorViews() {
  return (
    <Section
      id="errors"
      index="18"
      title="Error views"
      note="One tile for a read that failed or was refused. Locked has no retry; not found points back; the rest show the server's message and hint."
    >
      <div className="grid gap-[14px] lg:grid-cols-3">
        <ApiErrorView error={new ApiError(503, "vault_locked", "locked")} />
        <ApiErrorView
          error={new ApiError(404, "not_found", "No entity kind-a/item-1.", "Check the id in the address.")}
        />
        <ApiErrorView
          error={
            new ApiError(500, "internal", "The recent list could not load.", "Retry; the other blocks still work.")
          }
          onRetry={() => {}}
        />
      </div>
    </Section>
  );
}
