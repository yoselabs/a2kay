import { useState } from "react";
import { useAdminHealth, useAdminProblems } from "@/gen/api/admin/admin";
import { useGraphDoctor } from "@/gen/api/graph/graph";
import { Block, both } from "@/shared/components/block";
import { SectionTitle } from "@/shared/components/headings";
import { Anchor, FOCUS_RING } from "@/shared/components/link";
import { Status } from "@/shared/components/status";
import { Caption, Tile } from "@/shared/components/tile";
import { cn } from "@/shared/lib/utils";
import { Alert } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { type ProblemRow, pipelineRows, serverRows, severityShape, troubled, vaultRows } from "../lib/problems";

const SHOWN = 10;

/** The first findings of the doctor, read only when the owner opens a row (the doctor lints every file: O(vault)). */
function Findings() {
  const doctor = useGraphDoctor();
  return (
    <Block query={doctor} label="Findings" lines={3}>
      {(report) => {
        const found = report.schema_findings ?? [];
        return (
          <ul className="mt-2 grid list-none gap-2 text-left text-[13px]">
            {found.slice(0, SHOWN).map((f, n) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: the doctor repeats a check and a reason for every file, so no field is a key
              <li key={n} data-slot="finding">
                <Status className="mr-2" shape={severityShape(f.severity ?? "info")} label={f.severity ?? "info"} />
                <b>{f.check}</b> {f.reason}
                {f.type ? <span className="text-muted-foreground"> ({f.type})</span> : null}
              </li>
            ))}
            {found.length > SHOWN ? (
              <li className="text-muted-foreground">{`${found.length - SHOWN} more not shown`}</li>
            ) : null}
          </ul>
        );
      }}
    </Block>
  );
}

function Value({ row }: { row: ProblemRow }) {
  const [open, setOpen] = useState(false);
  if (!row.expand) return row.value;
  return (
    <>
      <Button
        variant="link"
        className={cn("h-auto p-0 font-semibold tabular-nums", FOCUS_RING)}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {row.value}
      </Button>
      {open ? <Findings /> : null}
    </>
  );
}

function Rows({ rows }: { rows: ProblemRow[] }) {
  return (
    <dl className="grid grid-cols-[1fr_auto] [&>div:last-child>*]:border-b-0">
      {rows.map((row) => (
        <div key={row.key} className="contents">
          <dt className="border-rule border-b py-2.5 text-sm">
            <Status shape={row.shape} label={row.label} />
          </dt>
          <dd className="border-rule border-b py-2.5 text-right text-sm text-soft tabular-nums">
            <Value row={row} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** One line over the page when the Problems block holds something that needs a look; absent while everything is well (or unread). */
export function ProblemBanner() {
  const problems = useAdminProblems();
  const health = useAdminHealth();
  if (!problems.data || !health.data) return null;
  const trouble = troubled([
    ...vaultRows(health.data, problems.data),
    ...serverRows(health.data),
    ...pipelineRows(problems.data),
  ]);
  if (!trouble.length) return null;
  return (
    <Alert role="status" data-slot="banner" className="mb-4.5 rounded-2xl border-0 px-4.5 py-2.5 shadow-(--clay-s)">
      <div className="col-start-2 flex items-center gap-3">
        <Status
          shape={trouble.some((r) => r.shape === "bad") ? "bad" : "warn"}
          label={`${trouble.length} ${trouble.length === 1 ? "problem" : "problems"}`}
        />
        <span>The vault, the server or the pipeline reports something that needs a look.</span>
        <Anchor className="ml-auto font-semibold" href="#problems">
          See problems
        </Anchor>
      </div>
    </Alert>
  );
}

/** The Problems section: vault health, server and pipeline, each its own tile with its own read (`admin_problems`, `admin_health`). */
export function ProblemsSection() {
  const problems = useAdminProblems();
  const health = useAdminHealth();
  return (
    <section aria-label="Problems">
      <SectionTitle id="problems">Problems</SectionTitle>
      <div className="grid grid-cols-1 gap-4.5">
        <Block query={both(health, problems)} label="Vault health" lines={3}>
          {([h, p]) => (
            <Tile>
              <Caption>Vault health</Caption>
              <Rows rows={vaultRows(h, p)} />
            </Tile>
          )}
        </Block>
        <Block query={health} label="Server" lines={3}>
          {(h) => (
            <Tile>
              <Caption>Server</Caption>
              <Rows rows={serverRows(h)} />
            </Tile>
          )}
        </Block>
        <Block query={problems} label="Pipeline" lines={3}>
          {(p) => (
            <Tile>
              <Caption>Pipeline</Caption>
              <Rows rows={pipelineRows(p)} />
            </Tile>
          )}
        </Block>
      </div>
    </section>
  );
}
