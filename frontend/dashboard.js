// The home dashboard's numbers (a2kay-d824.6): kind tiles, a year of activity as a heatmap, and growth over time, from
// what `graph_activity` returns. Pure (no DOM, no fetch), so it is tested under node. No kind is named here: they are
// whatever the vault has. The wire leaves an empty map out, so every input may be missing.

const DAY = 86400000;
/**
 * @param {number} ms
 * @returns {string}
 */
const iso = (ms) => new Date(ms).toISOString().slice(0, 10);
/**
 * @param {string} date
 * @returns {number}
 */
const utcMs = (date) => Date.parse(`${date}T00:00:00Z`);
/**
 * @param {Record<string, number> | null | undefined} counts
 * @returns {number}
 */
const sum = (counts) => Object.values(counts || {}).reduce((a, b) => a + b, 0);

/**
 * One tile per kind: biggest first, then by name.
 *
 * @param {Record<string, number> | null | undefined} kinds
 * @returns {{ kind: string, count: number }[]}
 */
export function tiles(kinds) {
  return Object.entries(kinds || {})
    .map(([kind, count]) => ({ kind, count }))
    .sort((a, b) => b.count - a.count || a.kind.localeCompare(b.kind));
}

/** The last 53 weeks (Monday first) up to the week of `today`, each day with its count (all kinds), a level 0-4 against the
 * busiest day, and `future` for the days of this week still to come.
 *
 * @param {Record<string, Record<string, number>> | null | undefined} days
 * @param {string} today
 */
export function heat(days, today) {
  const counts = Object.fromEntries(Object.entries(days || {}).map(([date, kinds]) => [date, sum(kinds)]));
  const max = Math.max(0, ...Object.values(counts));
  const monday = utcMs(today) - ((new Date(utcMs(today)).getUTCDay() + 6) % 7) * DAY;
  const weeks = [];
  let total = 0;
  for (let w = 52; w >= 0; w -= 1) {
    weeks.push(Array.from({ length: 7 }, (_, d) => {
      const date = iso(monday - w * 7 * DAY + d * DAY);
      const count = counts[date] || 0;
      total += count;
      return { date, count, level: count === 0 ? 0 : Math.min(4, Math.ceil((count / max) * 4)), future: date > today };
    }));
  }
  return { weeks, max, total };
}

/** Month by month from where the vault really starts to the last month: what was added, and the running total. A lone old
 * date (one entity dated 1937) must not stretch the chart, so the months before the first one holding over 1% of everything
 * dated fold into the starting total, which stays the true running total.
 *
 * @param {Record<string, Record<string, number>> | null | undefined} months
 * @returns {{ month: string, added: number, total: number }[]}
 */
export function growth(months) {
  const byMonth = months || {};
  const keys = Object.keys(byMonth).sort();
  if (!keys.length) return [];
  const all = sum(Object.fromEntries(keys.map((k) => [k, sum(byMonth[k])])));
  const first = keys.find((k) => sum(byMonth[k]) > all * 0.01) || /** @type {string} */ (keys[0]);
  let total = keys.filter((k) => k < first).reduce((n, k) => n + sum(byMonth[k]), 0);
  const out = [];
  let [y, m] = /** @type {[number, number]} */ (first.split("-").map(Number));
  const last = /** @type {string} */ (keys[keys.length - 1]);
  for (;;) {
    const month = `${y}-${String(m).padStart(2, "0")}`;
    const added = sum(byMonth[month]);
    total += added;
    out.push({ month, added, total });
    if (month >= last) break;
    m += 1;
    if (m > 12) { m = 1; y += 1; }
  }
  return out;
}

/**
 * A series as points inside a `width` x `height` box, the largest value at the top: {points, max}.
 *
 * @param {number[]} series
 * @param {number} width
 * @param {number} height
 * @returns {{ max: number, points: import("./types").Point[] }}
 */
export function line(series, width, height) {
  const max = Math.max(0, ...series);
  const at = (/** @type {number} */ i) => (series.length < 2 ? 0 : (i * width) / (series.length - 1));
  return { max, points: series.map((v, i) => [at(i), max === 0 ? height : height - (v / max) * height]) };
}
