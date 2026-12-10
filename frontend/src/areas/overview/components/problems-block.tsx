import { useState } from "react";
import { useAdminHealth, useAdminProblems } from "@/gen/api/admin/admin";
import { useGraphDoctor } from "@/gen/api/graph/graph";
import { Block, both } from "@/shared/components/block";
import { Status } from "@/shared/components/status";
import { Cap, Tile } from "@/shared/ui/surface";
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
          <ul className="finds">
            {found.slice(0, SHOWN).map((f, n) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: the doctor repeats a check and a reason for every file, so no field is a key
              <li key={n} data-slot="finding">
                <Status className="fs" shape={severityShape(f.severity ?? "info")} label={f.severity ?? "info"} />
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
      <button type="button" className="lnk" aria-expanded={open} onClick={() => setOpen(!open)}>
        {row.value}
      </button>
      {open ? <Findings /> : null}
    </>
  );
}

function Rows({ rows }: { rows: ProblemRow[] }) {
  return (
    <dl className="prob">
      {rows.map((row) => (
        <div key={row.key} className="contents">
          <dt className="pk">
            <Status shape={row.shape} label={row.label} />
          </dt>
          <dd className="pv">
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
    <div className="banner" role="status">
      <Status
        shape={trouble.some((r) => r.shape === "bad") ? "bad" : "warn"}
        label={`${trouble.length} ${trouble.length === 1 ? "problem" : "problems"}`}
      />
      <span>The vault, the server or the pipeline reports something that needs a look.</span>
      <a className="go" href="#problems">
        See problems
      </a>
    </div>
  );
}

/** The Problems section: vault health, server and pipeline, each its own tile with its own read (`admin_problems`, `admin_health`). */
export function ProblemsSection() {
  const problems = useAdminProblems();
  const health = useAdminHealth();
  return (
    <section aria-label="Problems">
      <h2 className="sec" id="problems">
        Problems
      </h2>
      <div className="stack">
        <Block query={both(health, problems)} label="Vault health" lines={3}>
          {([h, p]) => (
            <Tile>
              <Cap>Vault health</Cap>
              <Rows rows={vaultRows(h, p)} />
            </Tile>
          )}
        </Block>
        <Block query={health} label="Server" lines={3}>
          {(h) => (
            <Tile>
              <Cap>Server</Cap>
              <Rows rows={serverRows(h)} />
            </Tile>
          )}
        </Block>
        <Block query={problems} label="Pipeline" lines={3}>
          {(p) => (
            <Tile>
              <Cap>Pipeline</Cap>
              <Rows rows={pipelineRows(p)} />
            </Tile>
          )}
        </Block>
      </div>
    </section>
  );
}
