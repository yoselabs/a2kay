// What is wrong with the vault, the pipeline and the server, as plain sentences (ADR 0078): each function reads one reply of
// the owner API (or /healthz) and says what is off in it, an empty list when nothing is. Pure (no DOM, no fetch), so they are
// tested under node; app.js reads the replies and draws the groups.

/** A history state that needs no looking at. */
const HISTORY_FINE = new Set(["ok", "pending", "no_remote", "off", "untracked"]);

/** @typedef {Record<string, any>} Reply a reply of the owner API, read key by key */

/**
 * The counts `graph_validate_vault` summarises, each as "<n> <name>"; a zero is left out.
 *
 * @param {Reply} reply
 * @returns {string[]}
 */
export const validateProblems = (reply) => Object.entries(reply.summary || {}).filter(([, n]) => n > 0).map(([k, n]) => `${n} ${k.replaceAll("_", " ")}`);

/** @typedef {{ severity: string, type: string, reason: string }} Finding */

/**
 * The findings of `graph_doctor` that are more than information, each as "<type>: <reason>".
 *
 * @param {Finding[]} findings
 * @returns {string[]}
 */
export const doctorProblems = (findings) => findings.filter((f) => f.severity !== "info").map((f) => `${f.type}: ${f.reason}`);

/**
 * @param {Finding[]} findings
 * @returns {number}
 */
export const infoCount = (findings) => findings.filter((f) => f.severity === "info").length;

/**
 * `admin_health`: a check that is false, and a vault written in a format the code does not read.
 *
 * @param {Reply} reply
 * @returns {string[]}
 */
export const healthProblems = (reply) => [
  ...["vault_writable", "dot_a2kay_present", "graph_db_present", "config_readable"].filter((k) => reply[k] === false).map((k) => `${k} is false`),
  ...(reply.vault_format !== reply.code_format ? [`vault format ${reply.vault_format} differs from code format ${reply.code_format}`] : []),
];

/**
 * `admin_history_status`: a state that is not fine, and commits not pushed.
 *
 * @param {Reply} reply
 * @returns {string[]}
 */
export const historyProblems = (reply) => [
  ...(HISTORY_FINE.has(reply.history?.state) ? [] : [`history is ${reply.history?.state}`]),
  ...(reply.history?.unpushed > 0 ? [`${reply.history.unpushed} commit(s) not pushed`] : []),
];

/**
 * `graph_pending`: links waiting in the projection queue.
 *
 * @param {Reply} reply
 * @returns {string[]}
 */
export const pendingProblems = (reply) => ((reply.items || []).length ? [`${reply.items.length} link(s) pending in the projection queue`] : []);

/**
 * /healthz: entities waiting to be embedded.
 *
 * @param {Reply} healthz
 * @returns {string[]}
 */
export const embedProblems = (healthz) => {
  const cov = healthz.search?.coverage || {};
  return cov.pending > 0 ? [`${cov.pending} entity(ies) waiting to be embedded`] : [];
};

/**
 * `admin_job_status` of one job: it ran and did not succeed.
 *
 * @param {string | undefined} name
 * @param {Reply} reply
 * @returns {string[]}
 */
export const jobProblems = (name, reply) => (reply.found && reply.status && reply.status !== "success" ? [`job ${name}: ${reply.status}${reply.error ? ` (${reply.error})` : ""}`] : []);

/**
 * /healthz: the server is not ready, or its lock is not ok.
 *
 * @param {Reply} healthz
 * @returns {string[]}
 */
export const serverProblems = (healthz) => [
  ...(healthz.ready ? [] : [`not ready: ${healthz.stage} ${healthz.message || ""}`]),
  ...(healthz.lock?.state && healthz.lock.state !== "ok" ? [`lock is ${healthz.lock.state}`] : []),
];

/**
 * What the home page says is wrong, from the two reads it makes (each `{ value }` or `{ error }`): a read that failed, a server
 * not ready, entities waiting to be embedded.
 *
 * @param {{ value?: Reply, error?: string }} z the /healthz read
 * @param {{ value?: Reply, error?: string }} health the `admin_health` read
 * @returns {string[]}
 */
export function homeTrouble(z, health) {
  const zv = z.value || {};
  const cov = zv.search?.coverage || {};
  return [
    ...(z.error ? [`could not read: ${z.error}`] : zv.ready === false ? [`not ready: ${zv.stage}`] : []),
    ...(health.error ? [`could not read: ${health.error}`] : []),
    ...(cov.pending > 0 ? [`${cov.pending} waiting to be embedded`] : []),
  ];
}
