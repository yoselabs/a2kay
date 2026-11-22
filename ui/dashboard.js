// The home dashboard's numbers (a2kay-d824.6): kind tiles, a year of activity as a heatmap, and growth over time, from
// what `graph_activity` returns. Pure (no DOM, no fetch), so it is tested under node. No kind is named here: they are
// whatever the vault has. The wire leaves an empty map out, so every input may be missing.

const DAY = 86400000;
const iso = (ms) => new Date(ms).toISOString().slice(0, 10);
const utcMs = (date) => Date.parse(`${date}T00:00:00Z`);
const sum = (counts) => Object.values(counts || {}).reduce((a, b) => a + b, 0);

/** One tile per kind: biggest first, then by name. */
export function tiles(kinds) {
  return Object.entries(kinds || {})
    .map(([kind, count]) => ({ kind, count }))
    .sort((a, b) => b.count - a.count || a.kind.localeCompare(b.kind));
}

/** The last 53 weeks (Monday first) up to the week of `today`, each day with its count (all kinds), a level 0-4 against the
 * busiest day, and `future` for the days of this week still to come. */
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
 * dated fold into the starting total, which stays the true running total. */
export function growth(months) {
  const keys = Object.keys(months || {}).sort();
  if (!keys.length) return [];
  const all = sum(Object.fromEntries(keys.map((k) => [k, sum(months[k])])));
  const first = keys.find((k) => sum(months[k]) > all * 0.01) || keys[0];
  let total = keys.filter((k) => k < first).reduce((n, k) => n + sum(months[k]), 0);
  const out = [];
  let [y, m] = first.split("-").map(Number);
  const last = keys[keys.length - 1];
  for (;;) {
    const month = `${y}-${String(m).padStart(2, "0")}`;
    const added = sum(months[month]);
    total += added;
    out.push({ month, added, total });
    if (month >= last) break;
    m += 1;
    if (m > 12) { m = 1; y += 1; }
  }
  return out;
}

/** A series as points inside a `width` x `height` box, the largest value at the top: {points, max}. */
export function line(series, width, height) {
  const max = Math.max(0, ...series);
  const at = (i) => (series.length < 2 ? 0 : (i * width) / (series.length - 1));
  return { max, points: series.map((v, i) => [at(i), max === 0 ? height : height - (v / max) * height]) };
}
