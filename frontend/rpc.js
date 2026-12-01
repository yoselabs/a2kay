// The typed calls of the owner API: what api.d.ts (generated from contract/openapi.json by gen/) says of each operation, over
// the vendored openapi-fetch. A reply is the generated type of its operation, a failure throws its typed error's message.

import createClient from "./openapi-fetch.js";

/** @type {import("./openapi-fetch").Client<import("./api").paths>} */
const client = createClient({ baseUrl: globalThis.location?.origin });

/** @typedef {import("./api").components["schemas"]} Schemas */

/**
 * @param {{ message?: string } | undefined} error
 * @param {string} verb
 */
function failed(error, verb) {
  return new Error(error?.message || `${verb} failed`);
}

/**
 * @param {Schemas["entity_read_args"]} body
 * @returns {Promise<Schemas["EntityRead"]>}
 */
export async function entityRead(body) {
  const { data, error } = await client.POST("/api/entity_read", { body });
  if (!data) throw failed(error, "entity_read");
  return data;
}

/**
 * @param {Schemas["graph_query_args"]} body
 * @returns {Promise<Schemas["FindPage"]>}
 */
export async function graphQuery(body) {
  const { data, error } = await client.POST("/api/graph_query", { body });
  if (!data) throw failed(error, "graph_query");
  return data;
}
