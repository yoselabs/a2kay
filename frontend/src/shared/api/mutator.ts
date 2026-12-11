import * as v from "valibot";
import { ErrorEnvelope } from "@/gen/valibot/index.valibot";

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

type Options = RequestInit & { schema?: v.GenericSchema };

/**
 * The one fetcher every generated hook calls (Orval `override.mutator`, ADR 0100). `includeSchemaInArguments` hands it the
 * operation's reply schema as `options.schema`: a reply that does not fit throws a `ValiError` (the wire moved and the contract
 * was not regenerated); a refusal becomes an `ApiError` with the envelope's code, and a body that is no envelope still does.
 */
export async function apiFetch<T>(url: string, options: Options = {}): Promise<T> {
  const { schema, ...init } = options;
  const headers = new Headers(init.headers);
  if (!headers.has("accept")) headers.set("accept", "application/json");
  const response = await fetch(url, { ...init, headers });
  const body: unknown = await response.json().catch(() => undefined);
  if (!response.ok) {
    const error = v.safeParse(ErrorEnvelope, body);
    if (error.success) throw new ApiError(response.status, error.output.code, error.output.message, error.output.hint);
    throw new ApiError(response.status, "http_error", `${url}: HTTP ${response.status}`);
  }
  return (schema ? v.parse(schema, body) : body) as T;
}
