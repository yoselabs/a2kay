import type { HealthResult, ProblemsDigest } from "@/gen/types.gen";
import type { Shape } from "@/shared/lib/status";

/** One line of the Problems block: a status shape and its label, and the value on the right. */
export interface ProblemRow {
  key: string;
  shape: Shape;
  label: string;
  value: string;
  /** The row opens the first findings of the doctor on demand. */
  expand?: "findings";
}

const SERVER_SHAPE: Record<string, Shape> = {
  ok: "ok",
  pending: "warn",
  offline: "warn",
  degraded: "warn",
  conflict: "bad",
  blocked: "bad",
  auth: "bad",
  block: "bad", // a finding's severity words, beside the history states
  info: "idle",
};

/** The shape of a history state, or of a finding's severity word (`block`, `warn`, `info`): unknown words are idle. */
export function severityShape(word: string): Shape {
  return SERVER_SHAPE[word] ?? "idle";
}

const joined = (parts: [number, string][]) =>
  parts
    .filter(([n]) => n > 0)
    .map(([n, name]) => `${n} ${name}`)
    .join(", ");

/** Vault health: the stores on disk, the doctor's findings (counts only, from the digest) and broken links. */
export function vaultRows(health: HealthResult, digest: ProblemsDigest): ProblemRow[] {
  const missing = [
    health.vault_writable ? "" : "vault not writable",
    health.config_readable ? "" : "config unreadable",
    health.graph_db_present ? "" : "graph db missing",
    health.dot_a2kay_present ? "" : "stores missing",
  ].filter(Boolean);
  const rows: ProblemRow[] = [
    {
      key: "stores",
      shape: missing.length ? "bad" : "ok",
      label: "Vault writable, stores present",
      value: missing.length ? missing.join(", ") : "ok",
    },
  ];
  const { findings, broken_refs: broken } = digest;
  if (findings) {
    const shape: Shape = findings.block ? "bad" : findings.warn ? "warn" : findings.info ? "idle" : "ok";
    const total = findings.block + findings.warn + findings.info;
    rows.push({
      key: "findings",
      shape,
      label: "Data-quality findings",
      value:
        joined([
          [findings.block, "block"],
          [findings.warn, "warn"],
          [findings.info, "info"],
        ]) || "none",
      ...(total ? { expand: "findings" as const } : {}),
    });
  }
  if (broken) {
    rows.push({
      key: "broken",
      shape: broken.count ? "bad" : "ok",
      label: "Broken links",
      value: String(broken.count),
    });
  }
  return rows;
}

/** Server: the vault's history (`admin_health.history`): its state, what waits to be pushed, and what needs the owner. */
export function serverRows(health: HealthResult): ProblemRow[] {
  const history = health.history;
  if (!history) return [{ key: "history", shape: "idle", label: "History", value: "not reported" }];
  const state = history.state ?? "unknown";
  const rows: ProblemRow[] = [
    {
      key: "history",
      shape: severityShape(state),
      label: `History: ${state}`,
      value: history.tracked ? `${history.unpushed ?? 0} unpushed` : "not tracked",
    },
  ];
  for (const alert of history.alerts ?? [])
    rows.push({ key: `alert:${alert}`, shape: "bad", label: alert, value: "alert" });
  if (history.conflicted?.length) {
    rows.push({ key: "conflicted", shape: "bad", label: "Conflicted files", value: String(history.conflicted.length) });
  }
  if (history.last_error) rows.push({ key: "error", shape: "warn", label: "Last error", value: history.last_error });
  rows.push(
    !history.remote
      ? { key: "remote", shape: "idle", label: "Remote sync", value: "not configured" }
      : history.push_access === false
        ? { key: "remote", shape: "warn", label: "Remote sync", value: "no push access" }
        : { key: "remote", shape: "ok", label: "Remote sync", value: "pushing" },
  );
  return rows;
}

const BROKEN_RUNS = ["failed", "timed-out", "invalid"];

/** Pipeline: jobs by the state of their last run, the projection queue and the embedding coverage (digest only). */
export function pipelineRows(digest: ProblemsDigest): ProblemRow[] {
  const rows: ProblemRow[] = [];
  const { jobs, pending, embedding } = digest;
  if (jobs) {
    const states = Object.entries(jobs.states ?? {});
    const total = states.reduce((sum, [, n]) => sum + n, 0);
    const broken = states.filter(([name]) => BROKEN_RUNS.includes(name)).reduce((sum, [, n]) => sum + n, 0);
    rows.push({
      key: "jobs",
      shape: broken ? "bad" : "ok",
      label: `Jobs, ${total}`,
      value: broken
        ? `${broken} failed or invalid`
        : joined(states.map(([name, n]) => [n, name.replaceAll("_", " ").replaceAll("-", " ")])) || "none",
    });
  }
  if (pending) {
    rows.push({
      key: "pending",
      shape: pending.count ? "warn" : "ok",
      label: "Projection queue",
      value: pending.count ? `${pending.count} waiting` : "empty",
    });
  }
  if (embedding) {
    const idle = embedding.total === 0;
    rows.push({
      key: "embedding",
      shape: idle ? "idle" : embedding.pending ? "warn" : "ok",
      label: "Embeddings",
      value: idle ? "nothing to index" : `${Math.round(embedding.percent)}% indexed`,
    });
  }
  return rows;
}

/** The rows that need a look: a half or a diamond. */
export const troubled = (rows: ProblemRow[]): ProblemRow[] =>
  rows.filter((r) => r.shape === "warn" || r.shape === "bad");
