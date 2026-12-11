// The typed calls of the owner API: what api.d.ts (generated from contract/openapi.json by gen/) says of each operation, over
// the vendored openapi-fetch. A flat read is a GET (cached by its ETag), every other read a POST of its arguments as JSON; the
// verb names the operation, so a verb of the wrong kind, a misspelt argument or a reply read wrongly is a tsc error.
// A reply is the generated type of its operation, a failure throws its typed error's message.

import createClient from "./openapi-fetch.js";

/** @type {import("./openapi-fetch").Client<import("./api").paths>} */
const client = createClient({ baseUrl: globalThis.location?.origin });

/** @typedef {import("./types").GetVerb} GetVerb @typedef {import("./types").PostVerb} PostVerb */

/**
 * @param {{ message?: string } | undefined} error
 * @param {string} verb
 */
function failed(error, verb) {
  return new Error(error?.message || `${verb} failed`);
}

/**
 * @template {GetVerb} V
 * @param {V} verb
 * @param {import("./types").Query<V>} [query]
 * @returns {Promise<import("./types").Reply<V, "get">>}
 */
export async function get(verb, query) {
  const { data, error } = await /** @type {any} */ (client).GET(`/v1/${verb}`, { params: { query } });
  if (data === undefined) throw failed(error, verb);
  return data;
}

/**
 * @template {PostVerb} V
 * @param {V} verb
 * @param {import("./types").Body<V>} [body]
 * @returns {Promise<import("./types").Reply<V, "post">>}
 */
export async function post(verb, body) {
  const { data, error } = await /** @type {any} */ (client).POST(`/v1/${verb}`, { body: body ?? {} });
  if (data === undefined) throw failed(error, verb);
  return data;
}
