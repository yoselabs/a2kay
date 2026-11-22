// Where the page is and what it is called (ADR 0078): the location hash read as a route, plus the small text helpers the
// pages share. Pure (no DOM, no fetch), so they are tested under node; app.js draws the page a route names.

/** The title of each top-level page, by the first segment of its hash. */
export const TITLES = /** @type {Record<string, string>} */ ({ triage: "Triage", calendar: "Calendar", map: "Map", graph: "Graph", recent: "Recent", problems: "Problems", board: "Board", queue: "Queue", kind: "Kinds", search: "Search" });

/**
 * The hash the browser holds ("#/e/note/a%20b") as the path it names ("e/note/a b").
 *
 * @param {string} raw
 * @returns {string}
 */
export const pathOf = (raw) => decodeURIComponent(raw.replace(/^#\/?/, ""));

/**
 * The page a path names and its arguments: `e/<ref>` an entity, `queue/<kind>/<filter>` a queue's history, `calendar/<month or
 * day>`, and so on; "" or "/" is home, anything else is `missing`. The order is the order the checks were always made in.
 *
 * @param {string} path
 * @returns {{ page: string, args: string[] }}
 */
export function routeOf(path) {
  if (path.startsWith("e/")) return { page: "entity", args: [path.slice(2)] };
  if (path === "triage") return { page: "triage", args: [] };
  if (path.startsWith("board/")) return { page: "board", args: [path.slice(6)] };
  if (path.startsWith("queue/")) return { page: "queue", args: path.slice(6).split("/") };
  if (path === "calendar" || path.startsWith("calendar/")) return { page: "calendar", args: [path.slice(9)] };
  if (path === "map") return { page: "map", args: [] };
  if (path === "graph") return { page: "graph", args: [] };
  if (path === "recent") return { page: "recent", args: [] };
  if (path === "problems") return { page: "problems", args: [] };
  if (path.startsWith("kind/")) return { page: "kind", args: [path.slice(5)] };
  if (path.startsWith("search/")) return { page: "search", args: [path.slice(7)] };
  if (path === "" || path === "/") return { page: "home", args: [] };
  return { page: "missing", args: [path] };
}

/**
 * The browser tab's title for a path: the page's name, an entity's ref, or "Browse".
 *
 * @param {string} path
 * @returns {string}
 */
export const titleOf = (path) => `${TITLES[path.split("/")[0] ?? ""] || (path.startsWith("e/") ? path.slice(2) : "Browse")} · A2K`;

/** @param {string} word */
export const pluralOf = (word) => (/s$/.test(word) ? word : `${word}s`);

/** @param {string} uri */
export const refOfUri = (uri) => uri.replace(/^kay:\/\/entity\//, "");

/** @param {string} name */
export const personName = (name) => (name === "me" ? "Me" : name === "others" ? "Others" : name);

/**
 * A person's round badge: its letters and its colour slot. "me" and "others" are the owner and everyone else; the rest get a
 * colour from the name.
 *
 * @param {string} name
 * @returns {{ initials: string, tone: string }}
 */
export function badgeOf(name) {
  const text = String(name);
  const words = text.trim().split(/\s+/);
  const first = words[0] ?? "";
  const last = words[words.length - 1] ?? "";
  const initials = text === "others" ? "+" : (words.length > 1 ? (first[0] ?? "") + (last[0] ?? "") : text.slice(0, 2)).toUpperCase();
  let hash = 0;
  for (const ch of text) hash = (hash * 31 + ch.charCodeAt(0)) % 6;
  return { initials, tone: text === "me" ? "me" : text === "others" ? "others" : String(hash) };
}

/**
 * What a failed read says: an Error's message, or the thrown value as text.
 *
 * @param {unknown} error
 * @returns {string}
 */
export const messageOf = (error) => (error instanceof Error ? error.message : String(error));

/**
 * The first line of a server message (its trace id, after the first ";", is for the log).
 *
 * @param {unknown} error
 * @returns {string}
 */
export const firstLine = (error) => messageOf(error).split(";")[0] ?? "";
