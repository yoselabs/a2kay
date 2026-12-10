import { useAdminInstanceInfo } from "@/gen/api/admin/admin";
import { useGraphActivity, useGraphRecent } from "@/gen/api/graph/graph";
import { useOntologyUi } from "@/gen/api/ontology/ontology";
import { ApiError } from "@/shared/api/mutator";
import { ApiErrorView } from "@/shared/components/api-error";
import { Block } from "@/shared/components/block";
import { relativeTime } from "@/shared/lib/time";
import { Tile } from "@/shared/ui/surface";
import { KindTiles } from "./components/kind-tile";
import { ProblemBanner, ProblemsSection } from "./components/problems-block";
import { PulseStrip } from "./components/pulse-strip";
import { RecentTable } from "./components/recent-table";
import { kindTiles } from "./lib/tiles";
import "./overview.css";

const RECENT = 10;
const COUNT = new Intl.NumberFormat("en-US");
const plural = (n: number, one: string, many: string) => `${COUNT.format(n)} ${n === 1 ? one : many}`;

/** `<instance> · N entities in K kinds · last write <when>`: the parts the other reads have not delivered yet are left out. */
function TitleLine({ now }: { now: Date }) {
  const info = useAdminInstanceInfo();
  const activity = useGraphActivity();
  const recent = useGraphRecent({ limit: RECENT });
  return (
    <div className="sub">
      <Block query={info} label="Instance" lines={1}>
        {(i) => {
          const kinds = Object.values(activity.data?.kinds ?? {}).filter((n) => n > 0).length;
          const last = recent.data?.items?.[0]?.updated;
          return (
            <p className="st-line">
              <b className="inst">{i.instance}</b> · {plural(i.node_count, "entity", "entities")}
              {activity.data ? ` in ${plural(kinds, "kind", "kinds")}` : ""}
              {last ? ` · last write ${relativeTime(last, now)}` : ""}
            </p>
          );
        }}
      </Block>
    </div>
  );
}

function Browse({ now }: { now: Date }) {
  const ontology = useOntologyUi();
  const activity = useGraphActivity();
  // The tiles need both reads: the kinds (what each is) and the counts (how many).
  const query = {
    data: ontology.data && activity.data ? ([ontology.data, activity.data] as const) : undefined,
    error: ontology.error ?? activity.error,
    isError: ontology.isError || activity.isError,
    isFetching: ontology.isFetching || activity.isFetching,
    refetch: () =>
      Promise.all([ontology.isError ? ontology.refetch() : null, activity.isError ? activity.refetch() : null]),
  };
  return (
    <section aria-label="Browse">
      <h2 className="sec">
        Browse <small>every kind, ordered by its group</small>
      </h2>
      <Block query={query} label="Kinds">
        {([model, counts]) => {
          const { tiles, empty } = kindTiles(model.kinds ?? [], counts.kinds ?? {}, counts.days ?? {});
          return <KindTiles tiles={tiles} empty={empty} now={now} />;
        }}
      </Block>
    </section>
  );
}

function Pulse() {
  const activity = useGraphActivity();
  return (
    <section aria-label="Last year">
      <h2 className="sec">
        Last year <small>one square a day, coloured by the kind written most</small>
      </h2>
      <Block query={activity} label="Activity" lines={4}>
        {(a) => (
          <Tile>
            <PulseStrip days={a.days ?? {}} />
          </Tile>
        )}
      </Block>
    </section>
  );
}

function Recent({ now }: { now: Date }) {
  const recent = useGraphRecent({ limit: RECENT });
  return (
    <section aria-label="Recent">
      <h2 className="sec">
        Recent <small>newest write first</small>
      </h2>
      <Block query={recent} label="Recent" lines={5}>
        {(page) => <RecentTable items={page.items ?? []} now={now} />}
      </Block>
    </section>
  );
}

/** The home page: the shape of the vault, what moved lately, and whether anything is broken. Each block reads for itself. */
export function OverviewPage() {
  const now = new Date();
  const info = useAdminInstanceInfo();
  const reads = [useOntologyUi(), useGraphActivity(), useGraphRecent({ limit: RECENT }), info];
  const locked = reads.find((r) => r.error instanceof ApiError && r.error.code === "vault_locked");
  const empty = info.data?.node_count === 0;
  return (
    <>
      <ProblemBanner />
      <h1 className="pg">Overview</h1>
      <TitleLine now={now} />
      {locked ? (
        <ApiErrorView error={locked.error} />
      ) : empty ? (
        <Tile className="empty">
          <h2>Nothing here yet.</h2>
          <p>Entities appear as agents and jobs write them.</p>
        </Tile>
      ) : (
        <>
          <Browse now={now} />
          <Pulse />
          <div className="two">
            <Recent now={now} />
            <ProblemsSection />
          </div>
        </>
      )}
      {locked || empty ? <ProblemsSection /> : null}
    </>
  );
}
