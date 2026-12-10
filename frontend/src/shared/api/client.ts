import * as v from "valibot";
import { vErrorEnvelope } from "@/gen/valibot.gen";

/** A refused or failed call: the owner API's typed error (`ErrorEnvelope`), or the HTTP status when the body is not one. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly hint?: string | null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type Query = Record<string, string | number | boolean | undefined>;

/**
 * One read of the owner API: `GET /v1/<verb>`, the reply parsed by its generated valibot schema.
 * A reply that does not fit the schema throws a `ValiError`: the wire moved and the contract was not regenerated.
 */
export async function apiGet<S extends v.GenericSchema>(
  verb: string,
  schema: S,
  query: Query = {},
  signal?: AbortSignal,
): Promise<v.InferOutput<S>> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) if (value !== undefined) params.set(key, String(value));
  const search = params.size ? `?${params}` : "";
  const response = await fetch(`/v1/${verb}${search}`, { headers: { accept: "application/json" }, signal });
  const body: unknown = await response.json().catch(() => undefined);
  if (!response.ok) {
    const error = v.safeParse(vErrorEnvelope, body);
    if (error.success) throw new ApiError(response.status, error.output.code, error.output.message, error.output.hint);
    throw new ApiError(response.status, "http_error", `${verb}: HTTP ${response.status}`);
  }
  return v.parse(schema, body);
}

/**
 * One read that needs a body: `POST /v1/<verb>` for the verbs whose arguments are too rich for a query string (`find`,
 * `graph_recent`). The reply and a refusal are read exactly as `apiGet` reads them.
 */
export async function apiPost<S extends v.GenericSchema>(
  verb: string,
  schema: S,
  args: Record<string, unknown> = {},
  signal?: AbortSignal,
): Promise<v.InferOutput<S>> {
  const response = await fetch(`/v1/${verb}`, {
    method: "POST",
    headers: { accept: "application/json", "content-type": "application/json" },
    body: JSON.stringify(args),
    signal,
  });
  const body: unknown = await response.json().catch(() => undefined);
  if (!response.ok) {
    const error = v.safeParse(vErrorEnvelope, body);
    if (error.success) throw new ApiError(response.status, error.output.code, error.output.message, error.output.hint);
    throw new ApiError(response.status, "http_error", `${verb}: HTTP ${response.status}`);
  }
  return v.parse(schema, body);
}
