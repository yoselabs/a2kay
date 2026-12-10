import { Link, useParams } from "@tanstack/react-router";
import { useOntologyUi } from "@/gen/api/ontology/ontology";
import type { UiKind } from "@/gen/types";
import { ApiError } from "@/shared/api/mutator";
import { useFindPages } from "@/shared/api/reads";
import { ApiErrorView } from "@/shared/components/api-error";
import { Block } from "@/shared/components/block";
import { Tile } from "@/shared/ui/surface";
import { EntityTable } from "./components/entity-table";
import "./kind-list.css";

const PAGE = 50;
const COUNT = new Intl.NumberFormat("en-US");
const plural = (n: number, one: string, many: string) => `${COUNT.format(n)} ${n === 1 ? one : many}`;

function Crumbs({ kind }: { kind: string }) {
  return (
    <nav aria-label="Breadcrumb" className="crumbs">
      <ol>
        <li>
          <Link to="/">Overview</Link>
        </li>
        <li aria-current="page">{kind}</li>
      </ol>
    </nav>
  );
}

/** The kind's entities, newest write first (`-when`, the one order `find` documents), a page at a time. */
function Entities({ name, kind }: { name: string; kind: UiKind }) {
  const pages = useFindPages({ type: name, order: "-when", limit: PAGE, fields: kind.summary ?? [] });
  const now = new Date();
  return (
    <Block query={pages} label="Entities" lines={8}>
      {(data) => {
        const rows = data.pages.flatMap((page) => page.items ?? []);
        const total = data.pages[0]?.total ?? rows.length;
        const withheld = data.pages[0]?.withheld ?? 0;
        if (total === 0 && withheld === 0 && rows.length === 0) {
          return (
            <Tile className="empty">
              <h2>Nothing of this kind yet.</h2>
              <p>Rows appear here as agents and jobs write them.</p>
            </Tile>
          );
        }
        return (
          <>
            <div className="sub">
              <p className="st-line" data-slot="list-count">
                {total > rows.length
                  ? `${COUNT.format(rows.length)} of ${plural(total, "entity", "entities")}`
                  : plural(total, "entity", "entities")}
              </p>
              {withheld > 0 ? (
                <p className="st-line">{`${plural(withheld, "private entity", "private entities")} withheld`}</p>
              ) : null}
            </div>
            <EntityTable
              kind={kind}
              rows={rows}
              hasMore={Boolean(pages.hasNextPage)}
              loading={pages.isFetchingNextPage}
              onMore={() => {
                void pages.fetchNextPage();
              }}
              now={now}
            />
          </>
        );
      }}
    </Block>
  );
}

/** `/ui/k/<kind>`: the list of one kind. Its columns come from the ontology; an unknown kind is the typed not-found view. */
export function KindListPage() {
  const { kind = "" } = useParams({ strict: false });
  const ontology = useOntologyUi();
  const known = ontology.data?.kinds?.find((k) => k.name === kind && k.storage !== "inline");
  if (ontology.data && !known) {
    return (
      <ApiErrorView
        error={new ApiError(404, "not_found", `No kind is named "${kind}".`, "The Overview lists every kind.")}
        as="h1"
      />
    );
  }
  return (
    <>
      <Crumbs kind={kind} />
      <h1 className="pg">{kind}</h1>
      <section aria-label="Entities">
        <Block query={ontology} label="Entities" lines={8}>
          {() => (known ? <Entities name={kind} kind={known} /> : null)}
        </Block>
      </section>
    </>
  );
}
