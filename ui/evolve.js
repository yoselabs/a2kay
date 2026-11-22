// The vault over time (a2kay-d824): the graph's cast is chosen once, and time only reveals it. Pure functions over the graph
// of `graph.js` and the day of each node (`dates`, uri -> "2026-07-03", from `graph_overview`). No DOM, no kinds.

/**
 * @param {number} n
 * @returns {string}
 */
const pad = (n) => String(n).padStart(2, "0");

/**
 * Every month from the first day any node has to the last, a quiet month included ("2026-03" ... "2026-09").
 *
 * @param {Record<string, string>} dates
 * @returns {string[]}
 */
export function monthsOf(dates) {
  const days = Object.values(dates).sort();
  if (!days.length) return [];
  const last = /** @type {string} */ (days[days.length - 1]).slice(0, 7);
  let [y, m] = /** @type {[number, number]} */ (/** @type {string} */ (days[0]).slice(0, 7).split("-").map(Number));
  const out = [];
  for (;;) {
    const key = `${y}-${pad(m)}`;
    out.push(key);
    if (key >= last) return out;
    m += 1;
    if (m > 12) { m = 1; y += 1; }
  }
}

/**
 * At most `max` of the months, evenly spread, the first and the last always kept: a long history plays in a short time.
 *
 * @param {string[]} months
 * @param {number} max
 * @returns {string[]}
 */
export function thin(months, max = 48) {
  if (months.length <= max) return months;
  const pick = new Set([0, months.length - 1]);
  for (let i = 1; i < max - 1; i += 1) pick.add(Math.round((i * (months.length - 1)) / (max - 1)));
  return months.filter((_, i) => pick.has(i));
}

/** The graph as it stood at the end of `month` ("2026-07"): the nodes dated by then and the lines between them. `null` is
 * today, with everything, a node that has no day included. The nodes are the graph's own, so a node never changes size.
 *
 * @param {import("./types").Graph} g
 * @param {Record<string, string>} dates
 * @param {string | null} month
 * @returns {import("./types").Graph}
 */
export function asOf(g, dates, month) {
  if (month === null) return g;
  const end = `${month}-31`; // a day string sorts like a date, so no month is longer than "-31"
  const here = new Set(g.nodes.filter((n) => { const day = dates[n.uri]; return day && day <= end; }).map((n) => n.uri));
  return { ...g, nodes: g.nodes.filter((n) => here.has(n.uri)), edges: g.edges.filter((e) => here.has(e.from) && here.has(e.to)) };
}

/**
 * "July 2026" for "2026-07"; "Today" for null.
 *
 * @param {string | null} month
 * @returns {string}
 */
export function monthName(month) {
  if (month === null) return "Today";
  const [y, m] = /** @type {[number, number]} */ (month.split("-").map(Number));
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleString("en", { month: "long", year: "numeric", timeZone: "UTC" });
}
