// The server as the UI's scenarios see it: `fetch` answers from `contract/samples`, per verb, with per-scenario variations.
// Nothing here is a network: the owner API is faked at the boundary the app itself calls.
import { vi } from "vitest";
import { sample } from "../contract";

export class Server {
  /** Every call the page made: the verb and the body it sent (`undefined` for a GET). */
  calls: { verb: string; body: unknown; query: Record<string, string> }[] = [];
  private replies = new Map<string, (body: unknown) => unknown>();
  private refusals = new Map<string, string>();
  private hung = new Set<string>();
  private picky: { verb: string; code: string; match: (body: unknown) => boolean }[] = [];

  /** Answer `verb` with `body` instead of its contract sample. */
  answer(verb: string, body: unknown): this {
    this.replies.set(verb, () => body);
    return this;
  }

  /** Answer `verb` with what `reply` makes of the request body (a verb that honours its `limit`). */
  answerWith(verb: string, reply: (body: unknown) => unknown): this {
    this.replies.set(verb, reply);
    return this;
  }

  /** Refuse the next call of `verb` with the typed error `code`; the calls after it are answered. */
  refuseOnce(verb: string, code: string): this {
    this.refusals.set(verb, code);
    return this;
  }

  /** Refuse the first call of `verb` whose body `match`es with the typed error `code` (one of several calls of one verb). */
  refuseWhen(verb: string, code: string, match: (body: unknown) => boolean): this {
    this.picky.push({ verb, code, match });
    return this;
  }

  /** Never answer `verb`: the page waits. */
  hang(verb: string): this {
    this.hung.add(verb);
    return this;
  }

  asked(verb: string): unknown[] {
    return this.calls.filter((c) => c.verb === verb).map((c) => c.body);
  }

  /** The query string of each GET of `verb`, as the page sent it. */
  askedQuery(verb: string): Record<string, string>[] {
    return this.calls.filter((c) => c.verb === verb).map((c) => c.query);
  }

  install(): this {
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit): Promise<Response> => {
      const verb = (url.split("?")[0] ?? "").replace("/v1/", "");
      const body: unknown = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
      this.calls.push({ verb, body, query: Object.fromEntries(new URLSearchParams(url.split("?")[1] ?? "")) });
      if (this.hung.has(verb)) return new Promise<Response>(() => {});
      const refuse = (code: string) => {
        const envelope = { code, message: "The server said no.", hint: "Try again later.", retryable: false };
        return new Response(JSON.stringify(envelope), { status: code === "vault_locked" ? 503 : 400 });
      };
      const at = this.picky.findIndex((p) => p.verb === verb && p.match(body));
      if (at >= 0) return refuse((this.picky.splice(at, 1)[0] as { code: string }).code);
      const code = this.refusals.get(verb);
      if (code) {
        this.refusals.delete(verb);
        return refuse(code);
      }
      const reply = this.replies.get(verb);
      const out = reply ? reply(body) : sample(verb);
      return new Response(JSON.stringify(out));
    });
    return this;
  }
}
