import { useParams } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useEntityRead } from "@/gen/api/entity/entity";
import { useOntologyUi } from "@/gen/api/ontology/ontology";
import type { EntityRead, RefTitle, UiKind } from "@/gen/types";
import { ApiError } from "@/shared/api/mutator";
import { ApiErrorView } from "@/shared/components/api-error";
import { Crumbs as Trail } from "@/shared/components/crumbs";
import { Anchor, Link } from "@/shared/components/link";
import { LoadingLines } from "@/shared/components/loading-lines";
import { KindPill, Stamp } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { Tile } from "@/shared/components/tile";
import { EntityBody } from "./components/entity-body";
import { Contains } from "./components/entity-contains";
import { EntityFooter, EntityHeader, Lede } from "./components/entity-header";
import { LinkedFrom, LinksOut } from "./components/entity-links";
import { outGroups } from "./lib/entity-links";

/** `kind / ancestors, root first / this one`: the kind is a link to its list, each ancestor to its page. */
function Crumbs({ kind, ancestors, current }: { kind: string; ancestors: RefTitle[]; current: string }) {
  return (
    <Trail
      trail={[
        {
          key: "kind",
          label: kind,
          link: (
            <Link to="/k/$kind" params={{ kind }} className="no-underline hover:underline">
              {kind}
            </Link>
          ),
        },
        ...ancestors.map((ancestor) => ({
          key: ancestor.ref,
          label: ancestor.title ?? ancestor.ref,
          link: (
            <Anchor href={`/ui/e/${ancestor.ref}`} className="no-underline hover:underline">
              {ancestor.title ?? ancestor.ref}
            </Anchor>
          ),
        })),
        { key: "current", label: current },
      ]}
    />
  );
}

/** A tile that stands where the header would: the entity as far as the address says it (kind, ref), and a line of why not more. */
function Stand({ kind, id, title = id, children }: { kind: string; id: string; title?: string; children: ReactNode }) {
  return (
    <>
      <Crumbs kind={kind} ancestors={[]} current={id} />
      <Tile
        className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_23.75rem] gap-7 px-6.5 py-6"
        data-slot="entity-stand"
      >
        <div>
          <div className="mb-3.5 flex items-center gap-3">
            <Stamp kind={kind} size="lg" />
            <div className="flex flex-wrap items-center gap-2">
              <KindPill kind={kind} />
              <span className="font-mono text-muted-foreground text-xs">{`${kind}/${id}`}</span>
            </div>
          </div>
          <h1 className="mb-3 text-balance font-bold font-serif text-display leading-[1.08] tracking-tight">{title}</h1>
          {children}
        </div>
      </Tile>
    </>
  );
}

function Loaded({ entity, kinds, now }: { entity: EntityRead; kinds: UiKind[]; now: Date }) {
  const name = entity.ref.split("/")[0] ?? "";
  const kind = kinds.find((candidate) => candidate.name === name);
  const id = entity.ref.slice(name.length + 1);
  return (
    <>
      <Crumbs kind={name} ancestors={entity.ancestors ?? []} current={entity.title ?? id} />
      <EntityHeader entity={entity} kind={kind} now={now} />
      <EntityBody entity={entity} kind={kind} now={now} />
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_25rem] items-start gap-5.5">
        <LinksOut groups={outGroups(kind, entity.fields ?? {}, entity.links ?? [])} cut={entity.links_cut ?? 0} />
        <LinkedFrom entity={entity} kind={kind} kinds={kinds} />
      </div>
      {kind?.shape === "container" ? <Contains entity={entity} kinds={kinds} now={now} /> : null}
      <EntityFooter entity={entity} />
    </>
  );
}

/** `/ui/e/<kind>/<id>`: one entity as a reader wants it (design section 2). The entity read feeds the header, panel, body and out links; the "Linked from" groups and "Contains" read for themselves. */
export function EntityPage() {
  const { kind = "", id = "" } = useParams({ strict: false });
  const entity = useEntityRead({ ref: `${kind}/${id}`, full: true });
  const ontology = useOntologyUi();
  const failed = !entity.data && entity.isError ? entity : !ontology.data && ontology.isError ? ontology : null;
  const error = failed?.error;
  const code = error instanceof ApiError ? error.code : null;

  if (code === "private_withheld") {
    return (
      <Stand kind={kind} id={id}>
        <Lede>
          <Status shape="idle" label="private" /> Private entity, withheld. The UI reads at normal visibility.
        </Lede>
      </Stand>
    );
  }
  if (code === "not_found") {
    return (
      <Stand kind={kind} id={id} title="Not found">
        <Lede>{`No entity ${kind}/${id} exists.`}</Lede>
        <p>
          Use the search box above, or go to <Anchor href="/ui/">Overview</Anchor>.
        </p>
      </Stand>
    );
  }
  if (failed) {
    return (
      <ApiErrorView
        error={error}
        onRetry={() => {
          void failed.refetch();
        }}
        as="h1"
        title="This entity could not load"
      />
    );
  }
  if (!entity.data || !ontology.data) {
    return (
      <Stand kind={kind} id={id}>
        <LoadingLines lines={4} />
      </Stand>
    );
  }
  return <Loaded entity={entity.data} kinds={ontology.data.kinds ?? []} now={new Date()} />;
}
