import * as v from "valibot";
import { ErrorEnvelope } from "@/gen/valibot/index.valibot";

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
